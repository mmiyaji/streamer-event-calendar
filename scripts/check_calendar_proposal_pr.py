import argparse
import json
import re
from pathlib import Path

REPO = "mmiyaji/streamer-event-calendar"
HEAD = "codex/calendar-updates"
BASE = "main"
VALIDATOR = ".github/workflows/validate-codex.yml"
VALIDATOR_ID = 380658515


def guarded_head(number, event, live):
    if not re.fullmatch(r"[1-9][0-9]*", number or ""):
        raise ValueError("pilot requires a configured PR number")
    expected = int(number)
    repo = event["repository"]
    run = event["workflow_run"]
    if (
        event.get("action") != "completed"
        or repo["full_name"] != REPO
        or run["workflow_id"] != VALIDATOR_ID
        or run["path"] != VALIDATOR
        or run["event"] != "pull_request"
        or run["status"] != "completed"
        or run["conclusion"] != "success"
        or run["head_branch"] != HEAD
        or run["head_repository"]["full_name"] != REPO
        or run["head_repository"]["id"] != repo["id"]
    ):
        raise ValueError("unexpected validator run")
    sha = run["head_sha"]
    if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("invalid proposal commit")
    matches = [
        pr for pr in run["pull_requests"]
        if pr["number"] == expected
        and pr["head"]["repo"]["id"] == repo["id"]
        and pr["base"]["repo"]["id"] == repo["id"]
        and pr["head"]["ref"] == HEAD
        and pr["base"]["ref"] == BASE
        and pr["head"]["sha"] == sha
    ]
    if len(matches) != 1:
        raise ValueError("validator run is not linked to the exact proposal PR and commit")
    if live["number"] != expected or live["state"] != "open":
        raise ValueError("proposal PR changed or closed")
    for side, branch in (("head", HEAD), ("base", BASE)):
        ref = live[side]
        if ref["ref"] != branch or ref["repo"]["full_name"] != REPO or ref["repo"]["id"] != repo["id"]:
            raise ValueError("unexpected live proposal source or target")
    if live["head"]["sha"] != sha:
        raise ValueError("superseded proposal event")
    return sha


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Verify the completed proposal validator and the current staging PR.")
    p.add_argument("number")
    p.add_argument("event", type=Path)
    p.add_argument("live", type=Path)
    a = p.parse_args()
    try:
        print(guarded_head(a.number, json.loads(a.event.read_text(encoding="utf-8")),
                           json.loads(a.live.read_text(encoding="utf-8"))))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise SystemExit(f"Proposal PR rejected: {e}")
