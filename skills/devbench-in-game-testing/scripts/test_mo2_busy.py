"""Known answers: a running MO2 blocks a profile edit only when it can rewrite that instance's files (C2500-C2501);
no game, no MO2. Run: python -m unittest -v test_mo2_busy

The process table is faked at the subprocess boundary (tasklist and the CIM query), so the harness's own parsing runs.

    C2500  another portable instance's MO2 is running: select_profile on this instance edits the file, and names the
           other MO2 as ignored
    C2501  this instance's own MO2 is running: select_profile refuses and leaves the file as it was
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import dbharness as db

INI = "[General]\nselected_profile=@ByteArray(Old)\n"


class Mo2BusyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="mo2busy-")
        env = patch.dict(os.environ, IDLE_LOCK_PRIVATE_HOME=os.path.join(self.root, "lease-home"))
        env.start()
        self.addCleanup(env.stop)
        self.lab = os.path.join(self.root, "Lab Instance")
        self.other = os.path.join(self.root, "Other Instance")
        for d in (self.lab, self.other):
            os.makedirs(os.path.join(d, "profiles", "New"))
            with open(os.path.join(d, "ModOrganizer.ini"), "w", encoding="utf-8") as fh:
                fh.write(INI)
        self.ini = os.path.join(self.lab, "ModOrganizer.ini")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def fake_run(self, mo2_home):
        exe = os.path.join(mo2_home, "ModOrganizer.exe")

        def run(argv, *a, **k):
            if argv[0] == "tasklist":
                out = '"Image Name","PID"\n"explorer.exe","100"\n"ModOrganizer.exe","4242"\n'
            elif argv[0] == "powershell" and "ModOrganizer.exe" in argv[-1]:
                out = f"4242|{exe}\n"
            else:
                raise AssertionError(f"unexpected process call {argv}")
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        return run

    def test_c2500_another_instances_mo2_does_not_refuse(self):
        with patch.object(db.subprocess, "run", self.fake_run(self.other)):
            try:
                r = db.select_profile(self.lab, "New")
            except db.HarnessError as e:
                self.fail(f"C2500: another instance's MO2 refused the edit: {e}")
        self.assertEqual(db.selected_profile(self.lab), "New", "C2500: the profile was not selected")
        self.assertEqual(len(r.get("ignored_mo2") or []), 1, f"C2500: the other MO2 is not named as ignored: {r}")
        self.assertIn(os.path.join(self.other, "ModOrganizer.exe"), r["ignored_mo2"][0])

    def test_c2501_this_instances_mo2_refuses(self):
        with patch.object(db.subprocess, "run", self.fake_run(self.lab)):
            with self.assertRaises(db.HarnessError, msg="C2501: the lab's own MO2 running did not refuse") as cm:
                db.select_profile(self.lab, "New")
        self.assertIn("this instance's", str(cm.exception), f"C2501: refused for another reason: {cm.exception}")
        with open(self.ini, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), INI, "C2501: the file changed despite the refusal")


if __name__ == "__main__":
    unittest.main()
