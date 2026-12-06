import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_calendar_proposal_pr as guard

SHA = "a" * 40


def fixture():
    r = {"full_name": guard.REPO}
    pr = {"number": 23, "state": "open", "head":{"repo":r.copy(),"ref":guard.HEAD,"sha":SHA},
          "base":{"repo":r.copy(),"ref":guard.BASE}}
    return {"number":23,"action":"synchronize","repository":r.copy(),"pull_request":pr}, copy.deepcopy(pr)


class ProposalPrGuardTests(unittest.TestCase):
    def test_accepts_only_verified_exact_head(self):
        e, live = fixture()
        self.assertEqual(guard.guarded_head("23", e, live), SHA)

    def test_empty_wrong_number_and_wrong_event(self):
        e, live = fixture()
        for number in ("", "24", "23\n", "0"):
            with self.subTest(number=number), self.assertRaises(ValueError):
                guard.guarded_head(number, e, live)
        e["action"] = "closed"
        with self.assertRaises(ValueError):
            guard.guarded_head("23", e, live)

    def test_rejects_forks_wrong_refs_closed_and_superseded_sha(self):
        for obj, path, change in [
            ("event", ("head","repo","full_name"), "other/streamer-event-calendar"),
            ("live", ("base","repo","full_name"), "other/streamer-event-calendar"),
            ("live", ("head","ref"), "different-branch"),
            ("event", ("base","ref"), "different-branch"),
            ("live", ("state",), "closed"),
            ("live", ("head","sha"), "b"*40),
            ("event", ("head","sha"), "main"),
        ]:
            e, live = fixture()
            candidate = e["pull_request"] if obj == "event" else live
            for part in path[:-1]:
                candidate = candidate[part]
            candidate[path[-1]] = change
            with self.subTest(obj=obj, path=path), self.assertRaises(ValueError):
                guard.guarded_head("23", e, live)
