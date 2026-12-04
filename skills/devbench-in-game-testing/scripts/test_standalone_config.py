"""Known answers: the harness is configured by its own documented settings and reads no other project; no game.
Run: python -m unittest -v test_standalone_config

Run logging (references/run-logging-adapter.md):
    no setting                  no adapter, and runlog_status() says DBH_RUNLOG_PY is not set
    a missing file              no adapter, with that reason
    a file without `Run`        no adapter, with that reason
    a file that fails to load   no adapter, with the error; importing the harness is unaffected
    a working adapter           every call an operation makes reaches it; its failures never reach the caller
    a runlog.py four folders up it is NOT loaded (the lookup an in-checkout copy of this harness once did)
    the old setting name        HOUSECARL_RUNLOG_PY alone loads nothing

Machine configuration (references/configuration.md):
    DBH_CONFIG                  its `video` block is read
    the old setting name        HOUSECARL_HARNESS_CONFIG alone is not read; renamed_settings() says so in one
                                sentence, and video_start()'s refusal carries that sentence
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import dbharness as db

OLD_AND_NEW = ("DBH_CONFIG", "DBH_RUNLOG_PY", "DBH_OBS_VERBOSE",
               "HOUSECARL_HARNESS_CONFIG", "HOUSECARL_RUNLOG_PY", "HOUSECARL_OBS_VERBOSE")

RECORDING_ADAPTER = '''
import json, os
LOG = os.environ["DBH_TEST_ADAPTER_LOG"]

class Run:
    run_id = "r1"
    def __init__(self, op, **kw):
        self._w("open", op, kw)
    def _w(self, *row):
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\\n")
    def __getattr__(self, name):
        def call(*a, **k):
            self._w(name, a, k)
            if name == "liveness":
                raise RuntimeError("the store is unavailable")
            return self
        return call
'''


class _Env(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dbh-standalone-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        clean = {k: v for k, v in os.environ.items() if k not in OLD_AND_NEW}
        p = patch.dict(os.environ, clean, clear=True)
        p.start()
        self.addCleanup(p.stop)
        state, loaded = dict(db._runlog_state), db._RUNLOG
        self.addCleanup(lambda: (db._runlog_state.clear(), db._runlog_state.update(state),
                                 setattr(db, "_RUNLOG", loaded)))

    def write(self, name, text):
        p = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p


class RunLogAdapterTests(_Env):
    def test_no_setting_means_no_adapter_and_says_why(self):
        self.assertIsNone(db._load_runlog())
        st = db.runlog_status()
        self.assertEqual((st["loaded"], st["path"]), (False, None))
        self.assertEqual(st["why"], "DBH_RUNLOG_PY is not set")

    def test_missing_file_is_reported(self):
        os.environ["DBH_RUNLOG_PY"] = os.path.join(self.tmp, "absent.py")
        self.assertIsNone(db._load_runlog())
        self.assertIn("does not exist", db.runlog_status()["why"])

    def test_file_without_run_is_reported(self):
        os.environ["DBH_RUNLOG_PY"] = self.write("norun.py", "X = 1\n")
        self.assertIsNone(db._load_runlog())
        self.assertIn("no callable `Run`", db.runlog_status()["why"])

    def test_file_that_fails_to_load_is_reported_not_raised(self):
        os.environ["DBH_RUNLOG_PY"] = self.write("broken.py", "raise ValueError('bad adapter')\n")
        self.assertIsNone(db._load_runlog())
        self.assertIn("ValueError: bad adapter", db.runlog_status()["why"])

    def test_working_adapter_receives_the_operation_and_its_failures_stay_inside(self):
        log = os.path.join(self.tmp, "calls.jsonl")
        os.environ["DBH_TEST_ADAPTER_LOG"] = log
        os.environ["DBH_RUNLOG_PY"] = self.write("adapter.py", RECORDING_ADAPTER)
        db._RUNLOG = db._load_runlog()
        self.assertTrue(db.runlog_status()["loaded"])
        with db._op("launch") as op:
            op.run.input("shortcut", "x").tally(ok=1)
            op.alive("still waiting")          # the adapter raises here; the operation must not
        with self.assertRaises(db.HarnessError):
            with db._op("wait_ready"):
                raise db.HarnessError("not ready")
        with open(log, encoding="utf-8") as f:
            rows = [json.loads(ln) for ln in f]
        names = [r[0] for r in rows]
        self.assertEqual(rows[0][:2], ["open", "dbharness.launch"])
        self.assertEqual(rows[0][2], {"stage_source": "external-opaque"})
        self.assertEqual(names, ["open", "input", "tally", "liveness", "complete", "open", "refuse"])
        self.assertEqual(rows[-1][1], ["not ready"])

    def test_old_setting_name_loads_nothing(self):
        os.environ["HOUSECARL_RUNLOG_PY"] = self.write("adapter.py", "class Run:\n    pass\n")
        self.assertIsNone(db._load_runlog())
        self.assertEqual(db.runlog_status()["why"], "DBH_RUNLOG_PY is not set")
        self.assertEqual(db.renamed_settings(),
                         ["HOUSECARL_RUNLOG_PY is set but this harness reads DBH_RUNLOG_PY; "
                          "set DBH_RUNLOG_PY to use that value here."])

    def test_a_runlog_four_folders_up_is_not_loaded(self):
        # The layout an in-checkout copy had: <root>/scripts/runlog.py and the harness four folders below <root>.
        marker = os.path.join(self.tmp, "decoy-was-imported")
        self.write("scripts/runlog.py",
                   f"open({marker!r}, 'w').close()\nclass Run:\n    def __init__(self, *a, **k): pass\n")
        dest = os.path.join(self.tmp, "a", "b", "c", "scripts", "dbharness.py")
        os.makedirs(os.path.dirname(dest))
        shutil.copyfile(db.__file__, dest)
        spec = importlib.util.spec_from_file_location("dbharness_copy_under_test", dest)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertIsNone(mod._RUNLOG)
        self.assertFalse(os.path.exists(marker), "the harness imported a runlog.py it was never pointed at")

    def test_the_shipped_example_adapter_records_a_refusal_and_a_selftest_style_run(self):
        example = os.path.join(os.path.dirname(os.path.abspath(db.__file__)), "..", "examples",
                               "runlog_adapter_example.py")
        log = os.path.join(self.tmp, "example.jsonl")
        os.environ["DBH_RUNLOG_PY"], os.environ["DBH_RUNLOG_EXAMPLE_FILE"] = example, log
        db._RUNLOG = db._load_runlog()
        self.assertEqual(db.runlog_status()["why"], None)
        with self.assertRaises(db.HarnessError):
            with db._op("launch") as op:
                op.run.input("shortcut", "D:/somewhere/private/SKSE.lnk")
                raise db.HarnessError("no launch shortcut")
        with db._RUNLOG.Run("dbharness-selftest", stage_source="counted") as r:
            r.feature("checks", 3, "checks", at="final")
            r.stage("checks", "harness self-test", total=3, unit="checks")
            r.progress(3)
            r.tally(ok=2, failed=1, skipped=0)
            r.refuse("1 check(s) failed", exit_code=1)
        with open(log, encoding="utf-8") as f:
            text = f.read()
        rows = [json.loads(ln) for ln in text.splitlines()]
        self.assertNotIn("private", text, "the example adapter wrote an input's value, which can be a path")
        self.assertEqual([r["event"] for r in rows],
                         ["start", "input", "end", "start", "feature", "stage", "progress", "tally", "end"])
        self.assertEqual((rows[2]["outcome"], rows[2]["reason"]), ("refused", "no launch shortcut"))
        self.assertEqual(rows[-1]["outcome"], "refused", "leaving the `with` block replaced the refusal")


class MachineConfigTests(_Env):
    def setUp(self):
        super().setUp()
        state = dict(db._video)
        self.addCleanup(lambda: (db._video.clear(), db._video.update(state)))
        db._video.update(policy=None, config_loaded=False, orig_override=None, ffmpeg=None)
        self.cfg = self.write("machine.json", json.dumps({"video": {
            "ffmpeg": "D:/tools/ffmpeg.exe", "policy": {"confirmed_by": "offline test"}}}))

    def test_dbh_config_video_block_is_read(self):
        os.environ["DBH_CONFIG"] = self.cfg
        db.video_configure()
        self.assertEqual(db._video["ffmpeg"], "D:/tools/ffmpeg.exe")
        self.assertEqual(db._video["policy"]["confirmed_by"], "offline test")
        self.assertEqual(db.renamed_settings(), [])

    def test_old_setting_name_is_not_read_and_the_refusal_says_so(self):
        os.environ["HOUSECARL_HARNESS_CONFIG"] = self.cfg
        db.video_configure()
        self.assertIsNone(db._video["ffmpeg"])
        self.assertIsNone(db._video["policy"])
        sentence = ("HOUSECARL_HARNESS_CONFIG is set but this harness reads DBH_CONFIG; "
                    "set DBH_CONFIG to use that value here.")
        self.assertEqual(db.renamed_settings(), [sentence])
        with patch.object(db, "obs_launch", side_effect=AssertionError("OBS must not be started")):
            with self.assertRaises(db.HarnessError) as cm:
                db.video_start(os.path.join(self.tmp, "out"), "label")
        self.assertIn("no confirmed recording policy", str(cm.exception))
        self.assertIn(sentence, str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "out")), "a refused start made its folder")

    def test_both_names_set_reports_nothing(self):
        os.environ["HOUSECARL_HARNESS_CONFIG"] = self.cfg
        os.environ["DBH_CONFIG"] = self.cfg
        self.assertEqual(db.renamed_settings(), [])


if __name__ == "__main__":
    unittest.main()
