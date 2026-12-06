import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_calendar_proposal_pr as guard

SHA = "a" * 40


def fixture():
    r = {"full_name": guard.REPO, "id": 55}
    pr = {"number": 23, "state": "open", "head": {"repo": r.copy(), "ref": guard.HEAD, "sha": SHA},
          "base": {"repo": r.copy(), "ref": guard.BASE}}
    run = {"workflow_id": guard.VALIDATOR_ID, "path": guard.VALIDATOR, "event": "pull_request",
           "status": "completed", "conclusion": "success", "head_branch": guard.HEAD,
           "head_repository": r.copy(), "head_sha": SHA, "pull_requests": [copy.deepcopy(pr)]}
    return {"action": "completed", "repository": r.copy(), "workflow_run": run}, pr


class ProposalPrGuardTests(unittest.TestCase):
    def test_accepts_only_verified_exact_head(self):
        e, live = fixture()
        self.assertEqual(guard.guarded_head("23", e, live), SHA)

    def test_rejects_wrong_number_and_untrusted_validation(self):
        e, live = fixture()
        for number in ("", "24", "23\n", "0"):
            with self.subTest(number=number), self.assertRaises(ValueError):
                guard.guarded_head(number, e, live)
        for field, bad in [
            ("workflow_id", 99999), ("path", ".github/workflows/other.yml"),
            ("event", "workflow_dispatch"), ("conclusion", "failure"),
            ("head_branch", "some-branch"), ("head_sha", "main"), ("pull_requests", []),
        ]:
            e, live = fixture()
            e["workflow_run"][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                guard.guarded_head("23", e, live)

    def test_rejects_forks_wrong_refs_closed_and_superseded_sha(self):
        for obj, path, change in [
            ("event", ("head", "repo", "id"), 999),
            ("live", ("base", "repo", "full_name"), "other/streamer-event-calendar"),
            ("live", ("head", "ref"), "different-branch"),
            ("event", ("base", "ref"), "different-branch"),
            ("live", ("state",), "closed"),
            ("live", ("head", "sha"), "b" * 40),
            ("event", ("head", "sha"), "b" * 40),
        ]:
            e, live = fixture()
            candidate = e["workflow_run"]["pull_requests"][0] if obj == "event" else live
            for part in path[:-1]:
                candidate = candidate[part]
            candidate[path[-1]] = change
            with self.subTest(obj=obj, path=path), self.assertRaises(ValueError):
                guard.guarded_head("23", e, live)
