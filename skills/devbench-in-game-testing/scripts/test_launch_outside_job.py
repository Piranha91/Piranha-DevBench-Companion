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
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import dbharness as db

MARKER = "dbh-launch-outside-job-c2512"


def is_resolve(argv):
    """The read of the shortcut's target that launch() makes before it starts anything."""
    return argv[0] == "powershell" and "CreateShortcut" in argv[-1] and "Win32_Process" not in argv[-1]


def resolved(argv):
    out = json.dumps({"target": "C:/MO2/ModOrganizer.exe", "cwd": "C:/MO2"})
    return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")


def fake_run(pid=4242, rv=0):
    """Answer the shortcut read and the WMI create; any other process call (Start-Process included) fails the test."""
    def run(argv, *a, **k):
        if is_resolve(argv):
            return resolved(argv)
        if argv[0] == "powershell" and "Win32_Process" in argv[-1] and "Start-Process" not in argv[-1]:
            out = json.dumps({"target": "C:/MO2/ModOrganizer.exe", "args": "moshortcut://:SKSE",
                              "cwd": "C:/MO2", "rv": rv, "pid": pid})
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        raise AssertionError(f"unexpected process call {argv}")
    return run


class _LeaseHome(unittest.TestCase):
    """Each test gets a scratch lock home, so no lease is written to the machine's own."""

    def setUp(self):
        watch = patch.object(db, "_start_loader_watch")
        watch.start()
        self.addCleanup(watch.stop)
        session = patch.object(db, "_session", {})
        session.start()
        self.addCleanup(session.stop)
        if not isinstance(self, LiveLaunchTests):
            identity = patch.object(db, "_process_identity",
                                    lambda pid: dict(pid=pid, exe="ModOrganizer.exe", created=10, parent=1))
            identity.start()
            self.addCleanup(identity.stop)
        self.home = tempfile.mkdtemp(prefix="dbh-lease-home-")
        self.addCleanup(shutil.rmtree, self.home, True)
        p = patch.dict(os.environ, {"IDLE_LOCK_PRIVATE_HOME": self.home})
        p.start()
        self.addCleanup(p.stop)

    def lease_files(self):
        d = os.path.join(self.home, "instances")
        return sorted(f for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []


class LaunchOutsideJobTests(_LeaseHome):
    def test_c2510_still_in_a_job_is_stopped_and_refused(self):
        stopped = []

        def identity(pid, *, terminate=None):
            if terminate:
                self.assertEqual(terminate["pid"], pid)
                stopped.append(pid)
            return dict(pid=pid, exe="ModOrganizer.exe")

        with patch.object(db.subprocess, "run", fake_run()), \
             patch.object(db, "in_any_job", lambda pid=None: True), \
             patch.object(db, "_process_identity", identity), \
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
                if is_resolve(argv):
                    return resolved(argv)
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
        script = [x for x in seen if "Invoke-CimMethod" in x][0]
        self.assertNotIn("Invoke-CimMethod", seen[0], "C2514: the first call must only read the shortcut")
        check, create = script.find("Name='ModOrganizer.exe'"), script.find("Invoke-CimMethod")
        self.assertTrue(0 <= check < create, "C2514: the running-MO2 check is missing or comes after the create")
        self.assertIn("-ieq 'ModOrganizer.exe'", script, "C2514: the check is not limited to an MO2 shortcut")


class InstanceLeaseTests(_LeaseHome):
    """C2520-C2524: launch() leases the instance its shortcut's Mod Organizer serves. Stand-in processes only."""

    def sleeper(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p

    def launch(self, pid):
        with patch.object(db.subprocess, "run", fake_run(pid=pid)), \
             patch.object(db, "in_any_job", lambda pid=None: False), \
             patch.object(db, "launch_window", lambda watch=None: {}):
            return db.launch("C:/lab/SKSE.lnk", watch=True)

    def test_c2520_a_launch_leaves_a_lease_owned_by_this_process_and_the_started_one(self):
        mo2 = self.sleeper()
        w = self.launch(mo2.pid)
        lease = w["instanceLease"]
        self.assertEqual((lease["instance"], lease["mo2Owner"]), ("C:/MO2", True))
        rows = db.instance_lease_status()["leases"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(sorted(o["pid"] for o in rows[0]["owners"] if o["running"]), sorted([os.getpid(), mo2.pid]))

    def test_c2521_another_drivers_lease_refuses_before_anything_is_started(self):
        other = self.sleeper()
        tool = db._lock_tool()
        token, why = tool.take_lease("C:/MO2", "another driver", other.pid)
        self.assertIsNone(why)
        calls = []
        def run(argv, *a, **k):
            calls.append(argv[-1])
            return fake_run()(argv, *a, **k)
        with patch.object(db.subprocess, "run", run), \
             patch.object(db, "in_any_job", lambda pid=None: self.fail("C2521: a process was inspected")):
            with self.assertRaises(db.HarnessError) as cm:
                db.launch("c:/mo2/SKSE.lnk", watch=True)
        self.assertIn("is leased for another driver", str(cm.exception))
        self.assertIn("pid %d" % other.pid, str(cm.exception))
        self.assertFalse(any("Invoke-CimMethod" in c for c in calls), "C2521: the create ran under another's lease")
        self.assertEqual(tool.release_lease("C:/MO2", token, other.pid), "released")

    def test_profile_edit_refuses_another_drivers_lease(self):
        other = self.sleeper()
        tool = db._lock_tool()
        token, why = tool.take_lease(self.home, "other driver", other.pid)
        self.assertIsNone(why)
        with patch.object(db, "instance_blockers", side_effect=AssertionError("edit began before lease")):
            with self.assertRaisesRegex(db.HarnessError, "other driver"):
                db.select_profile(self.home, "New")
        self.assertEqual(tool.release_lease(self.home, token, other.pid), "released")

    def test_c2522_a_refused_start_gives_the_lease_back(self):
        with patch.object(db.subprocess, "run", fake_run()), \
             patch.object(db, "in_any_job", lambda pid=None: None), \
             patch.object(db, "_terminate", lambda pid: None):
            with self.assertRaises(db.HarnessError):
                db.launch("C:/lab/SKSE.lnk", watch=True)
        self.assertEqual(self.lease_files(), [], "C2522: a launch that started nothing kept the instance")

    def test_c2523_teardown_keeps_the_lease_while_the_started_process_runs_and_it_ends_with_it(self):
        mo2 = self.sleeper()
        self.launch(mo2.pid)
        self.assertEqual(db.release_instance(), [{"instance": "C:/MO2", "result": "kept"}])
        rows = db.instance_lease_status()["leases"]
        self.assertEqual([(r["live"], [o["pid"] for o in r["owners"]]) for r in rows], [(True, [mo2.pid])])
        mo2.kill()
        mo2.wait()
        self.assertFalse(db.instance_lease_status()["leases"][0]["live"])
        w = self.launch(self.sleeper().pid)                     # the stale lease is reclaimed, not refused
        self.assertTrue(w["instanceLease"]["token"])

    def test_c2524_the_same_driver_launching_again_is_not_refused_by_its_own_lease(self):
        first = self.launch(self.sleeper().pid)["instanceLease"]
        second = self.launch(self.sleeper().pid)["instanceLease"]
        self.assertEqual(first["token"], second["token"])
        self.assertEqual(len(self.lease_files()), 1)

    def test_c2525_a_shortcut_that_starts_something_else_takes_no_lease(self):
        def run(argv, *a, **k):
            if is_resolve(argv):
                out = json.dumps({"target": "C:/Tools/other.exe", "cwd": "C:/Tools"})
                return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
            return fake_run()(argv, *a, **k)
        with patch.object(db.subprocess, "run", run), \
             patch.object(db, "in_any_job", lambda pid=None: False), \
             patch.object(db, "launch_window", lambda watch=None: {}):
            w = db.launch("C:/lab/other.lnk", watch=True)
        self.assertIsNone(w["instanceLease"])
        self.assertEqual(self.lease_files(), [])

    def test_c2526_sabotage_without_the_lease_step_a_second_driver_is_not_refused(self):
        """The arm that shows C2521 can fail: with lease_instance() made a no-op, the create runs."""
        other = self.sleeper()
        db._lock_tool().take_lease("C:/MO2", "another driver", other.pid)
        with patch.object(db, "lease_instance", lambda instance, purpose="x": None), \
             patch.object(db.subprocess, "run", fake_run()), \
             patch.object(db, "in_any_job", lambda pid=None: False), \
             patch.object(db, "launch_window", lambda watch=None: {}):
            self.assertEqual(db.launch("C:/lab/SKSE.lnk", watch=True)["pid"], 4242)


@unittest.skipUnless(os.name == "nt", "Windows only")
class LiveLaunchTests(_LeaseHome):
    def setUp(self):
        super().setUp()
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
