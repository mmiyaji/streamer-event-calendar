"""Read-only receipt for an exact public calendar proposal; standard library only."""
import argparse
import datetime as dt
import hashlib
import json
import re
import urllib.request

import build
from apply_codex_proposals import JST, parse_time, validate

RAW = "https://raw.githubusercontent.com/mmiyaji/streamer-event-calendar"
API = "https://api.github.com/repos/mmiyaji/streamer-event-calendar"
PAGES = "https://mmiyaji.github.io/streamer-event-calendar"
FEEDS = {"calendar.ics": None, "streamers.ics": "streamer", "sf6.ics": "sf6",
         "shadowverse-wb.ics": "shadowverse_wb", "pokemon.ics": "pokemon"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(url, limit):
    # Fixed public endpoints; no credentials, no redirects, one read per URL.
    req = urllib.request.Request(url, headers={"User-Agent": "calendar-publication-receipt",
                                                "Cache-Control": "no-cache"})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=5) as response:
        payload = response.read(limit + 1)
        if len(payload) > limit:
            raise ValueError("response too large")
        return payload, response.headers.get("Last-Modified")


def exact_sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("a full lowercase Git SHA is required")
    return value


def proposal(data):
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("invalid proposal schema")
    changes = data.get("changes")
    if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
        raise ValueError("receipt requires a nonempty batch")
    day = parse_time(data.get("generated_at"), "generated_at").astimezone(JST).date()
    out = {}
    for item in changes:
        if not isinstance(item, dict) or item.get("operation") not in {"upsert", "cancel"}:
            raise ValueError("invalid operation")
        e = validate(item.get("event"), item["operation"], day)
        if e["id"] in out:
            raise ValueError("duplicate submitted ID")
        out[e["id"]] = e
    return out


def events_index(rows):
    if not isinstance(rows, list):
        raise ValueError("events must be an array")
    out = {}
    for e in rows:
        if not isinstance(e, dict) or not isinstance(e.get("id"), str) or e["id"] in out:
            raise ValueError("invalid or duplicate JSON event ID")
        out[e["id"]] = e
    return out


def vevents(raw):
    lines = re.sub(r"\r?\n[ \t]", "", raw.decode("utf-8")).splitlines()
    if not lines or lines[0] != "BEGIN:VCALENDAR" or lines[-1] != "END:VCALENDAR":
        raise ValueError("not a VCALENDAR")
    out, current = {}, None
    for line in lines[1:-1]:
        if line == "BEGIN:VEVENT":
            if current is not None:
                raise ValueError("nested VEVENT")
            current = []
        elif line == "END:VEVENT":
            if current is None:
                raise ValueError("unexpected VEVENT end")
            uid = [s[4:] for s in current if s.startswith("UID:")]
            if len(uid) != 1 or uid[0] in out:
                raise ValueError("invalid or duplicate ICS event UID")
            out[uid[0]] = sorted(current)
            current = None
        elif current is not None and not line.startswith("DTSTAMP:"):
            current.append(line)
    if current is not None:
        raise ValueError("incomplete VEVENT")
    return out


def verify(expected, overlay, pages, feeds):
    rows = []
    for eid, e in expected.items():
        uid = f"{eid}@streamer-event-calendar"
        expected_ics = sorted(s for s in build.event_lines(e)[1:-1] if not s.startswith("DTSTAMP:"))
        results = {}
        for name, group in FEEDS.items():
            public = e["confidence"] in {"high", "medium"}
            included = public and (group is None or e["category"] == group or
                                   (group != "streamer" and e["game"] == group))
            results[name] = feeds[name].get(uid) == (expected_ics if included else None)
        rows.append({"id": eid, "main_overlay_exact": overlay.get(eid) == e,
                     "pages_json_exact": pages.get(eid) == e, "ics": results})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposal_commit")
    parser.add_argument("proposal_blob")
    args = parser.parse_args()
    try:
        commit, blob = exact_sha(args.proposal_commit), exact_sha(args.proposal_blob)
        metadata = json.loads(get(API + "/commits/" + commit, 128000)[0])
        if metadata.get("sha") != commit:
            raise ValueError("proposal commit identity mismatch")
        raw, _ = get(RAW + "/" + commit + "/data/codex_proposals.json", 256000)
        if hashlib.sha1(f"blob {len(raw)}".encode("ascii") + bytes([0]) + raw).hexdigest() != blob:
            raise ValueError("proposal blob identity mismatch")
        expected = proposal(json.loads(raw.decode("utf-8-sig")))
        main_sha = exact_sha(json.loads(get(API + "/branches/main", 64000)[0])["commit"]["sha"])
        overlay = events_index(json.loads(get(RAW + "/" + main_sha + "/data/codex_synced_events.json", 2_000_000)[0]))
        json_bytes, json_last = get(PAGES + "/events.json", 2_000_000)
        pages = events_index(json.loads(json_bytes))
        feeds = {name: vevents(get(PAGES + "/" + name, 2_000_000)[0]) for name in FEEDS}
        rows = verify(expected, overlay, pages, feeds)
        okay = all(r["main_overlay_exact"] and r["pages_json_exact"] and all(r["ics"].values()) for r in rows)
        print(json.dumps({"status": "verified" if okay else "pending_or_mismatch",
                          "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                          "proposal_commit": commit, "proposal_blob": blob,
                          "submitted_git_committer_at": metadata["commit"]["committer"]["date"],
                          "current_main_commit": main_sha, "pages_json_last_modified": json_last,
                          "events": rows}, ensure_ascii=True, indent=2))
        return 0 if okay else 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "check_failed", "reason": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
