"""Build the weekly digest: what alerted, the data behind it, what is new, and what earlier alerts achieved.

The summary is written from a table of facts. An optional language model can rewrite it to read better, but its text
is only accepted if every number in it already appears in the facts; otherwise the plain version is sent.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable

import pandas as pd

from detect import emerging_topics, spike_alerts, spike_scores, split_company_wide
from generate_data import REASONS, START, generate

ROOT = Path(__file__).resolve().parent.parent
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def fmt_day(d) -> str:
    d = pd.Timestamp(d)
    return f"{d.day} {MONTHS[d.month - 1]}"


def money(x: float) -> str:
    return f"R$ {x:,.0f}"


def week_window(daily: pd.DataFrame, week_end: pd.Timestamp | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    end = week_end or daily["date"].max()
    return end - pd.Timedelta(days=6), end


def collect_facts(daily: pd.DataFrame, tickets: pd.DataFrame, week_end: pd.Timestamp | None = None, wins: pd.DataFrame | None = None) -> dict:
    """Everything the digest may say, as plain data."""
    start, end = week_window(daily, week_end)
    sc = spike_scores(daily)
    al, wide = split_company_wide(spike_alerts(sc), len(REASONS))
    al = al[(al["date"] >= start) & (al["date"] <= end)]
    spikes = []
    for reason, g in al.groupby("reason"):
        g = g.sort_values("date")
        cost = REASONS[reason][1]
        spikes.append({"reason": reason, "first_day": fmt_day(g["date"].min()), "days": int(len(g)), "peak": int(g["contacts"].max()), "expected": int(round(g.loc[g["contacts"].idxmax(), "expected"])),
                       "excess": int(round(g["excess"].sum())), "cost": round(float(g["excess"].sum() * cost)),
                       "after_first_alert": int(round(g.iloc[1:]["excess"].sum()))})
    watching = [sp for sp in spikes if sp["days"] < 2]
    spikes = [sp for sp in spikes if sp["days"] >= 2]
    this_week = daily[(daily["date"] >= start) & (daily["date"] <= end)]["contacts"].sum()
    prev = daily[(daily["date"] >= start - pd.Timedelta(days=28)) & (daily["date"] < start)]["contacts"].sum() / 4
    topics = []
    known = tickets[tickets["date"] <= end]  # the digest may only know what had happened by the end of the week
    for t in emerging_topics(known, start - pd.Timedelta(days=7), end):
        if t["first_seen"] >= start - pd.Timedelta(days=7):
            last3 = int(t["by_day"].tail(3).sum())
            topics.append({"reason": t["reason"], "first_seen": fmt_day(t["first_seen"]), "tickets": int(t["tickets"]), "last_3_days": last3, "terms": t["terms"][:4], "examples": t["examples"][:2]})
    return {"week": f"{fmt_day(start)} to {fmt_day(end)}", "contacts": int(this_week), "usual_week": int(round(prev)), "change_pct": round((this_week / prev - 1) * 100),
            "spikes": spikes, "watching": [{"reason": w["reason"], "day": w["first_day"], "peak": w["peak"], "expected": w["expected"]} for w in watching], "company_wide_days": [fmt_day(d) for d in sorted(set(wide["date"])) if start <= d <= end], "topics": topics,
            "wins": [] if wins is None else wins.head(3).to_dict("records")}


def plain_summary(f: dict) -> str:
    s = [f"Week {f['week']}: {f['contacts']:,} contacts, {abs(f['change_pct'])}% {'above' if f['change_pct'] >= 0 else 'below'} the usual {f['usual_week']:,}."]
    for sp in f["spikes"]:
        s.append(f"{sp['reason']} spiked from {sp['first_day']}: peak {sp['peak']} contacts in a day against about {sp['expected']} expected, {sp['excess']} extra contacts over {sp['days']} days in a row, roughly {money(sp['cost'])}.")
    for t in f["topics"]:
        s.append(f"New wording in {t['reason']} since {t['first_seen']}: {t['tickets']} tickets so far, {t['last_3_days']} in the last 3 days.")
    if f["watching"]:
        s.append("Watching, one day only so far: " + "; ".join(f"{w['reason']} on {w['day']} ({w['peak']} against about {w['expected']})" for w in f["watching"]) + ".")
    if f["company_wide_days"]:
        s.append(f"{', '.join(f['company_wide_days'])} was a company-wide high, not a single reason.")
    if not (f["spikes"] or f["topics"] or f["watching"]):
        s.append("No alerts this week.")
    return " ".join(s)


def numbers_in(text: str) -> set[str]:
    """Digits of every number in a text, ignoring thousands and decimal separators (2,590 and 2.590 are both '2590')."""
    return {re.sub(r"[.,]", "", m) for m in re.findall(r"\d[\d.,]*\d|\d", text)}


def verify_numbers(candidate: str, facts_text: str) -> tuple[bool, set[str]]:
    """A rewrite is allowed to rephrase but not to introduce numbers. Returns (ok, the numbers that are not in the facts)."""
    bad = numbers_in(candidate) - numbers_in(facts_text)
    return (not bad), bad


def facts_text(f: dict) -> str:
    return json.dumps(f, default=str, ensure_ascii=False) + " " + plain_summary(f)


def llm_rewrite(summary: str, facts: dict) -> str:  # pragma: no cover - needs an API key
    import anthropic

    client = anthropic.Anthropic()
    prompt = ("Rewrite this weekly contact-centre summary in two or three clear sentences for a Slack post. "
              "Use only numbers that appear in the facts. Do not add causes or advice.\n\nFACTS:\n" + json.dumps(facts, default=str, ensure_ascii=False) + "\n\nSUMMARY:\n" + summary)
    msg = client.messages.create(model=os.environ["LLM_MODEL"], max_tokens=300, messages=[{"role": "user", "content": prompt}])
    return msg.content[0].text.strip()


def build_summary(f: dict, rewriter: Callable[[str, dict], str] | None = None) -> tuple[str, str]:
    """Returns (text, how it was made). A rewrite that invents a number is thrown away."""
    base = plain_summary(f)
    if rewriter is None:
        return base, "template"
    try:
        cand = rewriter(base, f)
    except Exception as e:  # network, key, quota: never block the digest
        return base, f"template (rewrite failed: {type(e).__name__})"
    ok, bad = verify_numbers(cand, facts_text(f))
    return (cand, "rewritten, numbers verified") if ok else (base, f"template (rewrite rejected, numbers not in the data: {sorted(bad)})")


def slack_blocks(f: dict, summary: str, how: str, wins_are_examples: bool = True) -> dict:
    blocks = [{"type": "header", "text": {"type": "plain_text", "text": f"Contact digest: {f['week']}"}},
              {"type": "section", "text": {"type": "mrkdwn", "text": summary}}, {"type": "divider"}]
    for sp in f["spikes"]:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f":rotating_light: *Spike: `{sp['reason']}`*"},
                       "fields": [{"type": "mrkdwn", "text": f"*Peak*\n{sp['peak']} (expected about {sp['expected']})"}, {"type": "mrkdwn", "text": f"*Extra contacts*\n{sp['excess']} over {sp['days']} days"},
                                  {"type": "mrkdwn", "text": f"*Cost of the extra contacts*\n{money(sp['cost'])}"}, {"type": "mrkdwn", "text": f"*After the first alert*\n{sp['after_first_alert']} contacts"}]})
    for t in f["topics"]:
        ex = "\n".join(f"> {e}" for e in t["examples"])
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f":new: *New wording in `{t['reason']}`* since {t['first_seen']}: {t['tickets']} tickets, {t['last_3_days']} in the last 3 days\n{ex}"}})
    if f["watching"]:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": ":eyes: Watching, one day only so far: " + "; ".join(f"`{w['reason']}` on {w['day']}" for w in f["watching"])}]})
    if f["wins"]:
        tag = " _(example rows)_" if wins_are_examples else ""
        lines = "\n".join(f"• {w['date']}: {w['what_the_alert_showed']} → {w['what_we_did']} ({w['contacts_avoided_estimate']} contacts avoided, estimate)" for w in f["wins"])
        blocks += [{"type": "divider"}, {"type": "section", "text": {"type": "mrkdwn", "text": f"*Earlier alerts that paid off*{tag}\n{lines}"}}]
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Summary: {how}. Data: simulated contacts."}]})
    return {"text": f"Contact digest {f['week']}", "blocks": blocks}


def main(week_end: str | None = None, out: Path = ROOT / "sample", rewrite: bool = False) -> dict:
    daily, tickets = generate()
    wins_path = ROOT / "data" / "proactive_wins_EXAMPLE.csv"
    wins = pd.read_csv(wins_path) if wins_path.exists() else None
    f = collect_facts(daily, tickets, pd.Timestamp(week_end) if week_end else None, wins)
    summary, how = build_summary(f, llm_rewrite if rewrite else None)
    msg = slack_blocks(f, summary, how)
    out.mkdir(exist_ok=True)
    (out / "digest.json").write_text(json.dumps(msg, indent=2, ensure_ascii=False))
    (out / "digest.md").write_text(f"# {msg['text']}\n\n{summary}\n\n_Summary: {how}_\n")
    print(summary)
    return {"facts": f, "message": msg, "how": how}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--week-end", help="last day of the week, YYYY-MM-DD (default: last day of data)")
    ap.add_argument("--rewrite", action="store_true", help="let a language model rewrite the summary (needs ANTHROPIC_API_KEY and LLM_MODEL)")
    a = ap.parse_args()
    main(a.week_end, rewrite=a.rewrite)
