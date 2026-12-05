"""Where the run log keeps its runs, and how the store stays bounded.

Placement: %LOCALAPPDATA%/dbharness/runs by default, DBH_RUNLOG_DIR, or DBH_DATA_DIR/runs. Each placement case runs a
writer in a child process whose LOCALAPPDATA is a planted folder, so no case touches a real store.

The writer's share of the bound: no lock file per event stream, a history append that waits for the lock and is never
made without it, the 16 KiB history line cap. (Cases 6 to 9 came with runlog.py on 2026-12-04.)

The store's upkeep (added here, 2026-12-04): old event files go, a snapshot left by a dead writer is closed into the
history, a history over its limit keeps its newest lines, and it runs at most once a day unless forced.

    python -m unittest test_runlog_store
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runlog                                                    # noqa: E402

RUN_VARS = ("DBH_RUNLOG_DIR", "DBH_DATA_DIR", "DBH_SESSION_ID")

WRITER = r'''
import sys
sys.path.insert(0, sys.argv[1])
import runlog
with runlog.Run(sys.argv[2], stage_source="counted") as run:
    run.stage("work", total=2)
    run.advance(2)
'''

HOLDER = r'''
import ctypes, sys, time
k = ctypes.windll.kernel32
k.CreateFileW.restype = ctypes.c_void_p
h = k.CreateFileW(sys.argv[1], 0xC0000000, 0, None, 4, 0x80, None)   # read+write, no sharing
if h in (None, ctypes.c_void_p(-1).value):
    sys.exit("could not hold " + sys.argv[1])
print("held", flush=True)
time.sleep(float(sys.argv[2]))
k.CloseHandle(ctypes.c_void_p(h))
'''

BIG = r'''
import sys
sys.path.insert(0, sys.argv[1])
import runlog
with runlog.Run("bigline") as run:
    run.note("n" * 20000)
'''

SHORTWAIT = r'''
import sys
sys.path.insert(0, sys.argv[1])
import runlog
runlog.LOCK_WAIT_S = 0.5
with runlog.Run("shortwait") as run:
    pass
print(run.run_id)
'''


def lines(f):
    return sum(1 for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()) if f.is_file() else 0


def rows(f):
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.is_file() else []


class _Store(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.tmp = Path(self.d.name)
        self.local = self.tmp / "LocalAppData"
        self.local.mkdir()

    def tearDown(self):
        self.d.cleanup()

    def env(self, **more):
        e = {k: v for k, v in os.environ.items() if k not in RUN_VARS}
        e["LOCALAPPDATA"] = str(self.local)
        e.update(more)
        return e

    def child(self, code, *argv, **env):
        return subprocess.run([sys.executable, "-c", code, str(HERE)] + list(argv), env=self.env(**env),
                              capture_output=True, text=True, timeout=60)


class Placement(_Store):
    @unittest.skipUnless(os.name == "nt", "the default store is under %LOCALAPPDATA% on Windows")
    def test_1_default_store_is_the_users_own_dbharness_folder(self):
        r = self.child(WRITER, "default")
        ours = self.local / "dbharness" / "runs"
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(lines(ours / "history.jsonl"), 1)
        self.assertEqual([p.name for p in self.local.iterdir()], ["dbharness"])
        self.assertNotIn("[dbharness run log]", r.stderr)

    def test_2_runlog_dir_names_the_store_itself(self):
        chosen = self.tmp / "chosen"
        r = self.child(WRITER, "chosen", DBH_RUNLOG_DIR=str(chosen))
        self.assertEqual((r.returncode, lines(chosen / "history.jsonl")), (0, 1), r.stderr)
        self.assertFalse((self.local / "dbharness").exists())

    def test_3_data_dir_holds_a_runs_folder_and_the_session_id_is_stamped(self):
        data = self.tmp / "data"
        r = self.child(WRITER, "data", DBH_DATA_DIR=str(data), DBH_SESSION_ID="s-1")
        got = rows(data / "runs" / "history.jsonl")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x.get("sessionId") for x in got], ["s-1"])

    def test_4_a_store_that_cannot_be_made_is_said_once_and_the_work_still_runs(self):
        blocked = self.tmp / "blocked"
        blocked.write_text("a file where the store should be", encoding="utf-8")
        r = self.child(WRITER, "blocked", DBH_RUNLOG_DIR=str(blocked))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr.count("(the operation itself is unaffected)"), 1, r.stderr)


class WriterBound(_Store):
    def setUp(self):
        super().setUp()
        self.store = self.tmp / "bound"

    def test_6_an_event_stream_takes_no_lock_file(self):
        r = self.child(WRITER, "eventlock", DBH_RUNLOG_DIR=str(self.store))
        self.assertEqual((r.returncode, lines(self.store / "history.jsonl")), (0, 1), r.stderr)
        self.assertEqual(list((self.store / "events").glob("*.lock")), [])

    @unittest.skipUnless(os.name == "nt", "holds the lock file with no sharing")
    def test_7_a_history_append_waits_for_a_held_lock_and_is_then_made(self):
        self.child(WRITER, "first", DBH_RUNLOG_DIR=str(self.store))
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(self.store / "history.jsonl.lock"), "2.0"],
                                  stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            t0 = time.monotonic()
            r = self.child(WRITER, "lockwait", DBH_RUNLOG_DIR=str(self.store))
            waited = time.monotonic() - t0
        finally:
            holder.wait(timeout=30)
            holder.stdout.close()
        self.assertEqual((r.returncode, lines(self.store / "history.jsonl")), (0, 2), r.stderr)
        self.assertNotIn("[dbharness run log]", r.stderr)
        self.assertGreaterEqual(waited, 1.5)

    def test_8_a_record_past_16_kib_is_cut_to_fit_and_still_reaches_the_history(self):
        r = self.child(BIG, DBH_RUNLOG_DIR=str(self.store))
        big = [x for x in rows(self.store / "history.jsonl") if x.get("op") == "bigline"]
        self.assertEqual((r.returncode, len(big)), (0, 1), r.stderr)
        self.assertTrue(all(len(t) <= 300 for t in big[0].get("notes", [])))
        self.assertNotIn("[dbharness run log]", r.stderr)

    @unittest.skipUnless(os.name == "nt", "holds the lock file with no sharing")
    def test_9_an_append_that_cannot_take_the_lock_keeps_the_record_and_upkeep_adds_it_later(self):
        self.child(WRITER, "first", DBH_RUNLOG_DIR=str(self.store))
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(self.store / "history.jsonl.lock"), "3.0"],
                                  stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            r = self.child(SHORTWAIT, DBH_RUNLOG_DIR=str(self.store))
        finally:
            holder.wait(timeout=30)
            holder.stdout.close()
        rid = (r.stdout.strip().splitlines() or [""])[-1]
        snap = self.store / "active" / (rid + ".json")
        self.assertEqual((r.returncode, lines(self.store / "history.jsonl")), (0, 1), r.stderr)
        self.assertEqual(json.loads(snap.read_text(encoding="utf-8")).get("status"), "Completed")
        self.assertIn("the store's upkeep adds it to the history later", r.stderr)
        # the writer is gone and the snapshot is a day old: upkeep moves it into the history unchanged
        got = runlog.upkeep(self.store, force=True, now=time.time() + runlog.ORPHAN_AGE_S + 60)
        self.assertEqual((got["ran"], got["orphansClosed"]), (True, 1), got)
        self.assertFalse(snap.exists())
        last = rows(self.store / "history.jsonl")[-1]
        self.assertEqual((last["runId"], last["status"], last["outcome"]), (rid, "Completed", "Ok"))


class Upkeep(_Store):
    def setUp(self):
        super().setUp()
        self.store = self.tmp / "store"
        for sub in ("events", "active"):
            (self.store / sub).mkdir(parents=True)
        self.now = time.time()

    def snapshot(self, run_id, pid, status="Running"):
        rec = {"schemaVersion": 1, "runId": run_id, "op": "x", "status": status, "outcome": "Unknown", "pid": pid,
               "startedUtc": "2026-01-01T00:00:00Z", "notes": [], "stages": [], "artifacts": []}
        p = self.store / "active" / (run_id + ".json")
        p.write_text(json.dumps(rec), encoding="utf-8")
        return p

    def test_u1_a_dead_writers_snapshot_is_closed_as_interrupted_and_a_live_writers_is_left(self):
        dead, live = self.snapshot("dead-1", 999999991), self.snapshot("live-1", os.getpid())
        later = self.now + runlog.ORPHAN_AGE_S + 60
        got = runlog.upkeep(self.store, force=True, now=later,
                            writer_running=lambda pid, started: pid == os.getpid())
        self.assertEqual((got["ran"], got["orphansClosed"]), (True, 1), got)
        self.assertFalse(dead.exists())
        self.assertTrue(live.exists())
        hist = rows(self.store / "history.jsonl")
        self.assertEqual([(x["runId"], x["status"], x["outcome"]) for x in hist], [("dead-1", "Interrupted", "Unknown")])
        self.assertIn("ended without finishing it", hist[0]["error"])

    def test_u2_a_fresh_snapshot_is_never_closed_whatever_its_writer(self):
        fresh = self.snapshot("fresh-1", 999999991)
        got = runlog.upkeep(self.store, force=True, now=self.now + 60)
        self.assertEqual(got["orphansClosed"], 0, got)
        self.assertTrue(fresh.exists())

    def test_u3_old_event_files_go_unless_their_run_still_has_a_snapshot(self):
        old, kept, new = (self.store / "events" / n for n in ("old-1.jsonl", "live-1.jsonl", "new-1.jsonl"))
        for p in (old, kept, new):
            p.write_text('{"kind":"start"}\n', encoding="utf-8")
        self.snapshot("live-1", os.getpid())
        long_ago = self.now - (runlog.EVENT_KEEP_DAYS + 1) * 86400
        for p in (old, kept):
            os.utime(p, (long_ago, long_ago))
        got = runlog.upkeep(self.store, force=True, now=self.now)
        self.assertEqual(got["eventsRemoved"], 1, got)
        self.assertEqual(sorted(p.name for p in (self.store / "events").iterdir()), ["live-1.jsonl", "new-1.jsonl"])

    def test_u4_a_history_over_its_limit_keeps_its_newest_lines(self):
        hist = self.store / "history.jsonl"
        line = json.dumps({"runId": "r", "pad": "p" * 900})
        with open(hist, "w", encoding="utf-8", newline="\n") as fh:
            for i in range(40):
                fh.write(line.replace('"r"', '"r%02d"' % i) + "\n")
        size = hist.stat().st_size
        old_limit, runlog.HISTORY_MAX_BYTES = runlog.HISTORY_MAX_BYTES, size - 1
        try:
            got = runlog.upkeep(self.store, force=True, now=self.now)
        finally:
            runlog.HISTORY_MAX_BYTES = old_limit
        left = rows(hist)
        self.assertEqual(got["historyDropped"], 40 - len(left), got)
        self.assertTrue(0 < len(left) < 40)
        self.assertLessEqual(hist.stat().st_size, (size - 1) // 2)
        self.assertEqual(left[-1]["runId"], "r39")                    # the newest line is the last kept
        self.assertEqual([x["runId"] for x in left], ["r%02d" % i for i in range(40 - len(left), 40)])

    def test_u5_it_runs_at_most_once_a_day_unless_forced(self):
        first = runlog.upkeep(self.store, now=self.now)
        again = runlog.upkeep(self.store, now=self.now + 3600)
        next_day = runlog.upkeep(self.store, now=time.time() + runlog.UPKEEP_INTERVAL_S + 60)
        self.assertEqual((first["ran"], again["ran"], next_day["ran"]), (True, False, True), (first, again, next_day))
        self.assertIn("within the last day", again["why"])

    def test_u6_a_store_that_is_not_there_is_reported_not_raised(self):
        got = runlog.upkeep(self.tmp / "nowhere", force=True)
        self.assertEqual((got["ran"], got["why"]), (False, "the store does not exist yet"))

    def test_u7_sabotage_an_upkeep_that_trusts_any_pid_closes_a_live_run(self):
        """The arm that shows u1's live-writer half can fail: with every writer called gone, the live one is closed."""
        live = self.snapshot("live-1", os.getpid())
        got = runlog.upkeep(self.store, force=True, now=self.now + runlog.ORPHAN_AGE_S + 60,
                            writer_running=lambda pid, started: False)
        self.assertEqual(got["orphansClosed"], 1)
        self.assertFalse(live.exists())


class WriterRunning(unittest.TestCase):
    def test_this_process_is_running_and_a_number_never_used_is_not(self):
        self.assertTrue(runlog._writer_running(os.getpid(), time.time()))
        self.assertFalse(runlog._writer_running(999999991, None))
        self.assertFalse(runlog._writer_running(None, None))

    @unittest.skipUnless(os.name == "nt", "process creation time is read on Windows")
    def test_a_pid_whose_process_began_after_the_run_is_another_process(self):
        self.assertFalse(runlog._writer_running(os.getpid(), time.time() - 30 * 86400))


if __name__ == "__main__":
    unittest.main(verbosity=2)
