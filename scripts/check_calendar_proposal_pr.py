"""Fail-closed identity guard for the optional, trusted-main proposal PR pilot."""
import argparse
import json
import re
from pathlib import Path

REPO = "mmiyaji/streamer-event-calendar"
HEAD = "codex/calendar-updates"
BASE = "main"


def guarded_head(number, event, live):
    if not re.fullmatch(r"[1-9][0-9]*", number or ""):
        raise ValueError("pilot requires a configured PR number")
    expected = int(number)
    if event.get("number") != expected or event.get("action") not in {
        "opened", "reopened", "synchronize"
    } or event.get("repository", {}).get("full_name") != REPO:
        raise ValueError("unexpected proposal event")
    observed = set()
    for pr in (event["pull_request"], live):
        if pr["number"] != expected or pr["state"] != "open":
            raise ValueError("proposal PR changed or closed")
        for side, branch in (("head", HEAD), ("base", BASE)):
            ref = pr[side]
            if ref["ref"] != branch or ref["repo"]["full_name"] != REPO:
                raise ValueError("unexpected proposal source or target")
        sha = pr["head"]["sha"]
        if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("invalid proposal commit")
        observed.add(sha)
    if len(observed) != 1:
        raise ValueError("superseded proposal event")
    return observed.pop()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number")
    p.add_argument("event", type=Path)
    p.add_argument("live", type=Path)
    a = p.parse_args()
    try:
        print(guarded_head(a.number, json.loads(a.event.read_text(encoding="utf-8")),
                           json.loads(a.live.read_text(encoding="utf-8"))))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise SystemExit(f"Proposal PR rejected: {e}")
