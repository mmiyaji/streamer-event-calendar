import copy
import datetime as dt
import sys
import unittest
import json
import tempfile
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import apply_codex_proposals as mod

TODAY = dt.datetime.now(mod.JST).date()
STAMP = dt.datetime.now(mod.JST).isoformat(timespec="seconds")


def event(eid="streamer-sample-calendar-test"):
    return {
        "id": eid, "title": "Sample Confirmed Tournament",
        "category": "streamer", "type": "tournament", "game": "sf6",
        "priority": "major", "source": "official", "official": True,
        "region": "jp", "tags": ["test"], "persons": ["なるお"],
        "verified_at": STAMP, "lastChecked": STAMP,
        "start": (TODAY + dt.timedelta(days=7)).isoformat(),
        "allDay": True, "url": "https://example.org/real-source",
        "sourceUrls": ["https://example.org/real-source"],
        "status": "confirmed", "confidence": "high", "notes": "Unit test only",
    }


def proposal(changes):
    return {"schema_version": 1, "generated_at": STAMP, "changes": changes}


class ApplyCodexTests(unittest.TestCase):
    def test_build_preserves_approved_sfl_appearance(self):
        e = mod.build.build_sfl_events(mod.build.SFL_SCHEDULE_PATH)[0]
        e.update(category="streamer", persons=["なるお"], notes="Approved appearance overlay")
        with tempfile.TemporaryDirectory(prefix="calendar-build-") as folder:
            root = Path(folder)
            overlay = root / "overlay.json"
            overlay.write_text(json.dumps([e], ensure_ascii=False), encoding="utf-8")
            with patch.object(mod.build, "CODEX_SYNCED_EVENTS_PATH", overlay), patch.object(mod.build, "DIST_DIR", root / "dist"):
                mod.build.main()
            events = json.loads((root / "dist/events.json").read_text(encoding="utf-8"))
            actual = next(item for item in events if item["id"] == e["id"])
            self.assertEqual(actual, e)
            self.assertIn(e["id"], (root / "dist/streamers.ics").read_text(encoding="utf-8"))
            self.assertIn(e["id"], (root / "dist/sf6.ics").read_text(encoding="utf-8"))

    def test_no_changes_is_noop(self):
        result, count = mod.apply(proposal([]), [], {}, TODAY)
        self.assertEqual((result, count), ([], 0))

    def test_ics_uses_single_crlf_on_every_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.ics"
            mod.build.write_ics(path, [event()], "配信者")
            data = path.read_bytes()
            self.assertIn("X-WR-CALNAME:配信者\r\n".encode(), data)
            self.assertTrue(data.endswith(b"END:VCALENDAR\r\n"))
            self.assertEqual(data, b"\r\n".join(data.splitlines()) + b"\r\n")
            self.assertNotIn(b"\r\r", data)

    def test_new_event(self):
        e = event()
        result, count = mod.apply(proposal([{"operation": "upsert", "event": e}]), [], {}, TODAY)
        self.assertEqual(count, 1)
        self.assertEqual(result[0]["id"], e["id"])

    def test_same_event_is_idempotent(self):
        e = event()
        result, count = mod.apply(proposal([{"operation": "upsert", "event": e}]), [e], {}, TODAY)
        self.assertEqual(count, 0)
        self.assertEqual(len(result), 1)

    def test_duplicate_id_with_different_id_rejected(self):
        first, second = event(), event("streamer-another-calendar-test")
        with self.assertRaisesRegex(ValueError, "possible duplicate"):
            mod.apply(proposal([{"operation": "upsert", "event": second}]), [], {first["id"]: first}, TODAY)

    def test_cancel_requires_known_id(self):
        e = event()
        e["status"] = "cancelled"
        with self.assertRaisesRegex(ValueError, "unknown ID"):
            mod.apply(proposal([{"operation": "cancel", "event": e}]), [], {}, TODAY)

    def test_cancel_known_id(self):
        e = event()
        old = copy.deepcopy(e)
        e["status"] = "cancelled"
        result, count = mod.apply(proposal([{"operation": "cancel", "event": e}]), [old], {}, TODAY)
        self.assertEqual(count, 1)
        self.assertEqual(result[0]["status"], "cancelled")

    def test_cancellation_keeps_ics_identity_time_and_feed_membership(self):
        today = dt.date(2026, 12, 6)
        checked = "2026-12-06T12:00:00+09:00"
        confirmed = event("streamer-ics-cancellation-fixture")
        confirmed.update(start="2026-12-06T14:00:00+09:00", allDay=False,
                         verified_at=checked, lastChecked=checked)
        cancelled = dict(confirmed, status="cancelled")
        changes = {"schema_version": 1, "generated_at": checked,
                   "changes": [{"operation": "cancel", "event": cancelled}]}
        overlay_events, count = mod.apply(changes, [confirmed], {}, today)
        self.assertEqual(count, 1)

        uid = "UID:streamer-ics-cancellation-fixture@streamer-event-calendar"
        with tempfile.TemporaryDirectory(prefix="calendar-ics-cancel-") as folder:
            root = Path(folder)
            overlay = root / "overlay.json"
            dist = root / "dist"
            overlay.write_text(json.dumps(overlay_events, ensure_ascii=False), encoding="utf-8")
            with patch.object(mod.build, "CODEX_SYNCED_EVENTS_PATH", overlay), patch.object(mod.build, "DIST_DIR", dist):
                mod.build.main()

            published = json.loads((dist / "events.json").read_text(encoding="utf-8"))
            matched = [item for item in published if item["id"] == confirmed["id"]]
            self.assertEqual(len(matched), 1)
            self.assertEqual(matched[0]["status"], "cancelled")
            for feed in ("calendar.ics", "streamers.ics", "sf6.ics", "pokemon.ics", "shadowverse-wb.ics"):
                with self.subTest(feed=feed):
                    content = (dist / feed).read_bytes().decode("utf-8")
                    lines = content.replace("\r\n ", "").replace("\r\n\t", "")
                    blocks = [
                        block.split("\r\n")
                        for block in lines.split("BEGIN:VEVENT\r\n")[1:]
                    ]
                    actual = [block for block in blocks if uid in block]
                    if feed in ("pokemon.ics", "shadowverse-wb.ics"):
                        self.assertEqual(actual, [])
                        continue
                    self.assertEqual(len(actual), 1)
                    self.assertEqual(actual[0].count(uid), 1)
                    self.assertIn("DTSTART:20261206T050000Z", actual[0])
                    self.assertIn("STATUS:CANCELLED", actual[0])
                    self.assertNotIn("STATUS:CONFIRMED", actual[0])

    def test_http_source_rejected(self):
        e = event()
        e["sourceUrls"] = ["http://example.org/unsafe"]
        with self.assertRaisesRegex(ValueError, "source URLs"):
            mod.apply(proposal([{"operation": "upsert", "event": e}]), [], {}, TODAY)

    def test_already_applied_stale_proposal_is_noop(self):
        e = event()
        old_stamp = (dt.datetime.now(mod.JST) - dt.timedelta(days=20)).isoformat()
        e["verified_at"] = e["lastChecked"] = old_stamp
        p = {"schema_version": 1, "generated_at": old_stamp,
             "changes": [{"operation": "upsert", "event": copy.deepcopy(e)}]}
        result, count = mod.apply(p, [e], {}, TODAY)
        self.assertEqual((result, count), ([e], 0))
        p["changes"][0]["event"]["title"] = "Changed stale tournament title"
        with self.assertRaisesRegex(ValueError, "stale"):
            mod.apply(p, [e], {}, TODAY)

    def test_date_unknown_rejected(self):
        e = event()
        e["start"] = "2026-10"
        with self.assertRaisesRegex(ValueError, "all-day start"):
            mod.apply(proposal([{"operation": "upsert", "event": e}]), [], {}, TODAY)

    def test_stale_replay_with_omitted_defaults(self):
        e = event()
        for field in ("status", "confidence", "persons", "url"):
            del e[field]
        p = proposal([{"operation": "upsert", "event": e}])
        current, count = mod.apply(copy.deepcopy(p), [], {}, TODAY)
        self.assertEqual(count, 1)
        self.assertEqual(current[0]["persons"], [])
        self.assertEqual(current[0]["url"], e["sourceUrls"][0])
        later = TODAY + dt.timedelta(days=9)
        self.assertEqual(mod.apply(p, current, {}, later), (current, 0))
        p["changes"][0]["operation"] = "cancel"
        with self.assertRaisesRegex(ValueError, "stale"):
            mod.apply(p, current, {}, later)


if __name__ == "__main__":
    unittest.main()
