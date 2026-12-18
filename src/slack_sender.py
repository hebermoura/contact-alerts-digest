"""Send the digest to Slack through an incoming webhook. Dry-run unless you ask for --send."""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path


def post(message: dict, webhook: str | None = None, send: bool = False) -> str:
    if not send:
        return "dry run: nothing was sent. Message preview:\n" + json.dumps(message, indent=2, ensure_ascii=False)[:1500]
    webhook = webhook or os.environ.get("SLACK_WEBHOOK_URL")
    if not webhook:
        raise SystemExit("Set SLACK_WEBHOOK_URL (an incoming webhook for the channel) before using --send.")
    req = urllib.request.Request(webhook, data=json.dumps(message).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - the URL is the user's own webhook
        return f"sent, Slack answered {r.status}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=Path(__file__).resolve().parent.parent / "sample" / "digest.json")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args()
    print(post(json.loads(a.file.read_text()), send=a.send))
