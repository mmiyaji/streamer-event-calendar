import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_publication_receipt as receipt


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.e = {"id":"event1", "start":"2026-12-06T18:00:00+09:00",
                  "title":"Approved event", "confidence":"high", "category":"streamer",
                  "game":"sf6", "status":"confirmed"}
        self.expected = {"event1":self.e}
        uid = "event1@streamer-event-calendar"
        block = receipt.vevents(("\r\n".join(["BEGIN:VCALENDAR"] +
                                receipt.build.event_lines(self.e) + ["END:VCALENDAR"])).encode())
        self.feeds = {k:(block.copy() if k in {"calendar.ics","streamers.ics","sf6.ics"} else {})
                      for k in receipt.FEEDS}
        self.uid = uid

    def test_passes_only_when_overlay_json_and_all_feeds_match(self):
        r = receipt.verify(self.expected, self.expected, self.expected, self.feeds)[0]
        self.assertTrue(r["main_overlay_exact"] and r["pages_json_exact"] and all(r["ics"].values()))

    def test_detects_same_id_stale_json_and_incorrect_ics(self):
        changed = {"event1": {**self.e, "title":"Old title"}}
        self.feeds["sf6.ics"][self.uid] = ["SUMMARY:Old title"]
        self.feeds["pokemon.ics"][self.uid] = ["SUMMARY:Old title"]
        r = receipt.verify(self.expected, self.expected, changed, self.feeds)[0]
        self.assertTrue(r["main_overlay_exact"])
        self.assertFalse(r["pages_json_exact"])
        self.assertFalse(r["ics"]["sf6.ics"])
        self.assertFalse(r["ics"]["pokemon.ics"])

    def test_rejects_duplicate_and_incomplete_payloads(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            receipt.events_index([self.e, self.e])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            receipt.vevents(b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:a\nEND:VCALENDAR")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            receipt.vevents(b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:a\nEND:VEVENT\nBEGIN:VEVENT\nUID:a\nEND:VEVENT\nEND:VCALENDAR")

    def test_inconsistent_or_empty_batch_does_not_report_verified(self):
        with self.assertRaisesRegex(ValueError, "nonempty"):
            receipt.proposal({"schema_version":1, "changes":[]})
        with self.assertRaisesRegex(ValueError, "SHA"):
            receipt.exact_sha("main")
