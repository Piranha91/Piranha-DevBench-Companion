"""Known answer: the PathToReference Bool is read from an async run's status on DevBench 1.35+ (C2502); no game.
Run: python -m unittest -v test_path_status

Since 1.35 `scenario status` returns a step count and omits the steps unless `verbose` is passed; a status read without
it carries no step, so the Bool reads as a failed call. The fake answers in the two shapes 1.36.0 gave (the
non-verbose one copied from a lab launch's log, 2026-11-17).

    C2502  path_status then bool_from_status on a finished run whose step returned False reads False
"""
import unittest
from unittest.mock import patch

import dbharness as db

TERSE = {"done": True, "ok": True, "runId": 1,
         "result": {"aborted": False, "elapsedMs": 496, "failures": [], "ok": True,
                    "resultsHint": "steps omitted; pass verbose:true for all, or from/limit for a slice",
                    "resultsTotal": 1, "stepsRun": 1}}
VERBOSE = {"done": True, "ok": True, "runId": 1,
           "result": {"aborted": False, "elapsedMs": 496, "ok": True, "stepsRun": 1,
                      "results": [{"index": 0, "kind": "papyrus", "ok": True, "result": {"returned": False}}]}}


class PathStatusTests(unittest.TestCase):
    def fake_post(self, path, body, timeout=None):
        if path == "scenario" and body.get("action") == "status":
            return VERBOSE if body.get("verbose") else TERSE
        raise AssertionError(f"unexpected post {path} {body}")

    def test_c2502_bool_read_from_status(self):
        with patch.object(db, "post", self.fake_post):
            b = db.bool_from_status(db.path_status(1))
        self.assertIs(b, False, f"C2502: the Bool read {b!r}, not False")


if __name__ == "__main__":
    unittest.main()
