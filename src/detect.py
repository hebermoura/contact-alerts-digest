"""Two detectors: unusual volume for a reason, and wording that did not exist before.

Spike detector
  The expected count for a reason on a day is the median of the same weekday over the previous 6 weeks, so a normal busy
  Saturday is not an alarm. An alert needs both a high z-score and a minimum number of extra contacts, because a
  statistical surprise of 6 tickets on a small reason is noise, not an incident. `persist=2` asks for two days in a row:
  fewer false alarms, one day later.

Novel-wording detector
  Looks for word pairs that are frequent in the last few days and were practically absent before. It does not need the
  reason label, which matters because new problems usually arrive filed under an old reason.
"""
from __future__ import annotations

import re
from collections import Counter

import numpy as np
import pandas as pd

BASELINE_WEEKS = 6
Z_MIN, EXCESS_MIN, EXCESS_PCT = 4.0, 25, 0.35
STOP = set("o a os as um uma de do da dos das em no na nos nas por para com e que meu minha me eu nao ja ao se ou mas ainda ola oi boa bom dia noite".split())


def spike_scores(daily: pd.DataFrame, weeks: int = BASELINE_WEEKS) -> pd.DataFrame:
    """For every reason and day: expected count, z-score and excess, using only earlier weeks of the same weekday."""
    out = []
    for reason, g in daily.sort_values("date").groupby("reason"):
        s = g.set_index("date")["contacts"].astype(float)
        for i, (date, x) in enumerate(s.items()):
            hist = [s.iloc[i - 7 * k] for k in range(1, weeks + 1) if i - 7 * k >= 0]
            if len(hist) < 4:
                continue
            exp = float(np.median(hist))
            sd = max(float(np.std(hist, ddof=1)), np.sqrt(exp))  # never trust a small spread
            out.append({"date": date, "reason": reason, "contacts": x, "expected": exp, "z": (x - exp) / sd, "excess": x - exp})
    return pd.DataFrame(out)


def spike_alerts(scores: pd.DataFrame, persist: int = 1, z_min: float = Z_MIN, excess_min: float = EXCESS_MIN, excess_pct: float = EXCESS_PCT) -> pd.DataFrame:
    s = scores.copy()
    s["hit"] = (s["z"] >= z_min) & (s["excess"] >= np.maximum(excess_min, excess_pct * s["expected"]))
    if persist > 1:
        s["hit"] = s.groupby("reason")["hit"].transform(lambda h: h.rolling(persist).sum() >= persist)
    return s[s["hit"]].drop(columns="hit").reset_index(drop=True)


def naive_alerts(daily: pd.DataFrame, k: float = 3.0) -> pd.DataFrame:
    """The common first attempt: a fixed threshold of mean plus k standard deviations over the whole history."""
    rows = []
    for reason, g in daily.groupby("reason"):
        thr = g["contacts"].mean() + k * g["contacts"].std()
        hit = g[g["contacts"] > thr]
        rows += [{"date": r.date, "reason": reason, "contacts": r.contacts, "expected": g["contacts"].mean(), "z": np.nan, "excess": r.contacts - g["contacts"].mean()} for r in hit.itertuples()]
    return pd.DataFrame(rows)


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2]


def bigrams(text: str) -> set[str]:
    t = tokens(text)
    return {f"{a} {b}" for a, b in zip(t, t[1:])}


def add_bigrams(tickets: pd.DataFrame) -> pd.DataFrame:
    return tickets.assign(bg=tickets["text"].map(bigrams))


def novel_terms(tickets: pd.DataFrame, as_of: pd.Timestamp, recent_days: int = 3, history_days: int = 35, min_recent: int = 10, min_ratio: float = 10.0) -> pd.DataFrame:
    """Word pairs frequent in the last `recent_days` and nearly absent in the `history_days` before them.

    A pair is novel when it appears at least `min_recent` times recently and its share of tickets is at least
    `min_ratio` times its share before (a pair that was never seen counts as seen once, so a new phrase passes easily
    and an everyday pair that gets a little busier does not). Returns the pairs with counts and two example tickets each.
    """
    if "bg" not in tickets:
        tickets = add_bigrams(tickets)
    t0 = as_of - pd.Timedelta(days=recent_days - 1)
    recent = tickets[(tickets["date"] >= t0) & (tickets["date"] <= as_of)]
    prior = tickets[(tickets["date"] < t0) & (tickets["date"] >= t0 - pd.Timedelta(days=history_days))]
    if recent.empty or prior.empty:
        return pd.DataFrame(columns=["term", "recent", "prior", "ratio", "examples"])
    rc = Counter(b for bg in recent["bg"] for b in bg)
    pc = Counter(b for bg in prior["bg"] for b in bg)
    rows = []
    for term, n in rc.items():
        ratio = (n / len(recent)) / ((pc.get(term, 0) + 1) / len(prior))
        if n >= min_recent and ratio >= min_ratio:
            ex = recent.loc[recent["bg"].apply(lambda bg: term in bg), "text"].head(2).tolist()
            rows.append({"term": term, "recent": n, "prior": pc.get(term, 0), "ratio": round(ratio, 1), "examples": ex})
    return pd.DataFrame(rows).sort_values("recent", ascending=False).reset_index(drop=True) if rows else pd.DataFrame(columns=["term", "recent", "prior", "ratio", "examples"])


def split_company_wide(alerts: pd.DataFrame, n_reasons: int, share: float = 0.25) -> tuple[pd.DataFrame, pd.DataFrame]:
    """If a quarter of all reasons alert on the same day it is not a reason problem (a holiday, a campaign, an outage).
    Those alerts are returned separately so they are reported once, as one event."""
    per_day = alerts.groupby("date")["reason"].nunique()
    wide_days = per_day[per_day >= max(2, int(np.ceil(share * n_reasons)))].index
    mask = alerts["date"].isin(wide_days)
    return alerts[~mask].reset_index(drop=True), alerts[mask].reset_index(drop=True)


def naive_rolling_alerts(daily: pd.DataFrame, window: int = 28, k: float = 2.0) -> pd.DataFrame:
    """Second naive attempt: mean plus k standard deviations over the previous 28 days, ignoring the weekday."""
    rows = []
    for reason, g in daily.sort_values("date").groupby("reason"):
        s = g.set_index("date")["contacts"].astype(float)
        for i in range(window, len(s)):
            h = s.iloc[i - window:i]
            if s.iloc[i] > h.mean() + k * h.std():
                rows.append({"date": s.index[i], "reason": reason, "contacts": s.iloc[i], "expected": h.mean(), "z": np.nan, "excess": s.iloc[i] - h.mean()})
    return pd.DataFrame(rows)


def emerging_topics(tickets: pd.DataFrame, first_day: pd.Timestamp, last_day: pd.Timestamp, merge_days: int = 2, **kw) -> list[dict]:
    """Scan day by day. A topic keeps its first-seen date, so it stays on the radar after it stops looking 'new'.

    Word pairs that first appear within `merge_days` of each other and sit under the same reason are one topic
    (three ways of saying 'the app crashes after the update' are one problem)."""
    tickets = add_bigrams(tickets)
    seen: dict[str, pd.Timestamp] = {}
    for day in pd.date_range(first_day, last_day):
        for term in novel_terms(tickets, day, **kw)["term"]:
            seen.setdefault(term, day)
    rows = []
    for term, day in seen.items():
        m = tickets[tickets["bg"].map(lambda bg: term in bg) & (tickets["date"] >= day - pd.Timedelta(days=3))]
        rows.append({"term": term, "first_seen": day, "reason": m["reason"].mode().iat[0], "idx": set(m.index)})
    groups: list[dict] = []
    for r in sorted(rows, key=lambda r: r["first_seen"]):
        for g in groups:
            if g["reason"] == r["reason"] and (r["first_seen"] - g["first_seen"]).days <= merge_days:
                g["terms"].append(r["term"]); g["idx"] |= r["idx"]
                break
        else:
            groups.append({"terms": [r["term"]], "first_seen": r["first_seen"], "reason": r["reason"], "idx": set(r["idx"])})
    out = []
    for g in groups:
        hit = tickets.loc[sorted(g["idx"])]
        out.append({"terms": g["terms"], "first_seen": g["first_seen"], "reason": g["reason"], "tickets": len(hit), "by_day": hit.groupby("date").size(),
                    "examples": hit["text"].drop_duplicates().head(3).tolist()})
    return sorted(out, key=lambda d: -d["tickets"])
