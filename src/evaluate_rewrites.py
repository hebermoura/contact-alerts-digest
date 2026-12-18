"""Check rewritten summaries against the data they were written from.

`data/rewrites_in_session.json` holds one rewrite per week, written by a language model in a chat session from the facts
of that week and this instruction: rewrite in two or three clear sentences, use only numbers from the facts, add no
causes or advice. Each one goes through the same `verify_numbers` guard the digest uses with `--rewrite`.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from digest import collect_facts, facts_text, plain_summary, verify_numbers
from generate_data import START, generate

ROOT = Path(__file__).resolve().parent.parent


def main() -> pd.DataFrame:
    daily, tickets = generate()
    rewrites = json.loads((ROOT / "data" / "rewrites_in_session.json").read_text(encoding="utf-8"))
    rows = []
    for week_end, text in rewrites.items():
        f = collect_facts(daily, tickets, pd.Timestamp(week_end))
        ok, bad = verify_numbers(text, facts_text(f))
        rows.append({"week_end": week_end, "passes": ok, "numbers_not_in_data": ", ".join(sorted(bad)), "words_rewrite": len(text.split()), "words_plain": len(plain_summary(f).split())})
    df = pd.DataFrame(rows)
    out = ROOT / "results" / "rewrite_check.md"
    out.write_text(f"# Rewrite check\n\n{int(df['passes'].sum())} of {len(df)} rewrites passed the number check.\n\n" + df.to_markdown(index=False) + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8"))
    return df


if __name__ == "__main__":
    main()
