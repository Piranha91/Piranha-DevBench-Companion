"""Exercise the installed example through the real harness and scratch instance files."""
from argparse import Namespace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dbharness as db
import smoke_driver as smoke
from sessionguard import Refusal


class SmokeDriver(unittest.TestCase):
    def replace(self, obj, name, *args, **kw):
        changer = patch.object(obj, name, *args, **kw)
        self.addCleanup(changer.stop)
        return changer.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        (root / "profiles" / "Trial").mkdir(parents=True)
        self.ini = root / "ModOrganizer.ini"
        self.original = b"selected_profile=@ByteArray(Original)\r\n"
        self.ini.write_bytes(self.original)
        self.lnk = root / "test.lnk"
        self.lnk.touch()
        slot = root / "slot"
        slot.write_text(json.dumps(dict(token="fixture", **{"class": "game"})))
        env = patch.dict(os.environ, IDLE_LOCK_SLOT_FILE=str(slot), IDLE_LOCK_SLOT="fixture",
                         IDLE_LOCK_PRIVATE_HOME=str(root / "leases"))
        env.start()
        self.addCleanup(env.stop)
        self.args = Namespace(instance=str(root), profile="Trial", shortcut=str(self.lnk), cell="Target",
                              plugin="Control.esp", out=str(root / "run"), execute=True)
        self.replace(db, "_cfg", dict(db._cfg))
        self.replace(db, "_session", {})
        self.watch = self.replace(db, "_start_loader_watch")
        self.replace(db, "_backup_hashes", {})
        self.replace(db, "_RUNLOG", None)
        self.replace(db, "_exe_running", return_value=[])
        self.replace(db, "_mo2_processes", return_value=[])
        self.replace(db, "_shortcut_target", return_value={"target": str(root / "ModOrganizer.exe")})
        self.replace(db, "_start_outside_job", return_value={"rv": 0, "pid": 1000})
        self.replace(db, "in_any_job", return_value=False)
        self.replace(db._lock_tool(), "lease_add_owner", return_value=True)
        self.replace(db.time, "sleep")
        self.table = {1000: dict(pid=1000, parent=1, created=11, exe="ModOrganizer.exe"),
                      2000: dict(pid=2000, parent=1000, created=12, exe="SkyrimSE.exe")}
        self.replace(db, "_process_identity", side_effect=self.table.get)
        self.h = dict(ok=True, pid=2000, exe="SkyrimSE.exe", vr=False, lastLifecycle="dataLoaded")
        self.replace(db, "health", return_value=self.h)
        self.replace(db, "post", side_effect=self.respond)
        self.replace(db, "shot", side_effect=AssertionError("unexpected capture"))
        self.commands = []
        self.version = "1.36.0"
        self.hour = 1.0

    def respond(self, tool, args, **kwargs):
        if tool == "console":
            self.commands.append(args["command"])
            if args["command"] == "qqq":
                self.table.clear()
            return {"queued": True}
        if tool == "inspect" and args["kind"] == "state":
            return {"version": self.version}
        if tool == "inspect" and args["kind"] == "scene":
            if not self.commands:
                return {"cell": None, "blockedBy": [{"name": "Main Menu"}]}
            self.hour += 0.01
            return {"cell": {"editorId": "Target", "formId": "0x1"}, "gameHour": self.hour}
        if tool == "menu":
            return {"openMenus": ["HUD Menu"], "messageBoxOpen": False}
        if tool == "papyrus" and args["function"] == "IsDead":
            return {"returned": False}
        if tool == "inspect" and args["kind"] == "mods":
            return {"plugins": [{"name": "Control.esp", "index": 0}]}
        self.fail((tool, args))

    def test_lifecycle(self):
        real_restore = smoke.restore
        self.addCleanup(self.watch.assert_called_once_with, self.table[1000])

        def check_lease(*args):
            self.assertTrue(db._driver_holds(self.args.instance))
            restored = real_restore(*args)
            self.assertTrue(db._driver_holds(self.args.instance))
            return restored

        self.replace(smoke, "restore", side_effect=check_lease)
        self.assertIsNone(smoke.run(self.args)["failure"])
        self.assertEqual(self.commands, ["coc Target", "qqq"])
        self.assertEqual(self.ini.read_bytes(), self.original)
        self.assertFalse(Path(str(self.ini) + db.PROFILE_BAK_SUFFIX).exists())
        self.assertFalse(db.instance_lease_status()["leases"])
        rows = [json.loads(line) for line in (self.root / "run" / "smoke.jsonl").read_text().splitlines()]
        self.assertTrue(any(row.get("step") == "world" for row in rows))

    def test_readiness_failure_quits_and_restores_without_entering_a_world(self):
        self.version = None
        with self.assertRaisesRegex(Refusal, "main-thread"):
            smoke.run(self.args)
        self.assertEqual(self.commands, ["qqq"])
        self.assertEqual(self.ini.read_bytes(), self.original)

    def test_missing_plugin_control_fails_and_restores(self):
        self.args.plugin = "Missing.esp"
        with self.assertRaisesRegex(Refusal, "arm is wrong"):
            smoke.run(self.args)
        self.assertEqual(self.commands, ["coc Target", "qqq"])
        self.assertEqual(self.ini.read_bytes(), self.original)

    def test_budget_expiry_before_launch_restores_selection(self):
        self.replace(smoke.Deadline, "check", side_effect=Refusal("budget expired"))
        with self.assertRaisesRegex(Refusal, "budget expired"):
            smoke.run(self.args)
        db._start_outside_job.assert_not_called()
        self.assertEqual(self.ini.read_bytes(), self.original)

    def test_cleanup_refusal_still_attempts_other_actions(self):
        self.version = None
        self.replace(db, "teardown", side_effect=db.HarnessError("identity changed"))
        with self.assertRaisesRegex(Refusal, "identity changed") as result:
            smoke.run(self.args)
        self.assertIn("main-thread", str(result.exception))
        self.assertEqual(self.commands, [])
        self.assertEqual(self.ini.read_bytes(), self.original)

    def test_wrong_hold_or_missing_opt_in_refuses_before_edits(self):
        self.args.execute = False
        with self.assertRaises(Refusal):
            smoke.run(self.args)
        self.args.execute = True
        with patch.dict(os.environ, IDLE_LOCK_SLOT="unrelated"):
            with self.assertRaises(Refusal):
                smoke.run(self.args)
        self.assertEqual(self.ini.read_bytes(), self.original)
        db._start_outside_job.assert_not_called()
