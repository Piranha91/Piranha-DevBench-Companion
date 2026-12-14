"""Known answers for idle_lock.py: exe-only matching, stale-lock reporting, bounded waits, atomic refusal and release
on job end, failure, maximum and release file; the machine slot (two waiters released by one event, exactly one
holds; stale reclamation; a release never removes another holder's slot; nesting) and its sabotage arm (a
non-exclusive create turns the race test red); the classes (c1-c9) and the small lane and queue-time check (s1-s8).
Light: starts only `python` and `bash` children (s6 allocates up to 600 MB for a few seconds).

    python test_idle_lock.py
    IDLE_LOCK_SOURCE=<candidate idle_lock.py> python test_idle_lock.py   # test a candidate before deploying

Every test runs on a scratch lock home and scratch runs roots (IDLE_LOCK_PRIVATE_HOME, IDLE_LOCK_PRIVATE_ROOT), so
the machine's own queue, settings and leases are never read or written. The heavy programs are a fixture list.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

os.environ.setdefault("IDLE_LOCK_PRIVATE_ROOT", "1")   # every test here runs on its own scratch runs root

HERE = Path(__file__).resolve().parent
REAL = HERE / "idle_lock.py"
SOURCE = Path(os.environ.get("IDLE_LOCK_SOURCE") or REAL)
#: A scratch lock home for the whole test process and its children, holding the fixture settings.
_HOME = tempfile.mkdtemp(prefix="idle-lock-test-home-")
(Path(_HOME) / "settings.json").write_text(json.dumps(
    {"heavy_programs": [r"\w+probe", "conflictdiff"], "exempt": ["D:\\Tools\\MO2\\ModOrganizer.exe"]}),
    encoding="utf-8")
os.environ["IDLE_LOCK_PRIVATE_HOME"] = _HOME
import atexit                                                    # noqa: E402
import shutil                                                    # noqa: E402
atexit.register(shutil.rmtree, _HOME, True)
#: lane_wait.py is a caller's own queue-waiting script; its tests run only against a copy named here.
LANE_WAIT = Path(os.environ.get("LANE_WAIT_SOURCE") or "-")
#: The queue tests' scratch roots go here when set (a run folder deeper than a real runs root's two lock levels).
SCRATCH = os.environ.get("IDLE_LOCK_TEST_SCRATCH") or None
if SCRATCH:
    Path(SCRATCH).mkdir(parents=True, exist_ok=True)
#: Loads idle_lock from a source path with __file__ at the real path (its imports resolve from there).
LOADER = ("import sys, types; from pathlib import Path; m = types.ModuleType('idle_lock'); m.__file__ = %r; "
          "sys.modules['idle_lock'] = m; exec(compile(Path(%r).read_text(encoding='utf-8'), %r, 'exec'), m.__dict__)")


def load(source):
    ns = {}
    exec(LOADER % (str(REAL), str(source), str(REAL)), ns)
    return ns["m"]


L = load(SOURCE)

DEAD_PID = 999999991


def fixture_bash():
    bash = L.git_bash() if os.name == "nt" else shutil.which("bash")
    if not bash:
        raise RuntimeError("offline shell fixtures require Git Bash on Windows or Bash on PATH")
    return bash


def cli(source, *argv, isolated=False):
    """argv running idle_lock's main() from `source`, as `python idle_lock.py ARGV` would."""
    code = LOADER % (str(REAL), str(source), str(REAL))
    if isolated:
        code += "; m.proc_table = lambda: {}"  # no machine waiters in the private test queue
    code += "; sys.exit(m.main(%r))" % (list(argv),)
    return [sys.executable, "-c", code]


def opts(root, **kw):
    o = argparse.Namespace(min_free_gb=16.0, max_cpu=None, exempt=list(L.DEFAULT_EXEMPT), runs_root=str(root),
                           own_lock=None, checks=3, ok_interval_s=0.0, busy_interval_s=0.0,
                           pause_file=str(Path(root) / "PAUSE-MACHINE-not-here"))
    for k, v in kw.items():
        setattr(o, k, v)
    return o


def snap(*procs, free_mb=40000):
    base = [{"name": "explorer.exe", "pid": 10, "ppid": 1, "cmd": "C:\\Windows\\explorer.exe"}]
    return {"freeMB": free_mb, "processes": base + [dict(p, ppid=p.get("ppid", 1)) for p in procs], "self": 5}


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class ExeOnly(unittest.TestCase):
    """KA1: a command line naming a probe in a non-probe process must not block; the executables must."""

    def test_watchers_naming_probes_do_not_block(self):
        with tempfile.TemporaryDirectory() as d:
            s = snap({"name": "grep.exe", "pid": 136500, "cmd": "grep -c proofprobe log.txt"},
                     {"name": "python.exe", "pid": 7, "cmd": "python holdlock_grid.py --check-only"},
                     {"name": "bash.exe", "pid": 8, "cmd": "bash -c 'tail -f viewprobe.exe.log'"},
                     {"name": "powershell.exe", "pid": 9, "cmd": "powershell Get-Process viewprobe"})
            r = L.check(opts(d), snap=s)
            self.assertTrue(r["idle"], r)
            self.assertIn("grep.exe pid 136500", r["noted"])

    def test_probe_game_loader_and_dotnet_host_block(self):
        with tempfile.TemporaryDirectory() as d:
            for p in ({"name": "viewprobe.exe", "pid": 20, "cmd": "X:\\vp\\viewprobe.exe --x"},
                      {"name": "contactprobe.exe", "pid": 21, "cmd": "contactprobe.exe"},
                      {"name": "dotnet.exe", "pid": 22, "cmd": "dotnet exec S:\\b\\overlapprobe.dll --json"},
                      {"name": "SkyrimSE.exe", "pid": 23, "cmd": "SkyrimSE.exe"},
                      {"name": "skse64_loader.exe", "pid": 24, "cmd": "skse64_loader.exe"},
                      {"name": "ModOrganizer.exe", "pid": 25, "cmd": "\"X:\\Instance\\ModOrganizer.exe\""}):
                r = L.check(opts(d), snap=snap(p))
                self.assertFalse(r["idle"], p)
                self.assertIn("pid %d" % p["pid"], r["reasons"][0])

    def test_exempt_mo2_and_other_dotnet_programs_do_not_block(self):
        with tempfile.TemporaryDirectory() as d:
            s = snap({"name": "ModOrganizer.exe", "pid": 30, "cmd": "\"D:\\Tools\\MO2\\ModOrganizer.exe\""},
                     {"name": "dotnet.exe", "pid": 31, "cmd": "dotnet other-tool.dll --note viewprobe"})
            self.assertTrue(L.check(opts(d), snap=s)["idle"])

    def test_low_memory_and_unreadable_snapshot_are_reasons(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIn("free memory", L.check(opts(d), snap=snap(free_mb=8000))["reasons"][0])
            self.assertIn("unavailable", L.check(opts(d), snap={"processes": None})["reasons"][0])


class Snapshot(unittest.TestCase):
    def test_control_character_in_a_command_line_does_not_refuse_the_snapshot(self):
        cmd = "a" + chr(9) + "b" + chr(1)                       # raw control characters inside the JSON string
        raw = '{"freeKB":40000000,"processes":[{"Name":"x.exe","ProcessId":3,"ParentProcessId":1,"CommandLine":"%s"}]}' % cmd
        with self.assertRaises(ValueError):
            json.loads(raw)                                     # the strict parse machineidle uses refuses it
        fake = argparse.Namespace(returncode=0, stdout=raw, stderr="")
        from unittest import mock
        with mock.patch.object(L.subprocess, "run", lambda *a, **k: fake):
            s = L.snapshot()
        self.assertEqual(s["processes"][0]["name"], "x.exe")
        self.assertEqual(s["processes"][0]["cmd"], cmd)


class Locks(unittest.TestCase):
    """KA2: a dead holder's lock is reported as stale, with its pid, and left in place."""

    def test_dead_holder_is_reported_not_removed(self):
        with tempfile.TemporaryDirectory() as d:
            lk = Path(d) / "lane" / "HEAVY-LOCK.json"
            lk.parent.mkdir()
            lk.write_text(json.dumps({"pid": DEAD_PID, "purpose": "render", "started": "x"}), encoding="utf-8")
            r = L.check(opts(d), snap=snap())
            self.assertFalse(r["idle"])
            self.assertIn("STALE", r["reasons"][0])
            self.assertIn(str(DEAD_PID), r["reasons"][0])
            self.assertTrue(lk.exists())

    def test_live_holder_own_lock_and_past_maximum(self):
        with tempfile.TemporaryDirectory() as d:
            lk = Path(d) / "a" / "b" / "GAME-LOCK.json"
            lk.parent.mkdir(parents=True)
            lk.write_text(json.dumps({"pid": os.getpid(), "purpose": "lab", "deadlineEpoch": time.time() - 3600,
                                      "maxMinutes": 1}), encoding="utf-8")
            r = L.check(opts(d), snap=snap())
            self.assertIn("PAST its stated maximum", r["reasons"][0])
            self.assertTrue(L.check(opts(d, own_lock=str(lk)), snap=snap())["idle"])

    def test_log_file_beside_a_lock_is_not_a_lock(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "lane").mkdir()
            (Path(d) / "lane" / L.LOG_NAME).write_text("{}\n")
            self.assertEqual(L.find_locks(d), [])

    def test_take_is_atomic_and_refuses_a_live_holder_without_overwriting(self):
        with tempfile.TemporaryDirectory() as d:
            lk = Path(d) / "HEAVY-LOCK.json"
            self.assertIsNone(L.take(lk, "first", 5))
            before = lk.read_text(encoding="utf-8")
            msg = L.take(lk, "second", 5)
            self.assertIn("refusing", msg)
            self.assertIn("held by running pid %d" % os.getpid(), msg)
            self.assertEqual(lk.read_text(encoding="utf-8"), before)
            c = json.loads(before)
            for k in ("pid", "started", "purpose", "maxMinutes"):
                self.assertIn(k, c)
            L.release(lk, "test")
            self.assertFalse(lk.exists())


class BoundedWait(unittest.TestCase):
    """KA3: a wait with a timeout returns, naming why."""

    def test_busy_forever_wait_returns_false_at_its_timeout(self):
        clk, lines = FakeClock(), []
        busy = lambda: {"idle": False, "reasons": ["running viewprobe.exe pid 1"], "noted": []}
        o = opts(".", busy_interval_s=60.0)
        ok = L.wait_idle(o, 30, checker=busy, sleep=clk.sleep, clock=clk, out=lambda *a, **k: lines.append(a[0]))
        self.assertFalse(ok)
        self.assertLessEqual(clk.t, 30 * 60)
        self.assertIn("gave up", lines[-1])
        self.assertIn("viewprobe", lines[-1])
        self.assertEqual(sum("waiting since" in x for x in lines), 1)   # printed once per change

    def test_idle_needs_consecutive_checks(self):
        clk, seq = FakeClock(), iter([True, True, False, True, True, True])
        chk = lambda: {"idle": next(seq), "reasons": ["x"], "noted": []}
        self.assertTrue(L.wait_idle(opts(".", checks=3), 10, checker=chk, sleep=clk.sleep, clock=clk,
                                    out=lambda *a, **k: None))


class Hold(unittest.TestCase):
    """Every holder releases: job ends, fails, exceeds its maximum, release file, wait timeout; each logged."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.lock = Path(self.d.name) / "HEAVY-LOCK.json"
        os.environ["DBH_RUNLOG_DIR"] = str(Path(self.d.name) / "runlog")

    def tearDown(self):
        self.d.cleanup()

    def hold_opts(self, **kw):
        o = opts(self.d.name, lock=str(self.lock), purpose="test", max_min=1.0, wait_timeout_min=1.0, take_first=False,
                 no_wait=True, ready_file=None, release_file=None)
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def last_log(self):
        return json.loads((self.lock.parent / L.LOG_NAME).read_text(encoding="utf-8").splitlines()[-1])

    def test_job_end_and_failure_release(self):
        self.assertEqual(L.hold(self.hold_opts(), [sys.executable, "-c", "pass"]), 0)
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.last_log()["reason"], "job-ended")
        self.assertEqual(L.hold(self.hold_opts(), [sys.executable, "-c", "raise SystemExit(5)"]), 5)
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.last_log()["reason"], "job-failed")

    def test_job_over_its_maximum_is_stopped_and_released(self):
        t0 = time.time()
        code = L.hold(self.hold_opts(max_min=0.05), [sys.executable, "-c", "import time; time.sleep(120)"])
        self.assertEqual(code, 124)
        self.assertLess(time.time() - t0, 60)
        self.assertFalse(self.lock.exists())
        self.assertEqual(self.last_log()["reason"], "max-exceeded")

    def test_release_file_and_maximum_without_a_job(self):
        rel = Path(self.d.name) / "RELEASE"
        rel.write_text("")
        self.assertEqual(L.hold(self.hold_opts(release_file=str(rel)), []), 3)    # a leftover RELEASE refuses
        self.assertFalse(self.lock.exists())
        rel.unlink()
        self.assertEqual(L.hold(self.hold_opts(release_file=str(rel)), [], sleep=lambda s: rel.write_text("")), 0)
        self.assertEqual(self.last_log()["reason"], "release-file")
        clk = FakeClock()
        self.assertEqual(L.hold(self.hold_opts(max_min=0.5), [], sleep=clk.sleep, clock=clk), 124)
        self.assertEqual(self.last_log()["reason"], "max-exceeded")
        self.assertFalse(self.lock.exists())

    def test_take_first_wait_timeout_releases_and_ready_file(self):
        ready = Path(self.d.name) / "IDLE-READY"
        o = self.hold_opts(take_first=True, no_wait=False, ready_file=str(ready))
        self.assertEqual(L.hold(o, [], waiter=lambda own: False), 2)
        self.assertFalse(self.lock.exists())
        self.assertFalse(ready.exists())
        self.assertEqual(self.last_log()["reason"], "wait-timeout")
        seen = []
        o.release_file = str(Path(self.d.name) / "REL")
        self.assertEqual(L.hold(o, [], waiter=lambda own: seen.append(own) or True,
                                sleep=lambda s: Path(o.release_file).write_text("")), 0)
        self.assertEqual(seen, [self.lock])            # the wait excludes the holder's own lock
        self.assertTrue(ready.exists())

    def test_refused_when_held(self):
        self.lock.write_text(json.dumps({"pid": os.getpid(), "purpose": "other"}), encoding="utf-8")
        self.assertEqual(L.hold(self.hold_opts(), [sys.executable, "-c", "pass"]), 3)
        self.assertEqual(json.loads(self.lock.read_text())["purpose"], "other")

    def test_cli_end_to_end(self):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        r = subprocess.run(cli(SOURCE, "hold", "--lock", str(self.lock), "--purpose", "cli",
                               "--max-min", "1", "--wait-timeout-min", "1", "--no-wait", "--runs-root", self.d.name, "--",
                               sys.executable, "-c", "print('job-' + 'ran' * 2)"), capture_output=True, text=True,
                           env=env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("job-ranran", r.stdout)       # computed by the job: no path or command line holds it
        self.assertFalse(self.lock.exists())


#: One waiter in its own process: blocks until the GO file (the one event), passes the real lock check, waits until
#: both waiters have passed it (the race of 2026-10-16), then holds its lock until its RELEASE file appears.
WAITER = r'''
import argparse, sys, time, types
from pathlib import Path
real, src, root, name = sys.argv[1:5]
m = types.ModuleType("idle_lock"); m.__file__ = real; sys.modules["idle_lock"] = m
exec(compile(Path(src).read_text(encoding="utf-8"), real, "exec"), m.__dict__)
L = m
L.SLOT_RETRY_S = 0.3
root = Path(root)
lock = root / ("lane-" + name) / ("HEAVY-LOCK-" + name)
lock.parent.mkdir(exist_ok=True)
o = argparse.Namespace(min_free_gb=16.0, max_cpu=None, exempt=[], runs_root=str(root), own_lock=None, checks=1,
                       ok_interval_s=0.0, busy_interval_s=0.2, lock=str(lock), purpose="ka " + name, max_min=2.0,
                       wait_timeout_min=1.5, take_first=True, no_wait=True, ready_file=None,
                       release_file=str(root / ("RELEASE-" + name)), turn_poll_s=0.3,
                       pause_file=str(root / "PAUSE-MACHINE-not-here"))
real_take = L.take_slot

def gated(*a, **k):
    """Both waiters past their turn check, released by one event, then both try the exclusive create."""
    if not (root / ("PASSED-" + name)).exists():
        while not (root / "GO").exists():
            time.sleep(0.02)
        (root / ("PASSED-" + name)).write_text("")
        t = time.time()
        while len(list(root.glob("PASSED-*"))) < 2 and time.time() - t < 20:
            time.sleep(0.01)
    return real_take(*a, **k)
L.take_slot = gated

def waiter(own):
    return True

(root / ("STARTED-" + name)).write_text("")
sys.exit(L.hold(o, [], waiter=waiter, sleep=lambda s: time.sleep(min(s, 0.2))))
'''

SLOT_LINE = "SLOT_FLAGS = os.O_CREAT | os.O_EXCL | os.O_WRONLY"
SABOTAGED = "SLOT_FLAGS = os.O_CREAT | os.O_WRONLY | os.O_TRUNC"


def until(cond, timeout_s, step=0.05):
    end = time.time() + timeout_s
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


class MachineSlot(unittest.TestCase):
    """KA4: two --take-first waiters (both skip the queue order) released by one event in separate processes: exactly
    one takes the machine, the other waits (it does not refuse) and takes it only after the first releases."""

    def race(self, source):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            drv = root / "waiter.py"
            drv.write_text(WAITER, encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(root / "runlog"))
            env.pop(L.SLOT_ENV, None)
            outs = {n: open(root / ("out-" + n), "w+", encoding="utf-8") for n in "AB"}
            procs = {n: subprocess.Popen([sys.executable, "-B", str(drv), str(REAL), str(source), str(root), n],
                                         stdout=outs[n], stderr=subprocess.STDOUT, env=env) for n in "AB"}
            try:
                self.assertTrue(until(lambda: len(list(root.glob("STARTED-*"))) == 2, 60), "waiters did not start")
                (root / "GO").write_text("")                                     # the one event
                self.assertTrue(until(lambda: len(list(root.glob("PASSED-*"))) == 2, 30), "waiters did not pass the check")
                self.assertTrue(until(lambda: L.find_locks(root), 15), "nobody took a lock")
                time.sleep(2.0)
                held = L.find_locks(root)
                self.assertEqual(len(held), 1, "%d heavy locks at once: %s" % (len(held), held))
                first = held[0].name[-1]
                second = "B" if first == "A" else "A"
                self.assertIsNone(procs[second].poll(), "the second waiter exited instead of waiting")
                slot = json.loads(L.slot_path(root).read_text(encoding="utf-8"))
                self.assertEqual(slot["lock"], str(held[0]))
                (root / ("RELEASE-" + first)).write_text("")
                self.assertEqual(procs[first].wait(60), 0)
                self.assertTrue(until(lambda: L.find_locks(root), 60), "the second waiter never took the machine")
                self.assertEqual([p.name for p in L.find_locks(root)], ["HEAVY-LOCK-" + second])
                (root / ("RELEASE-" + second)).write_text("")
                self.assertEqual(procs[second].wait(60), 0)
                self.assertFalse(L.slot_path(root).exists())
                outs[second].seek(0)
                self.assertIn("waiting for the machine slot", outs[second].read())
            finally:
                for n in "AB":
                    (root / ("RELEASE-" + n)).write_text("")
                for p in procs.values():
                    try:
                        p.wait(60)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(10)
                self.last_outputs = {}
                for n, fh in outs.items():
                    fh.seek(0)
                    self.last_outputs[n] = fh.read()
                    fh.close()

    def test_two_waiters_released_by_one_event_one_holds(self):
        self.race(SOURCE)

    def test_sabotage_non_exclusive_create_turns_the_race_red(self):
        src = SOURCE.read_text(encoding="utf-8")
        self.assertEqual(src.count(SLOT_LINE), 1)
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "idle_lock_sabotaged.py"
            bad.write_text(src.replace(SLOT_LINE, SABOTAGED), encoding="utf-8")
            with self.assertRaises(AssertionError) as cm:
                self.race(bad)
        self.assertIn("2 heavy locks at once", str(cm.exception))          # red on its own assertion, not a crash
        for n, t in self.last_outputs.items():
            self.assertNotIn("Traceback", t, n)


class SlotUnits(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.lock = self.root / "lane" / "HEAVY-LOCK-x"
        self.lock.parent.mkdir()
        self.slot = L.slot_path(self.root)
        self.saved = os.environ.pop(L.SLOT_ENV, None)

    def tearDown(self):
        if self.saved is not None:
            os.environ[L.SLOT_ENV] = self.saved
        self.d.cleanup()

    def log(self):
        return [json.loads(x) for x in (self.lock.parent / L.LOG_NAME).read_text(encoding="utf-8").splitlines()]

    def test_stale_slot_with_a_dead_pid_is_reclaimed_and_logged(self):
        self.slot.write_text(json.dumps({"pid": DEAD_PID, "token": "dead", "lock": "old/HEAVY-LOCK-y", "purpose": "gone"}))
        mode, token = L.take_slot(self.root, self.lock, "new")
        self.assertEqual(mode, "taken")
        steps = self.log()
        self.assertEqual(steps[0]["step"], "slot_reclaimed")
        self.assertEqual(steps[0]["deadPid"], DEAD_PID)
        self.assertEqual(steps[1]["step"], "slot_taken")
        c = json.loads(self.slot.read_text())
        self.assertEqual((c["pid"], c["token"], c["lock"]), (os.getpid(), token, str(self.lock)))
        L.release_slot(self.root, token, self.lock, "test")
        self.assertFalse(self.slot.exists())

    def test_an_unwritten_slot_waits_until_it_is_a_minute_old(self):
        self.slot.write_text("")
        self.assertEqual(L.take_slot(self.root, self.lock, "new")[0], "busy")
        old = time.time() - L.SLOT_UNWRITTEN_S - 5
        os.utime(self.slot, (old, old))
        self.assertEqual(L.take_slot(self.root, self.lock, "new")[0], "taken")

    def test_release_never_removes_another_holders_slot(self):
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            theirs = json.dumps({"pid": other.pid, "token": "theirs", "lock": "x/HEAVY-LOCK-o", "purpose": "other"})
            self.slot.write_text(theirs)
            L.release_slot(self.root, "mine", self.lock, "test")                   # a stray release
            self.assertEqual(self.slot.read_text(), theirs)
            self.assertEqual(self.log()[-1]["step"], "slot_release_skipped_not_ours")
            self.assertEqual(L.take_slot(self.root, self.lock, "new")[0], "busy")   # a live holder is not reclaimed
            o = opts(self.root, lock=str(self.lock), purpose="t", max_min=1.0, wait_timeout_min=0.01, take_first=False,
                     no_wait=True, ready_file=None, release_file=None, slot_wait_min=2.0)
            clk = FakeClock()
            self.assertEqual(L.hold(o, [sys.executable, "-c", "pass"], sleep=clk.sleep, clock=clk), 3)
            self.assertGreater(clk.t, 110)                                          # the slot limit, not the idle one
            self.assertEqual(self.log()[-1]["reason"], "slot-wait-timeout")
            self.assertEqual(self.slot.read_text(), theirs)
            self.assertFalse(self.lock.exists())
        finally:
            other.kill()
            other.wait(10)

    def queue_behind_other(self, release_at_s, **kw):
        """A --no-wait --wait-timeout-min 1 loser behind a live holder; the fake clock's sleep removes the holder's slot
        (the winner releasing) at `release_at_s`. Returns (exit code, fake seconds waited, log steps)."""
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            self.slot.write_text(json.dumps({"pid": other.pid, "token": "w", "lock": "x/HEAVY-LOCK-w", "purpose": "winner"}))
            clk = FakeClock()

            def sleep(s):
                clk.sleep(s)
                if clk.t >= release_at_s and self.slot.exists() and "winner" in self.slot.read_text():
                    self.slot.unlink()
            os.environ["DBH_RUNLOG_DIR"] = str(self.root / "runlog")
            o = opts(self.root, lock=str(self.lock), purpose="loser", max_min=1.0, wait_timeout_min=1.0, take_first=False,
                     no_wait=True, ready_file=None, release_file=None)
            for k, v in kw.items():
                setattr(o, k, v)
            code = L.hold(o, [sys.executable, "-c", "pass"], sleep=sleep, clock=clk)
            return code, clk.t, [r["step"] for r in self.log()]
        finally:
            other.kill()
            other.wait(10)

    def test_no_wait_loser_queues_past_its_one_minute_idle_timeout(self):
        a = L.parser().parse_args(["hold", "--lock", "x", "--purpose", "p", "--max-min", "1", "--wait-timeout-min", "1",
                                   "--no-wait"])
        self.assertEqual(a.slot_wait_min, 240.0)                                # callers get it without edits
        code, waited, steps = self.queue_behind_other(release_at_s=150, slot_wait_min=a.slot_wait_min)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(waited, 150)
        self.assertEqual(steps[0], "slot_wait")
        self.assertGreaterEqual(steps.index("slot_taken"), 1)
        self.assertEqual(steps[-1], "slot_released")
        self.assertFalse(self.slot.exists())
        self.assertFalse(self.lock.exists())

    def test_release_file_ends_the_slot_queue(self):
        rel = self.root / "RELEASE"
        code, waited, steps = self.queue_behind_other(release_at_s=10 ** 9, release_file=str(rel))
        self.assertEqual(code, 3)                      # never released: the slot limit (default 240 min) ends it
        self.assertGreater(waited, 239 * 60)
        os.environ.pop(L.SLOT_ENV, None)
        (self.lock.parent / L.LOG_NAME).unlink()
        clk = FakeClock()
        o = opts(self.root, lock=str(self.lock), purpose="loser", max_min=1.0, wait_timeout_min=1.0, take_first=False,
                 no_wait=True, ready_file=None, release_file=str(rel))
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            self.slot.write_text(json.dumps({"pid": other.pid, "token": "w", "lock": "x/HEAVY-LOCK-w", "purpose": "winner"}))
            self.assertEqual(L.hold(o, [], sleep=lambda s: (clk.sleep(s), rel.write_text("")), clock=clk), 0)
            self.assertEqual(self.log()[-1]["reason"], "release-file")
            self.assertFalse(self.lock.exists())
        finally:
            other.kill()
            other.wait(10)

    def test_lock_refusal_gives_the_slot_back(self):
        self.lock.write_text(json.dumps({"pid": os.getpid(), "purpose": "other"}), encoding="utf-8")
        o = opts(self.root, lock=str(self.lock), purpose="t", max_min=1.0, wait_timeout_min=0.1, take_first=False,
                 no_wait=True, ready_file=None, release_file=None)
        self.assertEqual(L.hold(o, [sys.executable, "-c", "pass"]), 3)
        self.assertFalse(self.slot.exists())
        self.assertNotIn(L.SLOT_ENV, os.environ)

    def test_a_hold_inside_a_holds_job_inherits_the_slot(self):
        os.environ["DBH_RUNLOG_DIR"] = str(self.root / "runlog")
        inner = self.root / "lane" / "HEAVY-LOCK-inner"
        job = cli(SOURCE, "hold", "--lock", str(inner), "--purpose", "inner", "--max-min", "1", "--wait-timeout-min",
                  "0.05", "--no-wait", "--runs-root", str(self.root), "--", sys.executable, "-c", "pass")
        o = opts(self.root, lock=str(self.lock), purpose="outer", max_min=2.0, wait_timeout_min=0.1, take_first=False,
                 no_wait=True, ready_file=None, release_file=None)
        self.assertEqual(L.hold(o, job), 0)
        steps = [r["step"] for r in self.log()]
        self.assertIn("slot_inherited", steps)
        self.assertEqual(steps.count("slot_released"), 1)                         # only the outer hold releases it
        self.assertFalse(self.slot.exists())


# ---------------------------------------------------------------------------------------------------------------------
# Queue order, take-first, dead waiters, PAUSE-MACHINE, old and new code together, lane_wait.
# Each waiter runs in its own process under its own small parent (whose command line carries its name), so each has its
# own anchor by the real rule. Scratch roots are <tmp>/_claude/runs; the pause file is <tmp>/_claude/PAUSE-MACHINE.

#: A new-code waiter: hold() with an injected idle wait (`idle_s` of idle by the real check() on an idle snapshot, so
#: PAUSE-MACHINE is honoured) and an injected job that appends "<name> <locks held> <time>" to ORDER and runs until
#: RELEASE-<name>.
QW = r'''
import argparse, os, sys, time, types
from pathlib import Path
real, src, root, name, mode, idle_s, poll = sys.argv[1:8]
idle_s, poll = float(idle_s), float(poll)
m = types.ModuleType("idle_lock"); m.__file__ = real; sys.modules["idle_lock"] = m
exec(compile(Path(src).read_text(encoding="utf-8"), real, "exec"), m.__dict__)
L = m
for k in ("QUEUE_GRACE_S", "LEGACY_YIELD_S", "LEGACY_SCAN_S"):
    if os.environ.get("T_" + k):
        setattr(L, k, float(os.environ["T_" + k]))
root = Path(root)
lock = root / ("lane-" + name) / ((os.environ.get("T_LOCK_PREFIX") or "HEAVY-LOCK-") + name)
lock.parent.mkdir(exist_ok=True)
o = argparse.Namespace(min_free_gb=16.0, max_cpu=None, exempt=[], runs_root=str(root), own_lock=None, checks=1,
                       klass=os.environ.get("T_CLASS") or None,
                       ok_interval_s=0.0, busy_interval_s=0.2, lock=str(lock), purpose="ka " + name, max_min=3.0,
                       wait_timeout_min=2.0, take_first=mode == "take-first", no_wait=mode == "no-wait", ready_file=None,
                       release_file=str(root / ("RELEASE-" + name)), slot_wait_min=4.0, turn_poll_s=poll,
                       pause_file=None)
IDLE = {"freeMB": 40000, "processes": [{"name": "explorer.exe", "pid": 10, "ppid": 1, "cmd": "explorer.exe"}], "self": 5}

def waiter(own):
    o2 = L._with_own(o, own)
    t0, end = None, time.time() + 120
    while time.time() < end and not Path(o.release_file).exists():
        if L.check(o2, snap=IDLE)["idle"]:
            t0 = t0 or time.time()
            if time.time() - t0 >= idle_s:
                return True
        else:
            t0 = None
        time.sleep(0.1)
    return False

def runner(cmd, left):
    with open(root / "ORDER", "a", encoding="utf-8") as fh:
        fh.write("%s %d %.3f\n" % (name, len(L.find_locks(root)), time.time()))
    rel, end = root / ("RELEASE-" + name), time.time() + 120
    while not rel.exists() and time.time() < end:
        time.sleep(0.05)
    return 0, None
sys.exit(L.hold(o, ["job"], waiter=waiter, runner=runner))
'''

#: The parent each waiter runs under: its command line names the waiter, so it is that waiter's anchor. With
#: T_PARENT_LINGER_S it stays running that long after its child ends (a wrapper between steps).
PARENT = ("import os, subprocess, sys, time\n"
          "rc = subprocess.call(sys.argv[sys.argv.index('--') + 1:])\n"
          "time.sleep(float(os.environ.get('T_PARENT_LINGER_S') or 0))\n"
          "sys.exit(rc)\n")

#: Launches an OLD idle_lock (the source in LEGACY_SOURCE) as `python <dir>/idle_lock.py hold ...`, the command line the
#: real old waiters have, with __file__ at the real path so its imports resolve.
LEGACY_STUB = '''import os, sys, types
from pathlib import Path
real = %r
m = types.ModuleType("idle_lock"); m.__file__ = real; sys.modules["idle_lock"] = m
exec(compile(Path(os.environ["LEGACY_SOURCE"]).read_text(encoding="utf-8"), real, "exec"), m.__dict__)
sys.exit(m.main(sys.argv[1:]))
'''

LEGACY_DIR = HERE.parent / "legacy" if (HERE.parent / "legacy").is_dir() else None
DEPLOYED_OLD = Path(os.environ.get("LEGACY_DEPLOYED") or (LEGACY_DIR / "idle_lock_deployed_ff1d7c4e.py" if LEGACY_DIR else "-"))
PRESLOT_OLD = Path(os.environ.get("LEGACY_PRESLOT") or (LEGACY_DIR / "idle_lock_preslot_6ae6258.py" if LEGACY_DIR else "-"))
DEPLOYED_SHA = "ff1d7c4eef6d67b2f813eace80e1115bc94cae10104161fcbb2f7231a01ef5e6"
IDLE_SNAP = {"freeMB": 40000, "processes": [{"name": "explorer.exe", "pid": 10, "ppid": 1, "cmd": "explorer.exe"}], "self": 5}


def sabotaged(source, old, new, tmp):
    """A copy of `source` with the one line `old` (asserted to occur exactly once) replaced by `new`."""
    src = Path(source).read_text(encoding="utf-8")
    assert src.count(old) == 1, "sabotage target occurs %d times: %r" % (src.count(old), old)
    bad = Path(tmp) / "idle_lock_sabotaged.py"
    bad.write_text(src.replace(old, new), encoding="utf-8")
    return bad


class Lab:
    """One scratch root, its waiter processes and their outputs; everything it started is stopped at the end."""

    def __init__(self, source=SOURCE, env=None):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.base = Path(self.d.name)
        self.root = self.base / "_claude" / "runs"
        self.root.mkdir(parents=True)
        self.pause = self.base / "_claude" / "PAUSE-MACHINE"
        self.source, self.env = source, dict(env or {})
        (self.base / "qw.py").write_text(QW, encoding="utf-8")
        (self.base / "parent.py").write_text(PARENT, encoding="utf-8")
        (self.base / "legacy").mkdir()
        (self.base / "legacy" / "idle_lock.py").write_text(LEGACY_STUB % str(REAL), encoding="utf-8")
        self.procs, self.outs, self.texts = {}, {}, {}

    def _env(self, extra):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(self.base / "runlog"))
        env.pop(L.SLOT_ENV, None)
        env.update(self.env)
        env.update(extra or {})
        return env

    def _start(self, name, argv, env):
        out = open(self.base / ("out-" + name), "w+", encoding="utf-8")
        self.outs[name] = out
        self.procs[name] = subprocess.Popen([sys.executable, "-B", str(self.base / "parent.py"), "waiter-" + name, "--"]
                                            + argv, stdout=out, stderr=subprocess.STDOUT, env=env)

    def new(self, name, mode="no-wait", idle_s=0.0, poll=0.3, source=None, wait_ticket=True, **env):
        self._start(name, [sys.executable, "-B", str(self.base / "qw.py"), str(REAL), str(source or self.source),
                           str(self.root), name, mode, str(idle_s), str(poll)], self._env(env))
        if wait_ticket:
            assert until(lambda: self.ticket(name) is not None, 60), "waiter %s never registered" % name

    def old(self, name, source, *flags, **env):
        lock = self.root / ("lane-" + name) / ("HEAVY-LOCK-" + name)
        lock.parent.mkdir(exist_ok=True)
        self._start(name, [sys.executable, "-B", str(self.base / "legacy" / "idle_lock.py"), "hold", "--lock", str(lock),
                           "--purpose", "ka " + name, "--max-min", "3", "--wait-timeout-min", "2",
                           "--runs-root", str(self.root), "--release-file", str(self.root / ("RELEASE-" + name))]
                    + list(flags), self._env(dict(env, LEGACY_SOURCE=str(source))))
        return lock

    def ticket(self, name):
        for p in self.root.glob(L.QUEUE_PREFIX + "*.json"):
            try:
                t = json.loads(L.read_shared(p))
            except (OSError, ValueError):
                continue
            if t.get("purpose") == "ka " + name:
                return t
        return None

    def order(self):
        f = self.root / "ORDER"
        rows = [x.split() for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
        return [(r[0], int(r[1]), float(r[2])) for r in rows if len(r) == 3]

    def release(self, name):
        (self.root / ("RELEASE-" + name)).write_text("")

    def log(self):
        f = self.root / L.QUEUE_LOG
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def output(self, name):
        self.outs[name].seek(0)
        return self.outs[name].read()

    def run_in_order(self, n, timeout=60):
        """Release each job as it starts until `n` have run; returns the names in admission order."""
        done = []
        end = time.time() + timeout
        while len(done) < n and time.time() < end:
            rows = self.order()
            if len(rows) > len(done):
                name, held, _ = rows[len(done)]
                assert held == 1, "%d heavy locks while %s ran" % (held, name)
                done.append(name)
                self.release(name)
            time.sleep(0.05)
        return done

    def close(self):
        for n in list(self.procs):
            self.release(n)
        for n, p in self.procs.items():
            try:
                p.wait(40)
            except subprocess.TimeoutExpired:                 # its whole tree: the parent and the waiter under it
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
                p.wait(10)
        self.texts = {n: self.output(n) for n in self.outs}
        for fh in self.outs.values():
            fh.close()
        self.d.cleanup()


def kill_pid(pid):
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


def no_traceback(case, lab):
    for n, t in lab.texts.items():
        case.assertNotIn("Traceback", t, "%s: %s" % (n, t[-2000:]))


S1_LINE = ('        ahead = [e for e in entries if e["key"] != self.key and ((e.get("queuedEpoch") or 0), e["key"]) < '
           '(self.queued, self.key)]')
S1_BAD = "        ahead = []"
S2_LINE = '        waiter_alive = alive_as(t.get("waiterPid"), t.get("waiterStart"))'
S2_BAD = "        waiter_alive = True"
S3_LINE = "        pause = pause_reason(opts)"
S3_BAD = "        pause = None"


class QueueOrder(unittest.TestCase):
    """T1: admitted in the order queued, though a later waiter would see the machine free sooner."""

    def fifo(self, source):
        lab = self.lab = Lab(source)
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60), "holder H never ran")
            lab.new("A", mode="default", idle_s=4.0, poll=2.0)     # queued first, slow: polls every 2 s, 4 s idle wait
            time.sleep(0.3)
            lab.new("B", poll=0.2)                                  # later and fast
            time.sleep(0.3)
            lab.new("C", poll=0.2)
            got = lab.run_in_order(4, timeout=90)
            self.assertEqual(got, ["H", "A", "B", "C"], "admitted out of queue order: %s" % got)
            steps = [r["step"] for r in lab.log()]
            self.assertEqual(steps.count("admitted"), 4)
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_t1_fifo(self):
        self.fifo(SOURCE)

    def test_s1_sabotage_no_order_turns_t1_red(self):
        # Force two waiting tickets and a free slot. Scheduling the later job
        # first by chance does not reliably distinguish the sabotaged module.
        def turns(module, root):
            root.mkdir()
            first, later = [module.Waiter(root, "hold", tag, root / ("HEAVY-LOCK-" + tag))
                            .register(procs={}) for tag in ("a", "b")]
            first.queued = later.queued - 1
            first.write()
            later.q.scan_legacy = lambda: None
            return later.turn(opts(root))

        with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
            good, reasons = turns(L, Path(d) / "good")
            self.assertFalse(good)
            self.assertIn("1 ahead", str(reasons))
            bad = sabotaged(SOURCE, S1_LINE, S1_BAD, d)
            self.assertEqual(turns(load(bad), Path(d) / "bad"), (True, []))


class TakeFirst(unittest.TestCase):
    """T2: --take-first goes ahead of the queue, says so, and the queue keeps its order after it."""

    def test_t2_take_first_jumps_visibly(self):
        lab = Lab()
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.new("A", poll=10.0)                                 # the head polls slowly, so the jumper is first
            time.sleep(0.3)
            lab.new("B", poll=0.3)
            time.sleep(0.3)
            lab.new("C", poll=0.3)
            time.sleep(0.3)
            lab.new("D", mode="take-first", poll=0.1)
            st = L.queue_status(argparse.Namespace(runs_root=str(lab.root), pause_file=None))
            self.assertEqual([e["purpose"] for e in st["queue"]], ["ka A", "ka B", "ka C", "ka D"])
            self.assertEqual(st["queue"][3]["state"], "JUMPING", st["queue"])
            got = lab.run_in_order(5, timeout=90)
            self.assertEqual(got, ["H", "D", "A", "B", "C"])
            adm = [r for r in lab.log() if r["step"] == "admitted" and r.get("takeFirst")]
            self.assertEqual(len(adm), 1)
            self.assertEqual(len(adm[0]["jumped"]), 3, adm[0])
        finally:
            lab.close()
        no_traceback(self, lab)


class DeadWaiter(unittest.TestCase):
    """T3: a waiter that has gone is dropped and logged; one whose anchor still runs keeps its place for the grace."""

    def dead(self, source):
        lab = self.lab = Lab(source)
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.new("A", poll=0.3)
            time.sleep(0.3)
            lab.new("B", poll=0.3)
            ta = lab.ticket("A")
            kill_pid(ta["waiterPid"])                               # the waiter and its anchor both gone
            kill_pid(ta["anchorPid"])
            lab.release("H")
            self.assertTrue(until(lambda: len(lab.order()) >= 2, 30), "dead waiter blocked the queue")
            self.assertEqual([r[0] for r in lab.order()], ["H", "B"])
            drops = [r for r in lab.log() if r["step"] == "dropped"]
            self.assertEqual([r["waiterPid"] for r in drops], [ta["waiterPid"]])
            self.assertEqual(drops[0]["queued"], ta["queued"])
            self.assertIsNone(lab.ticket("A"))
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_t3_dead_waiter_dropped(self):
        self.dead(SOURCE)

    def test_t3_grace_while_the_anchor_runs(self):
        lab = Lab(env={"T_QUEUE_GRACE_S": "4", "T_PARENT_LINGER_S": "15"})
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.new("A", poll=0.3)
            time.sleep(0.3)
            lab.new("B", poll=0.3)
            ta = lab.ticket("A")
            kill_pid(ta["waiterPid"])                               # waiter gone; its parent (the anchor) lingers

            time.sleep(0.5)
            self.assertIsNone(lab.procs["A"].poll(), "the anchor should still be running")
            lab.release("H")
            self.assertTrue(until(lambda: len(lab.order()) >= 2, 30), "B never admitted")
            # The grace runs from the waiter's last heartbeat, which is already 1.4 to 1.9 s old at the kill on a busy
            # machine (measured 2026-11-27), so the bound is taken from the heartbeat the ticket recorded, not from the
            # kill: a later heartbeat only moves the admission later.
            self.assertGreater(lab.order()[1][2] - ta["heartbeatEpoch"], 3.5, "admitted before the grace ended")
            drops = [r for r in lab.log() if r["step"] == "dropped"]
            self.assertEqual([r["waiterPid"] for r in drops], [ta["waiterPid"]])
        finally:
            lab.close()

    def test_s2_sabotage_always_live_turns_t3_red(self):
        with tempfile.TemporaryDirectory() as d:
            bad = sabotaged(SOURCE, S2_LINE, S2_BAD, d)
            with self.assertRaises(AssertionError) as cm:
                self.dead(bad)
        self.assertIn("dead waiter blocked the queue", str(cm.exception))
        no_traceback(self, self.lab)


class Pause(unittest.TestCase):
    """T4: PAUSE-MACHINE admits nobody, take-first included; removing it admits the queue."""

    def paused(self, source):
        lab = self.lab = Lab(source)
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.pause.write_text("")
            lab.new("A", poll=0.2)
            time.sleep(0.3)
            lab.new("D", mode="take-first", poll=0.2)
            lab.release("H")
            time.sleep(5.0)
            self.assertEqual([r[0] for r in lab.order()], ["H"], "admitted while paused")
            self.assertFalse(L.slot_path(lab.root).exists(), "slot taken while paused")
            st = L.queue_status(argparse.Namespace(runs_root=str(lab.root), pause_file=None))
            self.assertTrue(st["paused"])
            self.assertTrue(any("PAUSE-MACHINE" in w for w in (lab.ticket("A").get("reasons") or [])))
            lab.pause.unlink()
            got = lab.run_in_order(3, timeout=60)
            self.assertEqual(sorted(got[1:]), ["A", "D"])
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_t4_pause_blocks_admission(self):
        self.paused(SOURCE)

    def test_t4_pause_is_a_wait_reason_in_every_idle_check(self):
        with tempfile.TemporaryDirectory() as d:
            o = opts(d, pause_file=str(Path(d) / "PAUSE-MACHINE"))
            self.assertTrue(L.check(o, snap=IDLE_SNAP)["idle"])
            Path(o.pause_file).write_text("")
            r = L.check(o, snap=IDLE_SNAP)
            self.assertFalse(r["idle"])
            self.assertIn("PAUSE-MACHINE", r["reasons"][0])
            o2 = argparse.Namespace(runs_root=str(Path(d) / "runs"))   # default: beside the runs root
            self.assertEqual(L.pause_file(o2), Path(d) / "PAUSE-MACHINE")

    def test_s3_sabotage_pause_ignored_turns_t4_red(self):
        with tempfile.TemporaryDirectory() as d:
            bad = sabotaged(SOURCE, S3_LINE, S3_BAD, d)
            with self.assertRaises(AssertionError) as cm:
                self.paused(bad)
        self.assertIn("admitted while paused", str(cm.exception))
        no_traceback(self, self.lab)


@unittest.skipUnless(DEPLOYED_OLD.is_file() and PRESLOT_OLD.is_file(), "old idle_lock copies not found")
class OldAndNew(unittest.TestCase):
    """T5: old-code waiters (the deployed slot code and the pre-slot code) beside new-code ones."""

    def test_t5_old_copy_is_the_deployed_bytes(self):
        import hashlib
        self.assertEqual(hashlib.sha256(DEPLOYED_OLD.read_bytes()).hexdigest(), DEPLOYED_SHA)

    def test_t5a_old_holder_is_untouched_then_new_waiter_admitted(self):
        lab = Lab()
        try:
            lk = lab.old("OH", DEPLOYED_OLD, "--no-wait")
            self.assertTrue(until(lambda: lk.exists() and L.slot_path(lab.root).exists(), 60), "old holder never held")
            time.sleep(0.5)
            slot0, lock0 = L.slot_path(lab.root).read_bytes(), lk.read_bytes()
            lab.new("N", poll=0.2)
            time.sleep(6.0)                                         # about 30 new-code turn checks
            self.assertEqual(L.slot_path(lab.root).read_bytes(), slot0)
            self.assertEqual(lk.read_bytes(), lock0)
            self.assertEqual(lab.order(), [])
            st = L.queue_status(argparse.Namespace(runs_root=str(lab.root), pause_file=None))
            self.assertEqual(st["holder"]["pid"], json.loads(slot0)["pid"])
            lab.release("OH")
            self.assertEqual(lab.run_in_order(1, timeout=60), ["N"])
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_t5b_earlier_old_waiter_goes_first(self):
        lab = Lab()
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60))
            lk = lab.old("OL", DEPLOYED_OLD, "--no-wait")
            self.assertTrue(until(lambda: "waiting for the machine slot" in lab.output("OL"), 60))
            lab.new("N", poll=0.2)
            self.assertTrue(until(lambda: any(r["step"] == "legacy_registered" for r in lab.log()), 30))
            lab.release("H")
            self.assertTrue(until(lambda: lk.exists(), 30), "the earlier old waiter did not get the machine")
            time.sleep(1.0)
            self.assertEqual([r[0] for r in lab.order()], ["H"])   # N deferred to it
            lab.release("OL")
            self.assertEqual(lab.run_in_order(2, timeout=60), ["H", "N"])
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_t5c_later_old_waiter_safety_only(self):
        lab = Lab()
        top = 0
        try:
            lab.new("H")
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.new("N", mode="default", idle_s=0.5, poll=0.3)
            lk = lab.old("OL", DEPLOYED_OLD, "--no-wait")
            time.sleep(1.0)
            lab.release("H")
            time.sleep(0.3)
            end, ran = time.time() + 90, set()
            while time.time() < end and len(ran) < 2:
                top = max(top, len(L.find_locks(lab.root)))
                if lk.exists() and "OL" not in ran:
                    ran.add("OL")
                    time.sleep(0.5)
                    top = max(top, len(L.find_locks(lab.root)))
                    lab.release("OL")
                if any(r[0] == "N" for r in lab.order()) and "N" not in ran:
                    ran.add("N")
                    time.sleep(0.5)
                    top = max(top, len(L.find_locks(lab.root)))
                    lab.release("N")
                time.sleep(0.05)
            self.assertEqual(ran, {"OL", "N"}, "one of them never ran")
            self.assertLessEqual(top, 1, "two heavy locks at once")
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_t5d_old_waiter_that_never_takes_is_skipped_after_the_yield(self):
        lab = Lab(env={"T_LEGACY_YIELD_S": "3"})
        try:
            lab.old("OW", DEPLOYED_OLD, "--min-free-gb", "999999")  # default mode: never idle, never takes
            time.sleep(2.0)
            lab.new("N", poll=0.3)
            self.assertTrue(until(lambda: lab.order(), 60), "the new head never went ahead")
            skipped = [r for r in lab.log() if r["step"] == "skipped_legacy"]
            self.assertEqual(len(skipped), 1)
            self.assertGreaterEqual(skipped[0]["freeSlotS"], 3)
            self.assertIsNone(lab.procs["OW"].poll(), "the old waiter was disturbed")
            lab.release("N")
        finally:
            kill_pid(lab.procs["OW"].pid)                           # started by this test; it never takes on its own
            for t in L.Queue(lab.root).read_all():
                if t[2].get("purpose") == "ka OW":
                    kill_pid(t[2]["waiterPid"])
            lab.close()

    def test_t5e_preslot_holder_blocks_a_no_wait_head(self):
        lab = Lab()
        try:
            lk = lab.old("PS", PRESLOT_OLD, "--no-wait")
            self.assertTrue(until(lambda: lk.exists(), 60), "pre-slot holder never held")
            self.assertFalse(L.slot_path(lab.root).exists())        # it holds no slot
            lab.new("N", poll=0.2)
            time.sleep(4.0)
            self.assertEqual(lab.order(), [], "admitted beside a running pre-slot holder")
            self.assertFalse(L.slot_path(lab.root).exists())
            lab.release("PS")
            self.assertEqual(lab.run_in_order(1, timeout=60), ["N"])
        finally:
            lab.close()
        no_traceback(self, lab)


def load_lane_wait():
    os.environ["IDLE_LOCK_SOURCE"] = str(SOURCE)
    ns = types.ModuleType("lane_wait_candidate")
    ns.__file__ = str(LANE_WAIT)
    exec(compile(LANE_WAIT.read_text(encoding="utf-8"), str(LANE_WAIT), "exec"), ns.__dict__)
    return ns


@unittest.skipUnless(LANE_WAIT.is_file(), "no lane_wait.py named by LANE_WAIT_SOURCE")
class LaneWait(unittest.TestCase):
    """T6: lane_wait returns only on its turn; the hold after it adopts its ticket and queued time; a pause waits."""

    def setUp(self):
        self.lab = Lab()
        self.LW = load_lane_wait()
        self.IL = self.LW.IL
        self.other = None

    def tearDown(self):
        if self.other:
            self.other.kill()
            self.other.wait(10)
        self.lab.close()

    def lw(self):
        a = self.LW.parser().parse_args(["--timeout-min", "0.05", "--runs-root", str(self.lab.root)])
        return self.LW.run(a, check=lambda o: self.IL.check(o, snap=IDLE_SNAP), intervals=(0.0, 0.2))

    def mine(self):
        return [t for _, _, t in self.IL.Queue(self.lab.root).read_all() if t.get("kind") in ("lane_wait", "hold")
                and t.get("waiterPid") == os.getpid()]

    def test_t6_turn_then_adoption_then_pause(self):
        self.other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        until(lambda: self.IL.start_time(self.other.pid) is not None, 10)
        st = self.IL.start_time(self.other.pid)
        ahead = {"key": "a%d-1" % self.other.pid, "kind": "hold", "purpose": "earlier", "waiterPid": self.other.pid,
                 "waiterStart": st, "anchorPid": self.other.pid, "anchorStart": st, "queuedEpoch": time.time() - 60,
                 "queued": "earlier", "state": "waiting", "heartbeatEpoch": time.time()}
        self.IL.Queue(self.lab.root).write(ahead)
        self.assertEqual(self.lw(), 2)                              # not its turn: someone queued earlier
        t1 = self.mine()
        self.assertEqual(len(t1), 1)
        self.assertTrue(any("queue: 1 ahead" in w for w in t1[0]["reasons"]), t1)
        self.IL.Queue(self.lab.root).path(ahead["key"]).unlink()
        self.assertEqual(self.lw(), 0)
        t2 = self.mine()
        self.assertEqual((len(t2), t2[0]["queuedEpoch"]), (1, t1[0]["queuedEpoch"]))   # the same ticket, kept
        lock = self.lab.root / "lane" / "HEAVY-LOCK-lw"
        lock.parent.mkdir()
        os.environ["DBH_RUNLOG_DIR"] = str(self.lab.base / "runlog")
        os.environ.pop(L.SLOT_ENV, None)
        o = opts(self.lab.root, lock=str(lock), purpose="after lane_wait", max_min=1.0, wait_timeout_min=1.0,
                 take_first=False, no_wait=True, ready_file=None, release_file=None, pause_file=None)
        self.assertEqual(L.hold(o, [sys.executable, "-c", "pass"]), 0)
        adopted = [r for r in self.lab.log() if r["step"] == "adopted" and r.get("from") == t1[0]["key"]]
        self.assertEqual(len(adopted), 1, self.lab.log())
        self.assertEqual(adopted[0]["queued"], t1[0]["queued"])
        self.assertEqual([t["state"] for t in self.mine()], ["done"])
        self.lab.pause.write_text("")
        self.assertEqual(self.lw(), 2)
        self.assertTrue(any("PAUSE-MACHINE" in w for t in self.mine() if t["kind"] == "lane_wait"
                            for w in (t.get("reasons") or [])))


class QueueUnits(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.d.name) / "_claude" / "runs"
        self.root.mkdir(parents=True)

    def tearDown(self):
        self.d.cleanup()

    def qlog(self):
        return [json.loads(x) for x in (self.root / L.QUEUE_LOG).read_text(encoding="utf-8").splitlines()]

    def test_anchor_rule(self):
        P = lambda pid, ppid, cmd, st: {"pid": pid, "ppid": ppid, "cmd": cmd, "start": st, "name": "x"}
        procs = {1: P(1, 0, "bash heavy.sh A", 100), 2: P(2, 1, "bash heavy.sh A", 200), 3: P(3, 2, "python lw", 201),
                 4: P(4, 9, "bash -c x", 50), 5: P(5, 4, "python hold", 60),
                 6: P(6, 7, "python hold", 300), 7: P(7, 0, "reused pid", 400),
                 8: P(8, 1, "bash heavy.sh B", 210), 10: P(10, 8, "python lw", 211)}
        self.assertEqual(L.anchor_of(procs, 3), (1, 100))          # climbs the identical forks
        self.assertEqual(L.anchor_of(procs, 5), (4, 50))           # stops at a different command line
        self.assertEqual(L.anchor_of(procs, 6), (6, 300))          # parent started after it: pid reused
        self.assertEqual(L.anchor_of(procs, 10), (8, 210))         # a different command: its own anchor

    def test_legacy_kind_parsing(self):
        p = lambda cmd, name="python.exe": {"name": name, "cmd": cmd}
        k = L.legacy_kind(p('python -B S:/x/tools/idle_lock.py hold --lock "S:/r/a b/HEAVY-LOCK-x" '
                            '--purpose "p q" --runs-root S:/r -- python idle_lock.py hold --lock other'))
        self.assertEqual(k, ("hold", "S:/r", "S:/r/a b/HEAVY-LOCK-x", "p q"))
        self.assertEqual(L.legacy_kind(p("python -B S:/t/lane_wait.py --timeout-min 60"))[:2],
                         ("lane_wait", str(L.RUNS_ROOT)))
        self.assertIsNone(L.legacy_kind(p("python idle_lock.py status")))
        self.assertIsNone(L.legacy_kind(p("python -B S:/t/lane_wait.py", name="bash.exe")))

    def test_scan_writes_old_waiters_of_this_root_only(self):
        me = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            until(lambda: L.start_time(me.pid) is not None, 10)
            st = L.start_time(me.pid)
            procs = {me.pid: {"pid": me.pid, "ppid": None, "name": "python.exe", "start": st,
                              "cmd": "python idle_lock.py hold --lock L1 --purpose old --runs-root %s" % self.root},
                     99991: {"pid": 99991, "ppid": None, "name": "python.exe", "start": st,
                             "cmd": "python idle_lock.py hold --lock L2 --purpose real-root"}}
            q = L.Queue(self.root)
            q.scan_legacy(force=True, procs=procs)
            ts = [t for _, _, t in q.read_all()]
            self.assertEqual([(t["kind"], t["purpose"], t["waiterPid"]) for t in ts], [("legacy-hold", "old", me.pid)])
            self.assertAlmostEqual(ts[0]["queuedEpoch"], st, delta=1)
            self.assertEqual([t["purpose"] for t in q.entries()], ["old"])
            L.slot_path(self.root).write_text(json.dumps({"pid": me.pid, "token": "t"}))
            self.assertEqual([s for _, s in q.survey()], ["holder"])    # an old waiter holding the slot is a holder
        finally:
            me.kill()
            me.wait(10)
        L.slot_path(self.root).unlink()
        self.assertEqual(L.Queue(self.root).entries(), [])               # its process gone: dropped
        self.assertEqual(self.qlog()[-1]["step"], "dropped")

    def test_deleted_ticket_is_recreated_with_its_queued_time(self):
        w = L.Waiter(self.root, "hold", "u", self.root / "x" / "HEAVY-LOCK-u").register()
        q0 = w.queued
        L.Queue(self.root).path(w.key).unlink()
        w.heartbeat(["x"])
        t = json.loads(L.Queue(self.root).path(w.key).read_text(encoding="utf-8"))
        self.assertEqual(t["queuedEpoch"], q0)
        self.assertIn("recreated", [r["step"] for r in self.qlog()])

    def test_done_then_register_queues_at_now(self):
        lock = self.root / "x" / "HEAVY-LOCK-u"
        w = L.Waiter(self.root, "hold", "u", lock).register()
        w.done("job-ended")
        time.sleep(0.05)
        w2 = L.Waiter(self.root, "hold", "u", lock).register()
        self.assertEqual(w2.key, w.key)
        self.assertGreater(w2.queued, w.queued)
        w3 = L.Waiter(self.root, "hold", "u", lock).register()   # the same process re-registering a waiting ticket
        self.assertEqual(w3.queued, w2.queued)

    def test_release_waits_out_an_old_style_reader(self):
        """A reader that opened the lock with Python's open() (as old code does) made the delete fail and left the lock
        behind (seen in T1, 2026-10-16); release now retries, and new-code readers never block a delete."""
        import threading
        lock = self.root / "lane" / "HEAVY-LOCK-r"
        lock.parent.mkdir()
        self.assertIsNone(L.take(lock, "r", 1))
        fh = open(lock, encoding="utf-8")                   # an old-style reader holds it open
        with self.assertRaises(PermissionError):
            os.remove(lock)                                 # the hazard itself
        threading.Timer(0.5, fh.close).start()
        L.release(lock, "test")
        self.assertFalse(lock.exists())
        self.assertEqual(json.loads((lock.parent / L.LOG_NAME).read_text().splitlines()[-1])["step"], "released")
        self.assertIsNone(L.take(lock, "r", 1))
        self.assertIn('"pid"', L.read_shared(lock))
        os.remove(lock)                                     # nothing the new reader left open blocks a delete

    def test_status_keeps_its_keys_and_exit_code(self):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        out = subprocess.run(cli(SOURCE, "status", "--runs-root", str(self.root)), capture_output=True, text=True,
                             env=env, timeout=120)
        r = json.loads(out.stdout)
        for k in ("idle", "reasons", "noted", "freeMB", "paused", "holder", "queue", "otherTickets"):
            self.assertIn(k, r)
        self.assertEqual(out.returncode, 0 if r["idle"] else 1)
        txt = subprocess.run(cli(SOURCE, "status", "--text", "--runs-root", str(self.root)), capture_output=True,
                             text=True, env=env, timeout=120)
        self.assertIn("queue (0):", txt.stdout)


class HeldJob(unittest.TestCase):
    """C1820-C1825, C1829 (task 2026-11-08-idle-lock-keep-held-job-output): the held job's output is kept and shown, it
    runs without build servers, a bare `bash` is Git Bash or refused, and it can see the hold that admitted it."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.d.name)
        (self.root / "lane").mkdir()
        self.lock = self.root / "lane" / "HEAVY-LOCK-ka.json"
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(self.root / "runlog"))
        os.environ["DBH_RUNLOG_DIR"] = str(self.root / "runlog")

    def tearDown(self):
        self.d.cleanup()

    def hold_opts(self, **kw):
        o = opts(self.root, lock=str(self.lock), purpose="ka", max_min=2.0, wait_timeout_min=1.0, take_first=False,
                 no_wait=True, ready_file=None, release_file=None, slot_wait_min=1.0, turn_poll_s=0.2)
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def released(self):
        rows = [json.loads(x) for x in (self.lock.parent / L.LOG_NAME).read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if r.get("step") == "released"][-1]

    def hold_cli(self, *job, env=None):
        return subprocess.run(cli(SOURCE, "hold", "--lock", str(self.lock), "--purpose", "ka", "--max-min", "2",
                                  "--wait-timeout-min", "1", "--slot-wait-min", "1", "--no-wait",
                                  "--runs-root", str(self.root), "--", *job),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=env or self.env, timeout=180)

    def test_c1820_failed_job_output_kept_beside_lock_log(self):
        job = [sys.executable, "-c", "import sys; print('C1820-' + 'OUT' * 2); print('C1820-' + 'ERR' * 2, "
                                     "file=sys.stderr); sys.exit(7)"]
        self.assertEqual(L.hold(self.hold_opts(), job), 7)
        where = self.released().get("jobOutput")
        self.assertTrue(where, "the release line names no kept job output: %s" % self.released())
        p = Path(where)
        self.assertEqual(p.parent.resolve(), self.lock.parent.resolve())
        self.assertFalse(p.name.startswith(("HEAVY-LOCK", "GAME-LOCK")), "a lock glob would match the kept output")
        self.assertEqual(L.find_locks(self.root), [])
        text = p.read_text(encoding="utf-8")
        for s in ("C1820-OUTOUT", "C1820-ERRERR", "exit 7"):
            self.assertIn(s, text)

    def test_c1821_cli_hold_shows_the_job_output_live_and_survives_its_characters(self):
        env = {k: v for k, v in self.env.items() if k != "PYTHONIOENCODING"}      # the hold's stdout is cp1252
        r = self.hold_cli(sys.executable, "-c", "import sys; print('C1821-' + 'TOK' * 2, flush=True); "
                          "sys.stdout.buffer.write(chr(0x2192).encode('utf-8') + b'\\n')", env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        self.assertIn("C1821-TOKTOK", r.stdout, "the hold's own output never shows the job's output")

    def test_c1822_job_environment_disables_build_servers(self):
        out = self.root / "env.json"
        job = [sys.executable, "-c", "import json, os, sys; json.dump({k: os.environ.get(k) for k in "
               "('MSBUILDDISABLENODEREUSE', 'UseSharedCompilation', 'DOTNET_CLI_USE_MSBUILD_SERVER')}, "
               "open(sys.argv[1], 'w'))", str(out)]
        self.assertEqual(L.hold(self.hold_opts(), job), 0)
        self.assertEqual(json.loads(out.read_text()), {"MSBUILDDISABLENODEREUSE": "1", "UseSharedCompilation": "false",
                                                       "DOTNET_CLI_USE_MSBUILD_SERVER": "0"})
        os.environ["UseSharedCompilation"] = "true"                            # a caller's own setting is kept
        try:
            self.assertEqual(L.hold(self.hold_opts(), job), 0)
        finally:
            os.environ.pop("UseSharedCompilation", None)
        self.assertEqual(json.loads(out.read_text())["UseSharedCompilation"], "true")

    def test_c1823_cause_a_descendant_left_running_keeps_the_hold(self):
        """Cause evidence, green by design: the Runner waits for the whole job tree (runlog _ProcessTree)."""
        job = [sys.executable, "-c", "import subprocess, sys; subprocess.Popen([sys.executable, '-c', "
               "'import time; time.sleep(12)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"]
        t0 = time.monotonic()
        self.assertEqual(L.hold(self.hold_opts(), job), 0)
        self.assertGreater(time.monotonic() - t0, 10.0)

    #: exit 0 only under Git Bash (MSYS/MINGW); WSL's bash runs `exit 0` happily too, so the job must tell them apart.
    WHICH = 'case "$(uname -s)" in MINGW*|MSYS*) exit 0;; *) exit 9;; esac'

    @unittest.skipUnless(os.name == "nt", "Windows resolution")
    def test_c1824_bare_bash_runs_git_bash(self):
        env = dict(self.env, PATH=os.path.dirname(fixture_bash()) + os.pathsep + self.env["PATH"])
        r = self.hold_cli("bash", "-c", self.WHICH, env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])

    @unittest.skipUnless(os.name == "nt", "Windows resolution")
    def test_c1825_bash_only_on_system32_refused_before_queueing(self):
        sysroot = os.environ.get("SystemRoot", "C:\\Windows")
        env = dict(self.env, PATH=";".join([sysroot + "\\System32", sysroot, sysroot + "\\System32\\WindowsPowerShell\\v1.0"]))
        r = self.hold_cli("bash", "-c", self.WHICH, env=env)
        self.assertEqual(r.returncode, 3, r.stdout[-1500:] + r.stderr[-800:])
        self.assertIn("WSL", r.stdout)
        self.assertIn("Git", r.stdout)
        self.assertIn("bash.exe", r.stdout)
        self.assertFalse((self.root / L.QUEUE_LOG).exists(), "a refused bash job still queued")
        self.assertFalse(self.lock.exists())

    def test_c1829_held_job_sees_its_admitting_hold(self):
        out = self.root / "slot.json"
        job = [sys.executable, "-c", "import json, os, sys; p = os.environ.get('IDLE_LOCK_SLOT_FILE'); "
               "c = json.load(open(p)) if p else {}; json.dump({'tokenMatches': c.get('token') == "
               "os.environ.get('IDLE_LOCK_SLOT'), 'pid': c.get('pid')}, open(sys.argv[1], 'w'))", str(out)]
        before = os.environ.get("IDLE_LOCK_SLOT_FILE")
        self.assertEqual(L.hold(self.hold_opts(), job), 0)
        self.assertEqual(json.loads(out.read_text()), {"tokenMatches": True, "pid": os.getpid()})
        self.assertEqual(os.environ.get("IDLE_LOCK_SLOT_FILE"), before)        # restored after the hold


def free_drive():
    """A drive root that does not exist on this machine (its free space is unreadable)."""
    for c in "QRJKLMNOPUVWYZBA":
        if not os.path.exists(c + ":\\"):
            return c + ":"
    raise unittest.SkipTest("every drive letter is in use")


def here_volume():
    """The volume this test's scratch lives on, as `X:` (Windows) or `/`."""
    d = os.path.splitdrive(os.path.abspath(SCRATCH or tempfile.gettempdir()))[0]
    return d or "/"


class DiskFloor(unittest.TestCase):
    """C2220-C2227 (task 2026-11-13-idle-lock-disk-floor): `--min-disk VOL=GIB` is a disk floor, repeatable, checked
    in every idle check, before the hold queues, again just before the lock is taken, and logged (not enforced) while a
    job is held; an unreadable volume never passes; `--min-free-gb` is said to be memory."""

    M, SRC = L, SOURCE                                      # the arms below run these cases on a sabotaged copy

    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.d.name)
        (self.root / "lane").mkdir()
        self.lock = self.root / "lane" / "HEAVY-LOCK-disk.json"
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(self.root / "runlog"))
        os.environ["DBH_RUNLOG_DIR"] = str(self.root / "runlog")

    def tearDown(self):
        self.d.cleanup()

    def hold_opts(self, floors, **kw):
        o = opts(self.root, lock=str(self.lock), purpose="disk ka", max_min=2.0, wait_timeout_min=1.0,
                 take_first=False, no_wait=True, ready_file=None, release_file=None, slot_wait_min=1.0,
                 turn_poll_s=0.2, min_disk=floors)
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def log_rows(self):
        p = self.lock.parent / self.M.LOG_NAME
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def cli_run(self, *argv, timeout=180):
        return subprocess.run(cli(self.SRC, *argv), capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=self.env, timeout=timeout)

    def test_c2220_floor_above_real_free_space_is_a_wait_reason_naming_volume_free_and_floor(self):
        vol = here_volume()
        r = self.M.check(opts(self.root, min_disk=[(vol, 1e9)]), snap=snap())
        self.assertFalse(r["idle"], "a disk floor of 1e9 GiB on %s did not stop an idle verdict" % vol)
        why = [x for x in r["reasons"] if vol in x]
        self.assertEqual(len(why), 1, "no single reason names %s: %s" % (vol, r["reasons"]))
        self.assertRegex(why[0], r"\d+(\.\d+)? GiB free", "the reason gives no free space: %s" % why[0])
        self.assertIn("1e+09 GiB floor", why[0], "the reason gives no floor: %s" % why[0])
        self.assertTrue(self.M.check(opts(self.root, min_disk=[(vol, 0.001)]), snap=snap())["idle"],
                        "a floor below the real free space still blocked")

    def test_c2221_unreadable_volume_never_passes(self):
        vol = free_drive()
        r = self.M.check(opts(self.root, min_disk=[(vol, 0.001)]), snap=snap())
        self.assertFalse(r["idle"], "an unreadable volume %s counted as enough disk" % vol)
        self.assertTrue(any(vol in x and "unreadable" in x for x in r["reasons"]), r["reasons"])

    def test_c2222_cli_option_is_repeatable_and_names_only_the_short_volume(self):
        vol, bad = here_volume(), free_drive()
        r = self.cli_run("status", "--runs-root", str(self.root), "--min-free-gb", "0", "--exempt", "x",
                         "--min-disk", "%s=0.001" % vol, "--min-disk", "%s=1" % bad)
        self.assertEqual(r.returncode, 1, r.stdout[-1500:] + r.stderr[-1500:])
        reasons = json.loads(r.stdout)["reasons"]
        self.assertTrue(any(bad in x for x in reasons), reasons)
        self.assertFalse(any(x.startswith("disk %s" % vol) for x in reasons), "the passing floor is a reason: %s" % reasons)
        for malformed in ("X:", "X:=", "X:=abc", "=5", "X:=-1"):
            m = self.cli_run("status", "--runs-root", str(self.root), "--min-disk", malformed, timeout=60)
            self.assertEqual(m.returncode, 2, "malformed --min-disk %r accepted" % malformed)
            self.assertIn("--min-disk", m.stderr)

    def test_c2223_hold_refuses_before_queueing_in_one_sentence(self):
        vol = here_volume()
        r = self.cli_run("hold", "--lock", str(self.lock), "--purpose", "disk ka", "--max-min", "1",
                         "--wait-timeout-min", "1", "--slot-wait-min", "1", "--no-wait", "--runs-root", str(self.root),
                         "--min-disk", "%s=1e9" % vol, "--", sys.executable, "-c", "print('C2223-' + 'RAN' * 2)")
        self.assertEqual(r.returncode, 3, r.stdout[-1500:] + r.stderr[-1500:])
        self.assertNotIn("C2223-RANRAN", r.stdout, "the job ran under a disk floor it failed")
        lines = [x for x in r.stdout.splitlines() if x.startswith("refusing")]
        self.assertEqual(len(lines), 1, r.stdout[-1500:])
        self.assertIn(vol, lines[0])
        self.assertRegex(lines[0], r"\d+(\.\d+)? GiB free")
        self.assertFalse(self.lock.exists())
        self.assertFalse((self.root / self.M.QUEUE_LOG).exists(), "a disk refusal still queued")
        self.assertFalse(self.M.slot_path(self.root).exists())

    def test_c2224_take_time_recheck_refuses_after_the_disk_fell_while_queued(self):
        from unittest import mock
        seq = iter([500.0, 5.0])                            # enough when queueing, short at the take
        ran = []
        with mock.patch.object(self.M, "disk_free", lambda v: next(seq), create=True):
            code = self.M.hold(self.hold_opts([("X:", 22.0)]), [sys.executable, "-c", "pass"],
                          runner=lambda c, s: ran.append(c) or (0, None))
        self.assertEqual(code, 3, "a disk short at the take still held")
        self.assertEqual(ran, [], "the job ran")
        self.assertFalse(self.lock.exists())
        self.assertFalse(self.M.slot_path(self.root).exists(), "the slot was not given back")
        steps = [r.get("step") for r in self.log_rows()]
        self.assertIn("disk_refused", steps, steps)

    def test_c2225_idle_wait_names_the_disk_and_times_out(self):
        clk, lines = FakeClock(), []
        o = opts(self.root, min_disk=[(free_drive(), 1.0)], busy_interval_s=60.0)
        ok = self.M.wait_idle(o, 5, checker=lambda: self.M.check(o, snap=snap()), sleep=clk.sleep, clock=clk,
                         out=lambda *a, **k: lines.append(a[0]))
        self.assertFalse(ok)
        self.assertIn("unreadable", lines[-1], "the wait's last line does not say why: %s" % lines[-1])

    def test_c2226_disk_below_floor_during_a_held_job_is_logged_and_the_job_keeps_running(self):
        from unittest import mock
        state = {"n": 0}

        def reading(v):
            state["n"] += 1
            return 500.0 if state["n"] <= 2 else 5.0       # enough at queueing and take, then short
        job = [sys.executable, "-c", "import time; time.sleep(3); print('C2226-' + 'DONE' * 2)"]
        with mock.patch.object(self.M, "disk_free", reading, create=True), \
                mock.patch.object(self.M, "DISK_WATCH_S", 0.2, create=True):
            code = self.M.hold(self.hold_opts([("X:", 22.0)]), job)
        self.assertEqual(code, 0, "the held job was stopped")
        low = [r for r in self.log_rows() if r.get("step") == "disk_below_floor"]
        self.assertEqual(len(low), 1, "expected one disk_below_floor line per fall: %s" % [r.get("step") for r in self.log_rows()])
        self.assertEqual((low[0].get("volume"), low[0].get("freeGiB"), low[0].get("floorGiB")), ("X:", 5.0, 22.0))
        note = low[0].get("note") or ""
        for part in ("X:", "5.0 GiB free", "22 GiB floor", "not stopped"):
            self.assertIn(part, note, "the disk_below_floor line does not say %r: %s" % (part, low[0]))
        rel = [r for r in self.log_rows() if r.get("step") == "released"][-1]
        self.assertEqual(rel.get("reason"), "job-ended")

    def test_c2227_help_says_min_free_gb_is_memory_and_min_disk_is_disk(self):
        h = " ".join(self.M.parser()._subparsers._group_actions[0].choices["hold"].format_help().split())
        self.assertRegex(h, r"--min-free-gb \S+\s.*?memory", "--min-free-gb help does not say memory")
        self.assertRegex(h, r"--min-disk \S+\s.*?disk", "--min-disk has no help naming disk")
        doc = " ".join((self.M.__doc__ or "").split())
        self.assertRegex(doc, r"--min-free-gb[^.]*memory", "the docstring does not say --min-free-gb is memory")
        self.assertIn("--min-disk", doc)



#: D1-D4: each removes one piece of the disk floor; the case it protects must go red on its own assertion.
D_ARMS = {
    "d1": ('        elif r["freeGiB"] < r["floorGiB"]:', "        elif False:",
           "test_c2220_floor_above_real_free_space_is_a_wait_reason_naming_volume_free_and_floor",
           "did not stop an idle verdict"),
    "d2": ('            out.append("disk %s free space unreadable (%s); not counted as enough" % (r["volume"], r["error"]))',
           "            pass", "test_c2221_unreadable_volume_never_passes", "counted as enough disk"),
    "d3": ("    short = disk_short(at_take)", "    short = []",
           "test_c2224_take_time_recheck_refuses_after_the_disk_fell_while_queued", "a disk short at the take still held"),
    "d4": ('step="disk_below_floor"', 'step="disk_below_floor_sabotaged"',
           "test_c2226_disk_below_floor_during_a_held_job_is_logged_and_the_job_keeps_running",
           "expected one disk_below_floor line"),
}


class DiskFloorArms(unittest.TestCase):
    """D1-D4 (task 2026-11-13-idle-lock-disk-floor): the sabotage arms of C2220, C2221, C2224 and C2226."""

    def arm(self, name):
        old, new, case, msg = D_ARMS[name]
        with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
            bad = sabotaged(SOURCE, old, new, d)
            t = type("DiskFloorOn_" + name, (DiskFloor,), {"M": load(bad), "SRC": bad})(case)
            t.setUp()
            try:
                with self.assertRaises(AssertionError) as cm:   # a crash is an error here, not a pass
                    getattr(t, case)()
            finally:
                t.tearDown()
        self.assertIn(msg, str(cm.exception), "arm %s red for another reason: %s" % (name, cm.exception))

    def test_d1_floor_comparison_removed_turns_c2220_red(self):
        self.arm("d1")

    def test_d2_unreadable_passes_turns_c2221_red(self):
        self.arm("d2")

    def test_d3_take_time_recheck_removed_turns_c2224_red(self):
        self.arm("d3")

    def test_d4_mid_job_line_not_written_turns_c2226_red(self):
        self.arm("d4")


# ---------------------------------------------------------------------------------------------------------------------
# Two locks, not one (2026-11-26): heavy compute and a game launch do not wait for each other; `exclusive` waits for
# both and holds up both.

GAME = {"T_LOCK_PREFIX": "GAME-LOCK-"}
EXCL = {"T_CLASS": "exclusive"}
C1_LINE = '    return a == "exclusive" or b == "exclusive" or a == b'
C1_BAD = "    return True"
C2_LINE = '        if self.klass != "exclusive" and any(ticket_class(e) == "exclusive" for e in ahead):'
C2_BAD = "        if False:"


class ClassUnits(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        (self.root / "lane").mkdir()
        self.saved = os.environ.pop(L.SLOT_ENV, None)
        self.other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])

    def tearDown(self):
        self.other.kill()
        self.other.wait(10)
        if self.saved is not None:
            os.environ[L.SLOT_ENV] = self.saved
        self.d.cleanup()

    def held(self, name, **content):
        lk = self.root / "lane" / name
        lk.write_text(json.dumps(dict({"pid": self.other.pid, "purpose": "other"}, **content)), encoding="utf-8")
        return lk

    def test_c1_the_class_comes_from_the_lock_name_unless_given(self):
        self.assertEqual(L.class_of_name("x/GAME-LOCK-a.json"), "game")
        self.assertEqual(L.class_of_name("x/HEAVY-LOCK-a"), "heavy")
        self.assertEqual(L.class_of_name("x/some-lock"), "heavy")
        self.assertEqual(L.class_for(opts(self.root, lock="x/GAME-LOCK-a")), "game")
        self.assertEqual(L.class_for(opts(self.root, lock="x/GAME-LOCK-a", klass="exclusive")), "exclusive")
        self.assertEqual(L.class_for(opts(self.root, own_lock="x/HEAVY-LOCK-a")), "heavy")
        self.assertEqual(L.class_for(opts(self.root)), "exclusive")                # a bare status counts everything
        got = {(a, b) for a in L.CLASSES for b in L.CLASSES if L.conflicts(a, b)}
        # 2026-11-27 (small lane): updated deliberately; `small` is a fourth class that waits for itself (in the queue)
        # and for `exclusive`, like the others.
        self.assertEqual(got, {("heavy", "heavy"), ("game", "game"), ("exclusive", "exclusive"), ("heavy", "exclusive"),
                               ("exclusive", "heavy"), ("game", "exclusive"), ("exclusive", "game"),
                               ("small", "small"), ("small", "exclusive"), ("exclusive", "small")})

    def test_c2_processes_count_by_class(self):
        procs = snap({"name": "SkyrimSE.exe", "pid": 20, "cmd": "X:\\lab\\SkyrimSE.exe"},
                     {"name": "ModOrganizer.exe", "pid": 21, "cmd": "X:\\lab\\ModOrganizer.exe"},
                     {"name": "viewprobe.exe", "pid": 22, "cmd": "C:\\b\\viewprobe.exe --x"})["processes"]

        def names(*k):
            return sorted(c.split()[0] for c in L.blocking(procs, 5, [], *k)[0])
        self.assertEqual(names("heavy"), ["viewprobe.exe"])                        # rejects: a game holding up a build
        self.assertEqual(names("game"), ["ModOrganizer.exe", "SkyrimSE.exe"])      # rejects: a probe holding up a launch
        self.assertEqual(names("exclusive"), ["ModOrganizer.exe", "SkyrimSE.exe", "viewprobe.exe"])
        self.assertEqual(names(), ["ModOrganizer.exe", "SkyrimSE.exe", "viewprobe.exe"])    # the default is unchanged

    def test_c3_the_idle_check_reads_only_the_locks_that_wait_for_its_class(self):
        g, h = self.held("GAME-LOCK-g"), self.held("HEAVY-LOCK-h")

        def why(**kw):
            return L.check(opts(self.root, **kw), snap=snap())["reasons"]
        self.assertEqual(len(why(klass="heavy")), 1)
        self.assertIn(str(h), why(klass="heavy")[0])
        self.assertEqual(len(why(klass="game")), 1)
        self.assertIn(str(g), why(klass="game")[0])
        self.assertEqual(len(why(klass="exclusive")), 2)
        self.assertEqual(len(why()), 2)                                            # bare: everything, as before
        self.assertEqual(why(own_lock=str(h)), [])                                 # a heavy holder ignores the game lock
        h.unlink()
        g.unlink()
        x = self.held("HEAVY-LOCK-bench", **{"class": "exclusive"})                # a benchmark holds up a game launch
        self.assertEqual(len(why(klass="game")), 1)
        self.assertIn(str(x), why(klass="game")[0])
        low = L.check(opts(self.root, klass="game"), snap=snap(free_mb=1000))["reasons"]
        self.assertTrue(any("free memory" in r for r in low), low)                 # the memory floor is every class's

    def test_c4_an_exclusive_take_is_both_slots_or_neither(self):
        lock = self.root / "lane" / "HEAVY-LOCK-bench"
        game_slot = L.slot_path(self.root, L.GAME_SLOT_NAME)
        game_slot.write_text(json.dumps({"pid": self.other.pid, "token": "theirs", "lock": "x/GAME-LOCK-o", "purpose": "g"}))
        mode, why = L.take_slots(self.root, lock, "bench", "exclusive")
        self.assertEqual(mode, "busy")
        self.assertIn("GAME-SLOT", why)
        self.assertFalse(L.slot_path(self.root).exists(), "the heavy slot was kept although the game slot was busy")
        mode, token = L.take_slots(self.root, lock, "build", "heavy")              # heavy does not need the game slot
        self.assertEqual(mode, "taken")
        L.release_slot(self.root, token, lock, "test")
        game_slot.unlink()
        mode, token = L.take_slots(self.root, lock, "bench", "exclusive")
        self.assertEqual(mode, "taken")
        for name in (L.SLOT_NAME, L.GAME_SLOT_NAME):
            c = json.loads(L.slot_path(self.root, name).read_text())
            self.assertEqual((c["token"], c["class"]), (token, "exclusive"))
            L.release_slot(self.root, token, lock, "test", name=name)
            self.assertFalse(L.slot_path(self.root, name).exists())

    def test_c5_the_lock_records_its_class(self):
        lock = self.root / "lane" / "GAME-LOCK-run"
        self.assertIsNone(L.take(lock, "p", 1))
        self.assertEqual(json.loads(lock.read_text())["class"], "game")
        self.assertEqual(L.lock_class(lock), "game")
        lock.unlink()
        self.assertIsNone(L.take(lock, "p", 1, "exclusive"))
        self.assertEqual(L.lock_class(lock), "exclusive")
        lock.unlink()


class ClassOrder(unittest.TestCase):
    """A game launch runs beside heavy compute; two of a kind still take turns; an exclusive hold waits for both kinds
    and both kinds wait behind it."""

    def names(self, lab):
        return [r[0] for r in lab.order()]

    def beside(self, source):
        lab = self.lab = Lab(source)
        try:
            lab.new("H")                                            # heavy holder
            self.assertTrue(until(lambda: lab.order(), 60), "holder H never ran")
            lab.new("A", poll=0.2)                                  # heavy, queued behind H
            time.sleep(0.3)
            lab.new("G", poll=0.2, **GAME)                          # a game launch, queued after both
            ran = until(lambda: "G" in self.names(lab), 20)
            self.assertTrue(ran, "the game launch waited for heavy compute: %s" % self.names(lab))
            self.assertEqual(self.names(lab), ["H", "G"])           # A still waits for H
            lab.new("G2", poll=0.2, **GAME)
            time.sleep(2.0)
            self.assertEqual(self.names(lab), ["H", "G"], "two game launches ran at once")
            lab.release("G")
            self.assertTrue(until(lambda: self.names(lab) == ["H", "G", "G2"], 30), self.names(lab))
            lab.release("H")
            self.assertTrue(until(lambda: self.names(lab) == ["H", "G", "G2", "A"], 30), self.names(lab))
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_c6_a_game_launch_runs_beside_heavy_compute(self):
        self.beside(SOURCE)

    def test_c7_sabotage_everything_conflicts_turns_c6_red(self):
        with tempfile.TemporaryDirectory() as d:
            bad = sabotaged(SOURCE, C1_LINE, C1_BAD, d)
            with self.assertRaises(AssertionError) as cm:
                self.beside(bad)
        self.assertIn("the game launch waited for heavy compute", str(cm.exception))
        no_traceback(self, self.lab)

    def past(self, source):
        """An exclusive waiter kept waiting by heavy work queued before it does not hold up a game launch; nothing
        queued after it of the kind it waits on goes past; and nothing runs beside it once it holds."""
        lab = self.lab = Lab(source)
        try:
            lab.new("H")                                            # heavy holder, queued before the benchmark
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.new("X", poll=0.2, **EXCL)                          # a benchmark: needs both slots, so it waits for H
            time.sleep(0.3)
            lab.new("G", poll=0.2, **GAME)                          # a game launch queued behind the benchmark
            ran = until(lambda: "G" in self.names(lab), 20)
            self.assertTrue(ran, "a game launch waited behind an exclusive hold that could not start: %s" % self.names(lab))
            lab.new("A", poll=0.2)                                  # heavy, queued after the benchmark
            lab.release("H")
            time.sleep(2.5)
            self.assertEqual(self.names(lab), ["H", "G"], "work queued after an exclusive hold went past it")
            lab.new("G2", poll=0.2, **GAME)                         # H is gone: no game launch goes past any more
            lab.release("G")
            self.assertTrue(until(lambda: self.names(lab) == ["H", "G", "X"], 30), self.names(lab))
            self.assertTrue(L.slot_path(lab.root).exists() and L.slot_path(lab.root, L.GAME_SLOT_NAME).exists())
            time.sleep(1.5)
            self.assertEqual(self.names(lab), ["H", "G", "X"], "something ran beside an exclusive hold")
            lab.release("X")
            self.assertTrue(until(lambda: sorted(self.names(lab)[3:]) == ["A", "G2"], 30), self.names(lab))
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_c8_a_waiting_exclusive_hold_blocks_only_what_it_can_use(self):
        self.past(SOURCE)

    def test_c9_sabotage_nothing_goes_past_turns_c8_red(self):
        with tempfile.TemporaryDirectory() as d:
            bad = sabotaged(SOURCE, C2_LINE, C2_BAD, d)
            with self.assertRaises(AssertionError) as cm:
                self.past(bad)
        self.assertIn("a game launch waited behind an exclusive hold that could not start", str(cm.exception))
        no_traceback(self, self.lab)


# ---------------------------------------------------------------------------------------------------------------------
# The small lane (2026-11-27): SMALL-LOCK jobs (builds and tests in the caller's own worktree, guards, self-tests, read-only
# scans under the caps) run in SMALL_SLOTS slots beside heavy work and game launches, under a memory and time cap; and a
# check at queue time refuses a job whose script does not parse or whose --preflight fails.

SMALL = {"T_LOCK_PREFIX": "SMALL-LOCK-"}
S4_LINE = '    return conflicts(klass, other) and not (klass == other == "small")'
S4_BAD = "    return True"
S6_LINE = "            if peak >= cap:"
S6_BAD = "            if False:"
S8_LINE = "    why = queue_time_refusal(cmd, opts)"
S8_BAD = "    why = None"
EXIT_MEM_CAP = 125                                          # literal, so the red run against older code fails on it


def refusing_lines(r):
    return [x for x in r.stdout.splitlines() if x.startswith("refusing")]


class SmallUnits(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.d.name)
        (self.root / "lane").mkdir()
        self.saved = os.environ.pop(L.SLOT_ENV, None)
        self.other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(self.root / "runlog"))

    def tearDown(self):
        self.other.kill()
        self.other.wait(10)
        if self.saved is not None:
            os.environ[L.SLOT_ENV] = self.saved
        self.d.cleanup()

    def held(self, name, **content):
        lk = self.root / "lane" / name
        lk.write_text(json.dumps(dict({"pid": self.other.pid, "purpose": "other"}, **content)), encoding="utf-8")
        return lk

    def hold_cli(self, lock, *argv):
        return subprocess.run(cli(SOURCE, "hold", "--lock", str(self.root / "lane" / lock), "--purpose", "s1",
                                  "--wait-timeout-min", "1", "--slot-wait-min", "1", "--no-wait",
                                  "--runs-root", str(self.root), *argv), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=self.env, timeout=120)

    def test_s1_class_from_the_name_the_refusals_and_the_conflicts_table(self):
        self.assertIn("small", L.CLASSES)
        self.assertEqual(L.class_of_name("x/SMALL-LOCK-a.json"), "small")
        self.assertEqual(L.class_of_name("x/small-lock-a"), "small")
        self.assertEqual(L.class_for(opts(self.root, lock="x/SMALL-LOCK-a")), "small")
        got = {(a, b) for a in L.CLASSES for b in L.CLASSES if L.conflicts(a, b)}
        self.assertEqual(got, {("heavy", "heavy"), ("game", "game"), ("exclusive", "exclusive"), ("small", "small"),
                               ("heavy", "exclusive"), ("exclusive", "heavy"), ("game", "exclusive"),
                               ("exclusive", "game"), ("small", "exclusive"), ("exclusive", "small")})
        job = ["--", sys.executable, "-c", "print('S1-' + 'RAN' * 2)"]
        cases = [("HEAVY-LOCK-a", ["--class", "small", "--max-min", "5"], "SMALL-LOCK"),
                 ("SMALL-LOCK-a", ["--class", "heavy", "--max-min", "5"], "SMALL-LOCK"),
                 ("SMALL-LOCK-a", ["--class", "exclusive", "--max-min", "5"], "SMALL-LOCK"),
                 ("SMALL-LOCK-a", ["--max-min", "16"], "15"),
                 ("SMALL-LOCK-a", ["--max-min", "5", "--mem-cap-gb", "9"], "8 GB"),
                 ("HEAVY-LOCK-a", ["--max-min", "5", "--mem-cap-gb", "2"], "small"),
                 ("SMALL-LOCK-a", ["--max-min", "5"], "command")]
        for i, (lock, argv, word) in enumerate(cases):
            r = self.hold_cli(lock, *(argv + (job if i < len(cases) - 1 else [])))
            self.assertEqual(r.returncode, 3, "case %d %s %s was not refused: %s" % (i, lock, argv, r.stdout[-800:] + r.stderr[-800:]))
            lines = refusing_lines(r)
            self.assertEqual(len(lines), 1, r.stdout[-1500:])
            self.assertIn(word, lines[0])
            self.assertNotIn("S1-RANRAN", r.stdout)
            self.assertFalse((self.root / L.QUEUE_LOG).exists(), "case %d queued before refusing" % i)
        a = L.parser().parse_args(["hold", "--lock", "x/SMALL-LOCK-a", "--purpose", "p", "--max-min", "5",
                                   "--wait-timeout-min", "1"])
        L.resolve_defaults(a)
        self.assertEqual((a.min_free_gb, a.checks, a.mem_cap_gb), (8.0, 1, 6.0))
        a = L.parser().parse_args(["hold", "--lock", "x/SMALL-LOCK-a", "--purpose", "p", "--max-min", "5",
                                   "--wait-timeout-min", "1", "--min-free-gb", "20", "--checks", "2"])
        L.resolve_defaults(a)
        self.assertEqual((a.min_free_gb, a.checks), (20.0, 2))
        a = L.parser().parse_args(["hold", "--lock", "x/HEAVY-LOCK-a", "--purpose", "p", "--max-min", "5",
                                   "--wait-timeout-min", "1"])
        L.resolve_defaults(a)
        self.assertEqual((a.min_free_gb, a.checks, a.mem_cap_gb), (16.0, 3, None))

    def test_s2_idle_checks_by_class_around_a_small_job(self):
        small = self.held("SMALL-LOCK-s", **{"class": "small"})
        procs = [{"name": "viewprobe.exe", "pid": 40, "ppid": self.other.pid, "cmd": "C:\\b\\viewprobe.exe --self-test"},
                 {"name": "dotnet.exe", "pid": 42, "ppid": 40, "cmd": "dotnet exec C:\\b\\overlapprobe.dll"},
                 {"name": "contactprobe.exe", "pid": 41, "ppid": 1, "cmd": "contactprobe.exe"},
                 {"name": "SkyrimSE.exe", "pid": 43, "ppid": 1, "cmd": "X:\\lab\\SkyrimSE.exe"}]

        def why(free_mb=40000, **kw):
            return L.check(opts(self.root, **kw), snap=snap(*procs, free_mb=free_mb))["reasons"]
        heavy = why(klass="heavy")
        self.assertEqual(heavy, ["running contactprobe.exe pid 41"],
                         "a heavy check counted the small job or missed the unrelated probe: %s" % heavy)
        excl = why(klass="exclusive")
        for part in ("pid 40", "pid 41", "pid 42", "pid 43", str(small)):
            self.assertTrue(any(part in r for r in excl), "an exclusive check missed %s: %s" % (part, excl))
        small.unlink()
        slot = L.slot_path(self.root, L.small_slot_names()[0])                 # a holder known only by its slot
        slot.write_text(json.dumps({"pid": self.other.pid, "token": "t", "lock": "x/SMALL-LOCK-q", "class": "small"}))
        self.assertEqual(why(klass="heavy"), ["running contactprobe.exe pid 41"])
        slot.unlink()
        self.assertEqual(len([r for r in why(klass="heavy") if r.startswith("running")]), 3)   # no small holder: all count
        self.held("HEAVY-LOCK-h")
        self.held("SMALL-LOCK-other", **{"class": "small"})
        self.assertEqual(why(klass="small", min_free_gb=8.0), [], "a small check counted a process or a heavy/small lock")
        x = self.held("HEAVY-LOCK-bench", **{"class": "exclusive"})
        s = why(klass="small", min_free_gb=8.0)
        self.assertEqual(len(s), 1, s)
        self.assertIn(str(x), s[0])
        x.unlink()
        low = why(klass="small", min_free_gb=8.0, free_mb=4000)
        self.assertTrue(any("free memory" in r for r in low), low)

    def test_s3_two_small_slots_and_an_exclusive_take_needs_all(self):
        lock = self.root / "lane" / "SMALL-LOCK-s"
        self.assertEqual(L.SMALL_SLOTS, 2)
        t1 = L.take_slots(self.root, lock, "s1", "small")
        t2 = L.take_slots(self.root, lock, "s2", "small")
        self.assertEqual((t1[0], t2[0]), ("taken", "taken"))
        mode, why = L.take_slots(self.root, lock, "s3", "small")
        self.assertEqual(mode, "busy", "a third small take got a slot")
        self.assertIn("SMALL-SLOT", why)
        held = sorted(p.name for p in self.root.glob("SMALL-SLOT-*") if not p.name.endswith(".guard"))
        self.assertEqual(held, ["SMALL-SLOT-1", "SMALL-SLOT-2"])
        mode, why = L.take_slots(self.root, lock, "bench", "exclusive")
        self.assertEqual(mode, "busy", "an exclusive take ran beside small jobs")
        self.assertFalse(L.slot_path(self.root).exists(), "the exclusive take kept a slot although a small one was busy")
        self.assertFalse(L.slot_path(self.root, L.GAME_SLOT_NAME).exists())
        L.release_slots(self.root, t1[1], lock, "test", "small")
        self.assertEqual(L.take_slots(self.root, lock, "s3", "small")[0], "taken")      # a release frees one
        for p in self.root.glob("SMALL-SLOT-*"):
            if not p.name.endswith(".guard"):
                p.unlink()
        mode, token = L.take_slots(self.root, lock, "bench", "exclusive")
        self.assertEqual(mode, "taken")
        for name in (L.SLOT_NAME, L.GAME_SLOT_NAME) + L.small_slot_names():
            self.assertEqual(json.loads(L.slot_path(self.root, name).read_text())["token"], token, name)
        self.assertEqual(L.take_slots(self.root, lock, "s4", "small")[0], "busy", "a small take ran beside an exclusive")
        L.release_slots(self.root, token, lock, "test", "exclusive")
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if "SLOT" in p.name and not p.name.endswith(".guard")), [])


class SmallOrder(unittest.TestCase):
    """S4, S5: small jobs run beside heavy work, two at a time; exclusive and small wait for each other."""

    def names(self, lab):
        return [r[0] for r in lab.order()]

    def beside(self, source):
        lab = self.lab = Lab(source)
        try:
            lab.new("H")                                            # heavy holder
            self.assertTrue(until(lambda: lab.order(), 60), "holder H never ran")
            lab.new("A", poll=0.2)                                  # heavy, waits for H
            time.sleep(0.3)
            lab.new("S1", poll=0.2, **SMALL)
            time.sleep(0.3)
            lab.new("S2", poll=0.2, **SMALL)
            ran = until(lambda: {"S1", "S2"} <= set(self.names(lab)), 20)
            self.assertTrue(ran, "a small job waited for heavy work: %s" % self.names(lab))
            lab.new("S3", poll=0.2, **SMALL)
            time.sleep(2.0)
            self.assertEqual(sorted(self.names(lab)), ["H", "S1", "S2"], "a third small job ran beside two")
            st = L.queue_status(argparse.Namespace(runs_root=str(lab.root), pause_file=None))
            self.assertEqual(sorted(h["purpose"] for h in st["smallHolders"]), ["ka S1", "ka S2"], st["smallHolders"])
            self.assertEqual([(e["purpose"], e["class"]) for e in st["queue"]], [("ka A", "heavy"), ("ka S3", "small")])
            self.assertIn("small holders (2 of 2)", L.status_text(dict(st, idle=False, reasons=["x"], **{"class": "small"})))
            lab.release("S1")
            self.assertTrue(until(lambda: "S3" in self.names(lab), 30), "S3 never ran after S1 ended")
            self.assertNotIn("A", self.names(lab), "the heavy waiter ran beside the heavy holder")
            lab.release("H")
            self.assertTrue(until(lambda: "A" in self.names(lab), 30), self.names(lab))
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_s4_small_jobs_run_beside_heavy_two_at_a_time(self):
        self.beside(SOURCE)

    def test_s4_sabotage_small_waits_for_heavy_turns_s4_red(self):
        with tempfile.TemporaryDirectory() as d:
            bad = sabotaged(SOURCE, S4_LINE, S4_BAD, d)
            with self.assertRaises(AssertionError) as cm:
                self.beside(bad)
        self.assertIn("a small job waited for heavy work", str(cm.exception))
        no_traceback(self, self.lab)

    def test_s5_exclusive_and_small_wait_for_each_other(self):
        lab = Lab()
        try:
            lab.new("X", poll=0.2, **EXCL)
            self.assertTrue(until(lambda: lab.order(), 60), "exclusive X never ran")
            lab.new("S", poll=0.2, **SMALL)
            time.sleep(3.0)
            self.assertEqual(self.names(lab), ["X"], "a small job ran beside an exclusive hold")
            lab.release("X")
            self.assertTrue(until(lambda: self.names(lab) == ["X", "S"], 30), "the small job never ran: %s" % self.names(lab))
            lab.new("X2", poll=0.2, **EXCL)
            time.sleep(3.0)
            self.assertEqual(self.names(lab), ["X", "S"], "an exclusive hold ran beside a small job")
            lab.release("S")
            self.assertTrue(until(lambda: self.names(lab) == ["X", "S", "X2"], 30), self.names(lab))
        finally:
            lab.close()
        no_traceback(self, lab)

    def test_s5_small_goes_past_an_exclusive_waiter_kept_by_heavy(self):
        lab = Lab()
        try:
            lab.new("H")                                            # heavy holder, queued before the benchmark
            self.assertTrue(until(lambda: lab.order(), 60))
            lab.new("X", poll=0.2, **EXCL)                          # waits for H
            time.sleep(0.3)
            lab.new("S", poll=0.2, **SMALL)                         # queued after X
            self.assertTrue(until(lambda: "S" in self.names(lab), 20),
                            "a small job waited behind an exclusive hold that could not start: %s" % self.names(lab))
            lab.release("S")
            lab.release("H")
            self.assertTrue(until(lambda: self.names(lab) == ["H", "S", "X"], 30), self.names(lab))
        finally:
            lab.close()
        no_traceback(self, lab)


class SmallCap(unittest.TestCase):
    """S6, S7: a small job past its memory cap is stopped with its own exit code and sentence; small and heavy jobs'
    release lines carry their peak job memory and CPU time; game holds carry neither."""

    M, SRC = L, SOURCE

    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.d.name)
        (self.root / "lane").mkdir()
        self.lock = self.root / "lane" / "SMALL-LOCK-cap.json"
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(self.root / "runlog"))
        self.env.pop(L.SLOT_ENV, None)
        os.environ["DBH_RUNLOG_DIR"] = str(self.root / "runlog")
        self.saved = os.environ.pop(L.SLOT_ENV, None)

    def tearDown(self):
        if self.saved is not None:
            os.environ[L.SLOT_ENV] = self.saved
        self.d.cleanup()

    def released(self, lock=None):
        p = Path(lock or self.lock).parent / L.LOG_NAME
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
        rel = [r for r in rows if r.get("step") == "released"]
        return rel[-1] if rel else {}

    def hold_cli(self, cap, *job):
        return subprocess.run(cli(self.SRC, "hold", "--lock", str(self.lock), "--purpose", "cap ka", "--max-min", "2",
                                  "--wait-timeout-min", "1", "--slot-wait-min", "1", "--no-wait",
                                  "--runs-root", str(self.root), "--mem-cap-gb", cap, "--", *job),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=self.env,
                              timeout=180)

    def hold_opts(self, lock, **kw):
        o = opts(self.root, lock=str(lock), purpose="acct", max_min=2.0, wait_timeout_min=1.0, take_first=False,
                 no_wait=True, ready_file=None, release_file=None, slot_wait_min=1.0, turn_poll_s=0.2)
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def test_s6_a_small_job_past_its_cap_is_stopped(self):
        job = [sys.executable, "-c", "import time; b = bytearray(600 * 2**20); time.sleep(8); print('S6-' + 'LIVED' * 2)"]
        r = self.hold_cli("0.25", *job)
        self.assertEqual(r.returncode, EXIT_MEM_CAP, "the small job ran past its memory cap: exit %s; %s" % (
            r.returncode, (r.stdout[-1200:] + r.stderr[-800:])))
        self.assertNotIn("S6-LIVEDLIVED", r.stdout)
        self.assertIn("reached the small lane's 0.25 GB memory cap (peak ", r.stdout)
        self.assertIn("queue it again as heavy, under a HEAVY-LOCK name", r.stdout)
        rel = self.released()
        self.assertIs(rel.get("capReached"), True, rel)
        self.assertGreaterEqual(rel.get("peakJobMemMB") or 0, 256, rel)
        self.assertEqual(rel.get("reason"), "small-mem-cap", rel)
        self.assertFalse(self.lock.exists())
        self.assertEqual([p.name for p in self.root.glob("SMALL-SLOT-*") if not p.name.endswith(".guard")], [])

    def test_s6_a_small_job_under_its_cap_completes_and_is_measured(self):
        r = self.hold_cli("0.25", sys.executable, "-c", "import time; time.sleep(0.5); print('S6-' + 'OK' * 2)")
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
        self.assertIn("S6-OKOK", r.stdout)
        rel = self.released()
        self.assertIs(rel.get("capReached"), False, rel)
        self.assertGreater(rel.get("peakJobMemMB") or 0, 0, rel)
        self.assertIsInstance(rel.get("cpuSeconds"), (int, float), rel)

    def test_s6_without_accounting_small_is_refused_and_heavy_runs_with_nulls(self):
        from unittest import mock
        ran, out = [], __import__("io").StringIO()
        with mock.patch.object(self.M.JobAccounting, "setup", lambda self: "the test turned job accounting off"), \
                __import__("contextlib").redirect_stdout(out):
            code = self.M.hold(self.hold_opts(self.lock, mem_cap_gb=6.0), [sys.executable, "-c", "pass"],
                               runner=lambda c, s: ran.append(c) or (0, None))
        self.assertEqual(code, 3, out.getvalue()[-1500:])
        self.assertEqual(ran, [], "a small job ran without a memory cap")
        self.assertIn("queue it as heavy", out.getvalue())
        self.assertFalse(self.lock.exists())
        self.assertEqual([p.name for p in self.root.glob("SMALL-SLOT-*") if not p.name.endswith(".guard")], [])
        heavy = self.root / "lane" / "HEAVY-LOCK-acct"
        with mock.patch.object(self.M.JobAccounting, "setup", lambda self: "the test turned job accounting off"):
            self.assertEqual(self.M.hold(self.hold_opts(heavy), [sys.executable, "-c", "pass"]), 0)
        rel = self.released(heavy)
        self.assertEqual((rel.get("peakJobMemMB", "absent"), rel.get("cpuSeconds", "absent")), (None, None), rel)
        self.assertIn("the test turned job accounting off", rel.get("peakWhy") or "", rel)

    def test_s7_heavy_release_carries_memory_and_cpu_and_game_does_not(self):
        heavy = self.root / "lane" / "HEAVY-LOCK-acct"
        job = [sys.executable, "-c", "b = bytearray(64 * 2**20); import time; t = time.process_time()\n"
                                     "while time.process_time() - t < 0.5: pass"]
        self.assertEqual(self.M.hold(self.hold_opts(heavy), job), 0)
        rel = self.released(heavy)
        self.assertGreaterEqual(rel.get("peakJobMemMB") or 0, 64, "a heavy release line has no peak job memory: %s" % rel)
        self.assertGreaterEqual(rel.get("cpuSeconds") or 0, 0.4, rel)
        self.assertNotIn("capReached", rel)
        game = self.root / "lane" / "GAME-LOCK-acct"
        self.assertEqual(self.M.hold(self.hold_opts(game), [sys.executable, "-c", "pass"]), 0)
        rel = self.released(game)
        self.assertEqual(rel.get("reason"), "job-ended")
        for k in ("peakJobMemMB", "cpuSeconds", "peakWhy", "capReached"):
            self.assertNotIn(k, rel, "a game hold carries %s" % k)


class SmallCapArm(unittest.TestCase):
    def test_s6_sabotage_cap_never_checked_turns_s6_red(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
            bad = sabotaged(SOURCE, S6_LINE, S6_BAD, d)
            case = "test_s6_a_small_job_past_its_cap_is_stopped"
            t = type("SmallCapOnS6", (SmallCap,), {"M": load(bad), "SRC": bad})(case)
            t.setUp()
            try:
                with self.assertRaises(AssertionError) as cm:
                    getattr(t, case)()
            finally:
                t.tearDown()
        self.assertIn("the small job ran past its memory cap", str(cm.exception))


class QueueTimeCheck(unittest.TestCase):
    """S8: a job whose script does not parse, or whose --preflight fails, is refused before it queues."""

    M, SRC = L, SOURCE

    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.root = Path(self.d.name)
        (self.root / "lane").mkdir()
        self.lock = self.root / "lane" / "HEAVY-LOCK-pre.json"
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", DBH_RUNLOG_DIR=str(self.root / "runlog"))
        self.env.pop(L.SLOT_ENV, None)

    def tearDown(self):
        self.d.cleanup()

    def hold_cli(self, *argv):
        return subprocess.run(cli(self.SRC, "hold", "--lock", str(self.lock), "--purpose", "pre ka", "--max-min", "2",
                                  "--wait-timeout-min", "1", "--slot-wait-min", "1", "--no-wait",
                                  "--runs-root", str(self.root), *argv), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=self.env, timeout=180)

    def log_steps(self):
        p = self.lock.parent / L.LOG_NAME
        return [json.loads(x).get("step") for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def refused_before_queueing(self, r, what, *parts):
        self.assertEqual(r.returncode, 3, "%s was queued: exit %s; %s" % (what, r.returncode, r.stdout[-1200:] + r.stderr[-600:]))
        lines = refusing_lines(r)
        self.assertEqual(len(lines), 1, r.stdout[-1500:])
        for p in parts:
            self.assertIn(p, r.stdout)
        self.assertFalse((self.root / L.QUEUE_LOG).exists(), "%s left a ticket" % what)
        self.assertFalse(self.lock.exists())
        self.assertIn("preflight_refused", self.log_steps())

    def test_s8_a_script_with_a_syntax_error_is_refused_at_queue_time(self):
        bad = self.root / "bad.sh"
        bad.write_text("if then\n  echo (\nfi\n", encoding="utf-8")
        r = self.hold_cli("--", fixture_bash(), str(bad))
        self.refused_before_queueing(r, "a script with a syntax error", "bad.sh", "syntax")
        (self.lock.parent / L.LOG_NAME).unlink()
        badpy = self.root / "bad.py"
        badpy.write_text("def f(:\n    pass\n", encoding="utf-8")
        r = self.hold_cli("--", sys.executable, "-B", str(badpy))
        self.refused_before_queueing(r, "a script with a syntax error", "bad.py", "SyntaxError")
        good = self.root / "good.sh"
        good.write_text("echo S8-$((40+2))OK\n", encoding="utf-8")
        r = self.hold_cli("--", fixture_bash(), str(good))
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-600:])
        self.assertIn("S8-42OK", r.stdout)

    def test_s8_preflight_refuses_on_failure_and_proceeds_on_success(self):
        job = ["--", sys.executable, "-c", "print('S8-' + 'RAN' * 2)"]
        r = self.hold_cli("--preflight", '"%s" -c exit(4)' % sys.executable, *job)
        self.refused_before_queueing(r, "a job whose preflight failed", "exit(4)", "exited 4")
        self.assertNotIn("S8-RANRAN", r.stdout)
        r = self.hold_cli("--preflight", '"%s" -c exit(0)' % sys.executable, "--preflight",
                          '"%s" -c pass' % sys.executable, *job)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-600:])
        self.assertIn("S8-RANRAN", r.stdout)

    def test_s8_sabotage_no_queue_time_check_turns_s8_red(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
            bad = sabotaged(SOURCE, S8_LINE, S8_BAD, d)
            case = "test_s8_a_script_with_a_syntax_error_is_refused_at_queue_time"
            t = type("QueueTimeOnS8", (QueueTimeCheck,), {"M": load(bad), "SRC": bad})(case)
            t.setUp()
            try:
                with self.assertRaises(AssertionError) as cm:
                    getattr(t, case)()
            finally:
                t.tearDown()
        self.assertIn("a script with a syntax error was queued", str(cm.exception))


S9_LINE = "    if os.environ.get(PRIVATE_ROOT_ENV) or _norm(root) == _norm(RUNS_ROOT):"
S9_BAD = "    if True:"


class SharedQueue(unittest.TestCase):
    """S9: a hold on a runs root other than the machine's shared one waits for nobody, so it is refused before it queues
    (2026-11-27: a small job given --runs-root <its run folder> took a private slot beside two running small jobs)."""

    M, SRC = L, SOURCE
    setUp, tearDown, hold_cli = QueueTimeCheck.setUp, QueueTimeCheck.tearDown, QueueTimeCheck.hold_cli

    def test_s9_a_private_runs_root_is_refused_before_queueing(self):
        job = ["--", sys.executable, "-c", "print('S9-' + 'RAN' * 2)"]
        self.env.pop("IDLE_LOCK_PRIVATE_ROOT", None)
        r = self.hold_cli(*job)
        self.assertEqual(r.returncode, 3, "a hold on a private runs root was queued: exit %s; %s"
                         % (r.returncode, r.stdout[-1200:] + r.stderr[-600:]))
        self.assertEqual(len(refusing_lines(r)), 1, r.stdout[-1500:])
        self.assertIn("shared queue", r.stdout)
        self.assertNotIn("S9-RANRAN", r.stdout)                 # rejects: the job ran on its private slot
        self.assertFalse((self.root / L.QUEUE_LOG).exists(), "a refused private-root hold left a ticket")
        self.assertFalse(self.lock.exists())
        self.assertEqual(list(self.root.glob("*SLOT*")), [], "a refused private-root hold left a slot")
        self.env["IDLE_LOCK_PRIVATE_ROOT"] = "1"                # a test of the tool itself still may
        r = self.hold_cli(*job)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-600:])
        self.assertIn("S9-RANRAN", r.stdout)

    def test_s9_sabotage_any_root_accepted_turns_s9_red(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
            bad = sabotaged(SOURCE, S9_LINE, S9_BAD, d)
            case = "test_s9_a_private_runs_root_is_refused_before_queueing"
            t = type("SharedQueueOnS9", (SharedQueue,), {"M": load(bad), "SRC": bad})(case)
            t.setUp()
            try:
                with self.assertRaises(AssertionError) as cm:
                    getattr(t, case)()
            finally:
                t.tearDown()
        self.assertIn("a hold on a private runs root was queued", str(cm.exception))


class _Home(unittest.TestCase):
    """A scratch lock home per test (settings, runs root, leases), also given to the children the test starts."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.home = Path(self.d.name) / "home"
        self.root = self.home / "runs"
        self.root.mkdir(parents=True)
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", IDLE_LOCK_PRIVATE_HOME=str(self.home),
                        DBH_RUNLOG_DIR=str(Path(self.d.name) / "runlog"))
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            p.kill()
            p.wait()
        self.d.cleanup()

    def sleeper(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.procs.append(p)
        return p

    def run_cli(self, *argv, isolated=False):
        return subprocess.run(cli(SOURCE, *argv, isolated=isolated), env=self.env, capture_output=True,
                              text=True, timeout=120)


class Settings(_Home):
    """M1-M6: the heavy programs and exempt paths come from settings.json in the lock's home, and nowhere else."""

    def settings(self, text):
        (self.home / "settings.json").write_text(text, encoding="utf-8")

    def test_m1_no_file_means_no_heavy_programs_and_no_error(self):
        self.assertEqual(L.read_settings(self.home), ({"heavy_programs": [], "exempt": []}, None))
        none = L.Programs(())
        self.assertFalse(none.is_heavy("viewprobe") or none.named_in("tail viewprobe.log"))
        counted, noted = L.blocking(snap({"name": "viewprobe.exe", "pid": 20, "cmd": "viewprobe.exe"})["processes"],
                                    5, (), "heavy", (), programs=none)
        self.assertEqual((counted, noted), ([], []))

    def test_m2_patterns_match_a_whole_name_without_case_and_a_word_in_a_command_line(self):
        self.settings(json.dumps({"heavy_programs": [r"\w+probe", "conflictdiff"], "exempt": ["D:\\x\\a.exe"]}))
        got, err = L.read_settings(self.home)
        self.assertIsNone(err)
        self.assertEqual(got["exempt"], ["D:\\x\\a.exe"])
        p = L.Programs(got["heavy_programs"])
        self.assertTrue(p.is_heavy("ViewProbe") and p.is_heavy("conflictdiff"))
        self.assertFalse(p.is_heavy("viewprobe-helper") or p.is_heavy("probe") or p.is_heavy("notepad"))
        self.assertTrue(p.named_in("grep -c proofprobe log.txt") and p.named_in("tail -f viewprobe.exe.log"))
        self.assertFalse(p.named_in("python holdlock_grid.py --check-only"))

    def test_m3_an_unusable_file_is_one_sentence_and_no_settings(self):
        for text, said in (("{not json", "are not usable"), ("[1, 2]", "not a JSON object"),
                           ('{"heavy_programs": "viewprobe"}', "`heavy_programs` is not a list"),
                           ('{"exempt": [""]}', "`exempt` is not a list of non-empty strings"),
                           ('{"heavy_programs": ["(unclosed"]}', "are not usable")):
            self.settings(text)
            got, err = L.read_settings(self.home)
            self.assertIsNone(got, text)
            self.assertIn(said, err, text)
            self.assertIn("settings.json", err)

    def test_m4_unusable_settings_refuse_a_hold_before_it_queues_and_are_a_reason_in_status(self):
        self.settings("{not json")
        lock = self.root / "t" / "HEAVY-LOCK-m4"
        lock.parent.mkdir()
        r = self.run_cli("hold", "--lock", str(lock), "--purpose", "m4", "--max-min", "1", "--wait-timeout-min", "1",
                         "--no-wait", "--", sys.executable, "-c", "print('M4-RAN')")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("refusing: the lock settings", r.stdout)
        self.assertNotIn("M4-RAN", r.stdout)
        self.assertEqual([p.name for p in self.root.iterdir() if p.is_file()], [], "a refused hold left a ticket or slot")
        s = self.run_cli("status", "--class", "small", "--min-free-gb", "0")
        self.assertEqual(s.returncode, 1, s.stdout + s.stderr)
        self.assertTrue(any("the lock settings" in x for x in json.loads(s.stdout)["reasons"]))

    def test_m5_the_exempt_default_comes_from_the_settings(self):
        self.settings(json.dumps({"exempt": ["D:\\Tools\\MO2\\ModOrganizer.exe"]}))
        code = LOADER % (str(REAL), str(SOURCE), str(REAL)) + "; print(list(m.DEFAULT_EXEMPT)); print(m.RUNS_ROOT)"
        r = subprocess.run([sys.executable, "-c", code], env=self.env, capture_output=True, text=True, timeout=60)
        out = r.stdout.splitlines()
        self.assertEqual(out[0], repr(["D:\\Tools\\MO2\\ModOrganizer.exe"]), r.stdout + r.stderr)
        self.assertEqual(Path(out[1]), self.root)

    def test_m6_the_home_is_per_user_and_not_read_from_the_harness_configuration(self):
        env = {"LOCALAPPDATA": "C:\\Users\\u\\AppData\\Local", "DBH_CONFIG": "D:\\elsewhere\\machine.json",
               "XDG_STATE_HOME": "/state"}
        home = L.lock_home(env)
        if os.name == "nt":
            self.assertEqual(home, Path("C:\\Users\\u\\AppData\\Local") / "dbharness" / "machine-lock")
        else:
            self.assertEqual(home, Path("/state") / "dbharness" / "machine-lock")
        self.assertEqual(L.lock_home(dict(env, IDLE_LOCK_PRIVATE_HOME=str(self.home))), self.home)


class LockRefs(_Home):
    """R1-R3: a lock file outside the runs root is found by every check through its reference."""

    def test_r1_a_stale_lock_outside_the_root_is_a_wait_reason_until_it_is_deleted(self):
        outside = Path(self.d.name) / "elsewhere" / "deep" / "er" / "HEAVY-LOCK-r1"
        outside.parent.mkdir(parents=True)
        outside.write_text(json.dumps({"pid": DEAD_PID, "purpose": "r1", "class": "heavy"}), encoding="utf-8")
        self.assertTrue(L.check(opts(self.root, klass="heavy"), snap=snap())["idle"], "found with no reference")
        L.write_lockref(self.root, outside)
        r = L.check(opts(self.root, klass="heavy"), snap=snap())
        self.assertFalse(r["idle"])
        self.assertIn("STALE lock", r["reasons"][0])
        self.assertTrue(L.check(opts(self.root, klass="game"), snap=snap())["idle"], "a game check counted a heavy lock")
        outside.unlink()
        self.assertTrue(L.check(opts(self.root, klass="heavy"), snap=snap())["idle"])
        self.assertEqual(list(self.root.glob(L.LOCKREF_PREFIX + "*")), [], "the reference outlived its lock")

    def test_r2_a_hold_leaves_its_reference_only_while_it_holds(self):
        outside = Path(self.d.name) / "elsewhere" / "SMALL-LOCK-r2"
        outside.parent.mkdir()
        seen = Path(self.d.name) / "seen.txt"
        job = ("import glob, os, sys; open(sys.argv[2], 'w').write(str(len(glob.glob(os.path.join(sys.argv[1], "
               "'LOCKREF-*')))))")
        r = self.run_cli("hold", "--lock", str(outside), "--purpose", "r2", "--max-min", "1", "--wait-timeout-min", "1",
                         "--no-wait", "--", sys.executable, "-c", job, str(self.root), str(seen), isolated=True)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-600:])
        self.assertEqual(seen.read_text(), "1", "no reference existed while the lock was held")
        self.assertEqual(list(self.root.glob(L.LOCKREF_PREFIX + "*")), [])
        self.assertFalse(outside.exists())

    def test_r3_a_lock_under_the_root_is_listed_once_even_with_a_reference(self):
        inside = self.root / "run" / "GAME-LOCK-r3"
        inside.parent.mkdir()
        inside.write_text(json.dumps({"pid": os.getpid(), "purpose": "r3"}), encoding="utf-8")
        L.write_lockref(self.root, inside)
        self.assertEqual(len(L.find_locks(self.root)), 1)


class Leases(_Home):
    """I1-I8: one user of a Mod Organizer instance at a time, kept by the processes that use it."""

    INST = "X:\\Instance"

    def test_i1_a_second_taker_is_refused_while_an_owner_runs_and_names_it(self):
        a, b = self.sleeper(), self.sleeper()
        tok, why = L.take_lease(self.INST, "driver A", a.pid, self.home)
        self.assertTrue(tok and why is None)
        tok2, why2 = L.take_lease("x:/instance/", "driver B", b.pid, self.home)     # the same folder, spelled otherwise
        self.assertIsNone(tok2)
        self.assertIn("is leased for driver A", why2)
        self.assertIn("running pid %d" % a.pid, why2)
        self.assertEqual(L.release_lease(self.INST, tok, a.pid, self.home), "released")
        tok3, why3 = L.take_lease(self.INST, "driver B", b.pid, self.home)
        self.assertTrue(tok3 and why3 is None and tok3 != tok)

    def test_i2_another_instance_is_not_affected(self):
        a, b = self.sleeper(), self.sleeper()
        self.assertIsNone(L.take_lease(self.INST, "A", a.pid, self.home)[1])
        self.assertIsNone(L.take_lease("X:\\Other Instance", "B", b.pid, self.home)[1])
        self.assertEqual(len(L.leases(self.home)), 2)

    def test_i3_the_same_owner_taking_again_gets_its_own_token(self):
        a = self.sleeper()
        tok, _ = L.take_lease(self.INST, "A", a.pid, self.home)
        self.assertEqual(L.take_lease(self.INST, "A again", a.pid, self.home), (tok, None))

    def test_i4_a_lease_whose_owners_are_gone_is_reclaimed_not_refused(self):
        a, b = self.sleeper(), self.sleeper()
        tok, _ = L.take_lease(self.INST, "A", a.pid, self.home)
        a.kill()
        a.wait()
        self.assertEqual([x["live"] for x in L.leases(self.home)], [False])
        tok2, why = L.take_lease(self.INST, "B", b.pid, self.home)
        self.assertTrue(tok2 and why is None and tok2 != tok)
        self.assertEqual(L.release_lease(self.INST, tok, a.pid, self.home), "not-ours")   # A's old token frees nothing
        self.assertEqual([x["live"] for x in L.leases(self.home)], [True])

    def test_i5_an_added_owner_keeps_the_lease_after_the_taker_lets_go(self):
        driver, mo2 = self.sleeper(), self.sleeper()
        tok, _ = L.take_lease(self.INST, "A", driver.pid, self.home)
        self.assertTrue(L.lease_add_owner(self.INST, tok, mo2.pid, self.home))
        self.assertFalse(L.lease_add_owner(self.INST, "not-the-token", mo2.pid, self.home))
        self.assertFalse(L.lease_add_owner(self.INST, tok, DEAD_PID, self.home))
        self.assertEqual(L.release_lease(self.INST, tok, driver.pid, self.home), "kept")
        self.assertIsNone(L.take_lease(self.INST, "B", self.sleeper().pid, self.home)[0])
        mo2.kill()
        mo2.wait()
        self.assertTrue(L.take_lease(self.INST, "B", self.sleeper().pid, self.home)[0])

    def test_i6_drop_owner_gives_up_every_lease_of_one_process_and_no_other(self):
        a, b = self.sleeper(), self.sleeper()
        L.take_lease(self.INST, "A", a.pid, self.home)
        L.take_lease("X:\\Second", "A", a.pid, self.home)
        L.take_lease("X:\\Third", "B", b.pid, self.home)
        got = L.drop_owner(a.pid, self.home)
        self.assertEqual(sorted((g["instance"], g["result"]) for g in got),
                         [(self.INST, "released"), ("X:\\Second", "released")])
        self.assertEqual([x["instance"] for x in L.leases(self.home)], ["X:\\Third"])

    def test_i7_the_command_line_takes_lists_and_releases_and_needs_a_lasting_owner(self):
        a = self.sleeper()
        r = self.run_cli("lease", "take", "--instance", self.INST, "--purpose", "cli")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("needs --purpose TEXT and --owner-pid PID", r.stdout)
        r = self.run_cli("lease", "take", "--instance", self.INST, "--purpose", "cli", "--owner-pid", str(a.pid))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tok = json.loads(r.stdout)["token"]
        r2 = self.run_cli("lease", "take", "--instance", self.INST, "--purpose", "other",
                          "--owner-pid", str(self.sleeper().pid))
        self.assertEqual(r2.returncode, 3, r2.stdout)
        self.assertIn("is leased for cli", r2.stdout)
        rows = json.loads(self.run_cli("lease", "status", "--instance", self.INST).stdout)
        self.assertEqual([(x["purpose"], x["live"]) for x in rows], [("cli", True)])
        st = json.loads(self.run_cli("status", "--class", "small", "--min-free-gb", "0").stdout)
        self.assertEqual([x["instance"] for x in st["instanceLeases"]], [self.INST])
        r3 = self.run_cli("lease", "release", "--instance", self.INST, "--token", tok, "--owner-pid", str(a.pid))
        self.assertEqual((r3.returncode, json.loads(r3.stdout)), (0, {"result": "released"}))
        self.assertEqual(json.loads(self.run_cli("lease", "status").stdout), [])

    def test_i8_sabotage_a_take_that_ignores_running_owners_gives_one_instance_to_two(self):
        """The arm that shows i1 can fail: with every owner called gone, the second taker gets the instance."""
        a, b = self.sleeper(), self.sleeper()
        L.take_lease(self.INST, "A", a.pid, self.home)
        from unittest import mock
        with mock.patch.object(L, "_live_owners", lambda c: []):
            tok2, why2 = L.take_lease(self.INST, "B", b.pid, self.home)
        self.assertTrue(tok2 and why2 is None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
