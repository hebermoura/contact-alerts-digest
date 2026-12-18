"""How well do the detectors find the planted events, how late, and how many false alarms do they cost?

Detectors compared:
  fixed       a threshold of mean + 3 standard deviations over the whole history (the usual first attempt)
  rolling     mean + 2 standard deviations over the previous 28 days, ignoring the weekday
  weekday     this repo: same-weekday baseline, z >= 4 and a minimum excess, company-wide days set aside
  weekday+2   the same with z >= 3 but two days in a row required
For the emerging topic the word-pair detector is shown next to the reason-level counts.

False alarms are measured on control months where nothing is planted (five different seeds), reported per 30 days.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from detect import (emerging_topics, naive_alerts, naive_rolling_alerts, spike_alerts, spike_scores, split_company_wide)
from generate_data import BENIGN, DAYS, PLANTED, REASONS, START, generate

EVAL_FROM = 42  # the first 6 weeks are the warm-up for the baseline
GREEN, RED, GREY, BLUE = "#1e8449", "#c0392b", "#aab7b8", "#2e86c1"
CONTROL_SEEDS = [21, 22, 23, 24, 25]


def day_of(date) -> int:
    return int((pd.Timestamp(date) - START).days)


def detectors(daily: pd.DataFrame) -> dict[str, pd.DataFrame]:
    sc = spike_scores(daily)
    n = len(REASONS)
    return {
        "fixed": naive_alerts(daily),
        "rolling": naive_rolling_alerts(daily),
        "weekday": split_company_wide(spike_alerts(sc), n)[0],
        "weekday+2": split_company_wide(spike_alerts(sc, persist=2, z_min=3.0, excess_min=20), n)[0],
    }


def planted_days(reason: str) -> set[int]:
    return {d for _, r, a, b, _ in PLANTED if r == reason for d in range(a, b + 1)}


def score(alerts: pd.DataFrame, events: bool = True) -> dict:
    """Detection and false alarms for one alert table (days before EVAL_FROM are ignored)."""
    a = alerts.copy()
    if a.empty:
        a = pd.DataFrame(columns=["date", "reason"])
    a["day"] = a["date"].map(day_of)
    a = a[a["day"] >= EVAL_FROM]
    out: dict = {"false_alarms": 0, "events": {}}
    for name, reason, d0, d1, kind in PLANTED:
        if not events:
            break
        hits = a[(a["reason"] == reason) & (a["day"] >= d0) & (a["day"] <= d1)]
        out["events"][name] = int(hits["day"].min()) - d0 if len(hits) else None
    for r in a.itertuples():
        legit = events and r.day in planted_days(r.reason)
        out["false_alarms"] += 0 if legit else 1
    return out


def control_false_alarms() -> dict[str, float]:
    tot = {k: 0 for k in ["fixed", "rolling", "weekday", "weekday+2"]}
    for seed in CONTROL_SEEDS:
        daily, _ = generate(seed, events=False)
        for k, al in detectors(daily).items():
            tot[k] += score(al, events=False)["false_alarms"]
    days = (DAYS - EVAL_FROM) * len(CONTROL_SEEDS)
    return {k: v / days * 30 for k, v in tot.items()}


EVENT_SEEDS = list(range(1, 11))


def multi_seed() -> pd.DataFrame:
    """Same planted events, ten different random draws: how often is each event found, and how late (median)?"""
    runs = {k: [] for k in ["fixed", "rolling", "weekday", "weekday+2", "word pairs"]}
    for seed in EVENT_SEEDS:
        daily, tickets = generate(seed)
        for k, al in detectors(daily).items():
            s = score(al)
            ta = al[al["reason"] == "app_problem"] if len(al) else al
            d = ta["date"].map(day_of) if len(ta) else pd.Series(dtype=int)
            d = d[d >= 105]
            runs[k].append({"payment": s["events"]["payment spike"], "promo": s["events"]["promo spike"], "topic": int(d.min()) - 105 if len(d) else None, "fa": s["false_alarms"]})
        found = emerging_topics(tickets, START + pd.Timedelta(days=EVAL_FROM), START + pd.Timedelta(days=DAYS - 1))
        tp = [t for t in found if t["reason"] == "app_problem"]
        runs["word pairs"].append({"payment": None, "promo": None, "topic": day_of(min(t["first_seen"] for t in tp)) - 105 if tp else None, "fa": len(found) - len(tp)})
    rows = []
    for k, rs in runs.items():
        df = pd.DataFrame(rs)
        row = {"detector": k}
        for col, label in [("payment", "payment spike"), ("promo", "promo spike"), ("topic", "app crash topic")]:
            found = df[col].dropna()
            row[label] = "-" if k == "word pairs" and col != "topic" else f"{len(found)}/{len(df)}" + (f", median {found.median():.0f} d late" if len(found) else "")
        row["false alarms per run"] = round(df["fa"].mean(), 1)
        rows.append(row)
    return pd.DataFrame(rows)


def sweep() -> pd.DataFrame:
    rows = []
    controls = [generate(s, events=False)[0] for s in CONTROL_SEEDS]
    main, _ = generate()
    scs = [spike_scores(c) for c in controls]
    sc_main = spike_scores(main)
    for persist in (1, 2):
        for z in (3.0, 3.5, 4.0, 5.0):
            fa = np.mean([score(split_company_wide(spike_alerts(s, persist, z), len(REASONS))[0], events=False)["false_alarms"] for s in scs]) / (DAYS - EVAL_FROM) * 30
            res = score(split_company_wide(spike_alerts(sc_main, persist, z), len(REASONS))[0])["events"]
            rows.append({"z_min": z, "days_in_a_row": persist, "false_alarms_per_30_days": fa,
                         "payment_spike_delay": res["payment spike"], "promo_spike_delay": res["promo spike"]})
    return pd.DataFrame(rows)


def main(out: Path = Path(__file__).resolve().parent.parent / "results") -> dict:
    out.mkdir(exist_ok=True)
    daily, tickets = generate()
    dets = detectors(daily)
    sc = spike_scores(daily)
    wide = split_company_wide(spike_alerts(sc), len(REASONS))[1]
    topics = emerging_topics(tickets, START + pd.Timedelta(days=EVAL_FROM), START + pd.Timedelta(days=DAYS - 1))
    topic_day = min((day_of(t["first_seen"]) for t in topics if t["reason"] == "app_problem"), default=None)
    fa = control_false_alarms()
    word_fa = np.mean([len(emerging_topics(generate(sd, events=False)[1], START + pd.Timedelta(days=EVAL_FROM), START + pd.Timedelta(days=DAYS - 1))) for sd in CONTROL_SEEDS]) / (DAYS - EVAL_FROM) * 30
    rows = []
    for k, al in dets.items():
        s = score(al)
        topic_alerts = al[al["reason"] == "app_problem"] if len(al) else al
        td = None
        if len(topic_alerts):
            d = topic_alerts["date"].map(day_of)
            d = d[(d >= 105)]
            td = int(d.min()) - 105 if len(d) else None
        rows.append({"detector": k, "payment spike (days late)": s["events"]["payment spike"], "promo spike (days late)": s["events"]["promo spike"],
                     "app crash topic (days late)": td, "false alarms in this run": s["false_alarms"], "false alarms per 30 days (control)": round(fa[k], 1)})
    rows.append({"detector": "word pairs", "payment spike (days late)": "n/a", "promo spike (days late)": "n/a", "app crash topic (days late)": topic_day - 105 if topic_day else None,
                 "false alarms in this run": sum(1 for t in topics if t["reason"] != "app_problem"), "false alarms per 30 days (control)": word_fa})
    table = pd.DataFrame(rows).astype(object).fillna("missed")
    sw = sweep()
    ms = multi_seed()

    # chart 1: the payment spike as the detector sees it
    g = daily[daily["reason"] == "card_declined"].set_index("date")
    exp = sc[sc["reason"] == "card_declined"].set_index("date")["expected"]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    win = g.index[EVAL_FROM:]
    ax.plot(win, g.loc[win, "contacts"], color=BLUE, lw=1.6, label="contacts per day")
    ax.plot(exp.index.intersection(win), exp.loc[exp.index.intersection(win)], color=GREY, lw=1.4, ls="--", label="expected (same weekday, previous 6 weeks)")
    al = dets["weekday"]
    al = al[al["reason"] == "card_declined"]
    ax.scatter(al["date"], al["contacts"], color=RED, zorder=5, label="alert")
    ax.set_title("card_declined: the alert fires on day one of the incident, and the weekend rhythm is not an alarm")
    ax.legend(frameon=False, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out / "payment_spike.png", dpi=150)
    plt.close(fig)

    # chart 2: reason counts barely move while the new wording takes off
    app = daily[daily["reason"] == "app_problem"].set_index("date")["contacts"]
    topic = topics[0]["by_day"] if topics else pd.Series(dtype=int)
    fig, ax = plt.subplots(figsize=(9, 3.8))
    w2 = app.index[DAYS - 35:]
    ax.plot(w2, app.loc[w2], color=GREY, lw=1.8, label="app_problem contacts per day (the count a dashboard shows)")
    if len(topic):
        t = topic.reindex(w2, fill_value=0)
        ax.fill_between(w2, 0, t, color=RED, alpha=0.35, label="of which: 'app crashes after the update'")
    if topic_day:
        ax.axvline(START + pd.Timedelta(days=topic_day), color=RED, ls="--", lw=1)
        ax.text(START + pd.Timedelta(days=topic_day), ax.get_ylim()[1] * 0.97, " word-pair alert", color=RED, va="top", fontsize=9)
    ax.set_title("The new problem hides inside an old category; the wording shows it first")
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out / "emerging_topic.png", dpi=150)
    plt.close(fig)

    lines = ["# Detection report\n", "## Ten random draws of the same events\n", ms.to_markdown(index=False), "", "## The default run (seed 12)\n", table.to_markdown(index=False), "", "## Threshold trade-off (spike detector)\n", sw.round(2).astype(object).fillna("missed").to_markdown(index=False), "",
             "## Company-wide days set aside\n", ", ".join(sorted({f"day {day_of(d)}" for d in wide["date"]})) or "none", ""]
    (out / "report.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return {"table": table, "multi": ms, "sweep": sw, "topics": topics, "fa": fa, "wide": wide}


if __name__ == "__main__":
    main()
