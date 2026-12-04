"""Known answers: launch() starts MO2 outside the caller's job object (C2510-C2512); no game, no MO2.
Run: python -m unittest -v test_launch_outside_job

A Claude Code shell runs in a job that forbids breakaway, and MO2 spawns the game with CREATE_BREAKAWAY_FROM_JOB,
so a launch that inherits the job ends on MO2's "Cannot launch program" dialog with ERROR_ACCESS_DENIED.

    C2510  the started process is still in a job: launch() stops it by its pid and refuses
    C2511  the started process is gone at once: launch() refuses without blaming a job and stops nothing
    C2512  live: a real shortcut started from a job-bound shell gives a process that is in no job (skipped
           when this test itself is not in a job, since then nothing tells the two launch paths apart)
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import dbharness as db

MARKER = "dbh-launch-outside-job-c2512"


def fake_run(pid=4242, rv=0):
    """Answer only the WMI create; any other process call (Start-Process included) fails the test."""
    def run(argv, *a, **k):
        if argv[0] == "powershell" and "Win32_Process" in argv[-1] and "Start-Process" not in argv[-1]:
            out = json.dumps({"target": "C:/MO2/ModOrganizer.exe", "args": "moshortcut://:SKSE",
                              "cwd": "C:/MO2", "rv": rv, "pid": pid})
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        raise AssertionError(f"unexpected process call {argv}")
    return run


class LaunchOutsideJobTests(unittest.TestCase):
    def test_c2510_still_in_a_job_is_stopped_and_refused(self):
        stopped = []
        with patch.object(db.subprocess, "run", fake_run()), \
             patch.object(db, "in_any_job", lambda pid=None: True), \
             patch.object(db, "_terminate", stopped.append), \
             patch.object(db, "launch_window", lambda watch=None: self.fail("C2510: the window step ran")):
            with self.assertRaises(db.HarnessError) as cm:
                db.launch("C:/lab/SKSE.lnk", watch=True)
        self.assertIn("job object", str(cm.exception), "C2510: the refusal does not name the job")
        self.assertEqual(stopped, [4242], "C2510: the started process was not stopped by its pid")

    def test_c2511_gone_at_once_is_refused_without_a_kill(self):
        stopped = []
        with patch.object(db.subprocess, "run", fake_run()), \
             patch.object(db, "in_any_job", lambda pid=None: None), \
             patch.object(db, "_terminate", stopped.append):
            with self.assertRaises(db.HarnessError) as cm:
                db.launch("C:/lab/SKSE.lnk", watch=True)
        self.assertIn("exited at once", str(cm.exception), "C2511: the refusal does not say it exited")
        self.assertNotIn("job object", str(cm.exception), "C2511: a vanished process was blamed on a job")
        self.assertEqual(stopped, [], "C2511: something was stopped")

    def test_c2513_a_running_mod_organizer_refuses_and_starts_nothing(self):
        # The script's reply when the shortcut targets ModOrganizer.exe and one is already running:
        # no pid, because nothing was created. One process is a bare string, two are a list.
        for busy in ("77 S:/Other/ModOrganizer.exe",
                     ["77 S:/Other/ModOrganizer.exe", "78 C:/MO2/ModOrganizer.exe"]):
            def run(argv, *a, _busy=busy, **k):
                out = json.dumps({"target": "C:/MO2/ModOrganizer.exe", "args": "moshortcut://:SKSE",
                                  "cwd": "C:/MO2", "busy": _busy})
                return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
            stopped = []
            with patch.object(db.subprocess, "run", run), \
                 patch.object(db, "in_any_job", lambda pid=None: self.fail("C2513: a process was inspected")), \
                 patch.object(db, "_terminate", stopped.append), \
                 patch.object(db, "launch_window", lambda watch=None: self.fail("C2513: the window step ran")):
                with self.assertRaises(db.HarnessError) as cm:
                    db.launch("C:/lab/SKSE.lnk", watch=True)
            self.assertIn("already running", str(cm.exception), "C2513: the refusal does not say why")
            self.assertIn("S:/Other/ModOrganizer.exe", str(cm.exception), "C2513: the running MO2 is not named")
            self.assertNotIn("WMI could not start", str(cm.exception), "C2513: blamed on WMI")
            self.assertEqual(stopped, [], "C2513: something was stopped")

    def test_c2514_the_script_checks_before_it_creates(self):
        # The guard lives in the PowerShell the harness runs: the Mod Organizer check must come before
        # the create, and only for a shortcut that targets ModOrganizer.exe.
        seen = []
        def run(argv, *a, **k):
            seen.append(argv[-1])
            return fake_run()(argv, *a, **k)
        with patch.object(db.subprocess, "run", run), \
             patch.object(db, "in_any_job", lambda pid=None: False), \
             patch.object(db, "launch_window", lambda watch=None: {}):
            db.launch("C:/lab/SKSE.lnk", watch=True)
        script = seen[0]
        check, create = script.find("Name='ModOrganizer.exe'"), script.find("Invoke-CimMethod")
        self.assertTrue(0 <= check < create, "C2514: the running-MO2 check is missing or comes after the create")
        self.assertIn("-ieq 'ModOrganizer.exe'", script, "C2514: the check is not limited to an MO2 shortcut")


@unittest.skipUnless(os.name == "nt", "Windows only")
class LiveLaunchTests(unittest.TestCase):
    def setUp(self):
        if db.in_any_job() is not True:
            self.skipTest("this test process is not in a job, so a launch inside and outside one look alike")
        self.root = tempfile.mkdtemp(prefix="launchjob-")
        self.lnk = os.path.join(self.root, "sleeper.lnk")
        ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                          r"System32\WindowsPowerShell\v1.0\powershell.exe")
        args = f"-NoProfile -WindowStyle Hidden -Command \"Start-Sleep 20 # {MARKER}\""
        q = lambda s: s.replace("'", "''")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(self.lnk)}'); "
                        f"$s.TargetPath='{q(ps)}'; $s.Arguments='{q(args)}'; "
                        f"$s.WorkingDirectory='{q(self.root)}'; $s.Save()"], check=True)

    def tearDown(self):
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "
                        f"'*{MARKER}*' -and $_.ProcessId -ne $PID }} | "
                        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue }"],
                       capture_output=True)
        shutil.rmtree(self.root, ignore_errors=True)

    def started_pids(self):
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "
                              f"'*{MARKER}*' -and $_.Name -eq 'powershell.exe' -and $_.ProcessId -ne $PID }} | "
                              "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True).stdout
        return [int(x) for x in out.split()]

    def test_c2512_real_shortcut_starts_outside_the_job(self):
        try:
            db.launch(self.lnk, watch=True)
        except db.HarnessError as e:
            self.fail(f"C2512: launch refused: {e}")
        pids = []
        for _ in range(20):
            pids = self.started_pids()
            if pids:
                break
            time.sleep(0.5)
        self.assertTrue(pids, "C2512: the shortcut's process was not found")
        for pid in pids:
            self.assertIs(db.in_any_job(pid), False, f"C2512: started process {pid} is inside a job")


if __name__ == "__main__":
    unittest.main()
