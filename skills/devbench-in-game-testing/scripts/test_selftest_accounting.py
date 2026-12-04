"""Known answers: selftest counts a skipped check once, as a skip; no game.
Run: python -m unittest -v test_selftest_accounting

A check that cannot run (a Mod Organizer is open, so a write path refuses by design) reports SKIP from inside its
own function and returns. check() used to add a PASS for the same name, so a run with five skipped checks printed
"40 pass, 5 skip" for 40 checks.

    a check that reports its own SKIP      one row, SKIP; no PASS
    a check that returns normally          one row, PASS, with its detail
    a check that raises                    one row, FAIL
    a check that reports ANOTHER name      its own PASS is still recorded
"""
import contextlib
import io
import unittest

import selftest as st


class AccountingTests(unittest.TestCase):
    def setUp(self):
        saved = list(st.RESULTS)
        self.addCleanup(lambda: (st.RESULTS.clear(), st.RESULTS.extend(saved)))
        st.RESULTS.clear()

    def run_check(self, name, fn):
        with contextlib.redirect_stdout(io.StringIO()):
            return st.check(name, fn)

    def test_a_self_reported_skip_is_not_also_a_pass(self):
        def fn():
            st.report("writes-profile", "SKIP", "Mod Organizer is running")
            return None
        self.run_check("writes-profile", fn)
        self.assertEqual(st.RESULTS, [("writes-profile", "SKIP", "Mod Organizer is running")])

    def test_a_normal_return_is_one_pass(self):
        self.run_check("reads-port", lambda: "port 8920")
        self.assertEqual(st.RESULTS, [("reads-port", "PASS", "port 8920")])

    def test_a_raise_is_one_fail(self):
        def fn():
            raise AssertionError("wrong")
        self.run_check("parses-reply", fn)
        self.assertEqual([r[:2] for r in st.RESULTS], [("parses-reply", "FAIL")])

    def test_reporting_another_name_does_not_suppress_the_pass(self):
        def fn():
            st.report("side-note", "SKIP", "not applicable")
            return "done"
        self.run_check("main-check", fn)
        self.assertEqual([r[:2] for r in st.RESULTS], [("side-note", "SKIP"), ("main-check", "PASS")])


if __name__ == "__main__":
    unittest.main()
