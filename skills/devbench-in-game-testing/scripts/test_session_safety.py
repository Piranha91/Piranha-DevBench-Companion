"""Offline lifecycle, world state and evidence regressions. No live application access."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import dbharness as db


GAME = dict(pid=73, parent=12, exe="SkyrimSE.exe", created=100)
LAUNCHER = dict(pid=12, parent=1, exe="ModOrganizer.exe", created=50)
HEALTH = dict(ok=True, pid=73, exe="SkyrimSE.exe", vr=False, lastLifecycle="dataLoaded")
MENU = {"cell": None, "blockedBy": [{"name": "Main Menu"}]}
TARGET = {"cell": {"editorId": "Target", "formId": "0x1"}}
OLD = {"cell": {"editorId": "Old", "formId": "0x2"}}
BUSY = {"_httpError": 504, "error": "queued task abandoned (main thread busy)"}


class Fixture(unittest.TestCase):
    def mock(self, obj, name, *args, **kw):
        p = patch.object(obj, name, *args, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        self.mock(db, "_cfg", dict(db._cfg, runtime="se"))
        self.mock(db, "_RUNLOG", None)
        self.mock(db, "_session", {})
        self.mock(db, "shot", return_value={})
        self.post = self.mock(db, "post", return_value={"queued": True})
        self.health = self.mock(db, "health", return_value=HEALTH)
        self.mock(db, "release_instance", return_value=[])


class TestSessionSafety(Fixture):
    def test_no_identity_no_quit_no_kill(self):
        with patch.object(db, "_process_identity") as inspect:
            with self.assertRaises(db.HarnessError):
                db.teardown()
            inspect.assert_not_called()
        self.health.assert_not_called()
        self.post.assert_not_called()

    def test_launch_binds_through_loader_and_rejects_unrelated_endpoint(self):
        db._session.update(launcher=LAUNCHER)
        loader = dict(pid=23, parent=12, exe="loader.exe", created=65)
        game = dict(GAME, parent=23)
        table = {12: LAUNCHER, 23: loader, 73: game}
        self.mock(db, "_process_identity", side_effect=table.get)
        for replacement in (None, dict(loader, created=120), dict(loader, parent=55)):
            table[23] = replacement
            with self.assertRaises(db.HarnessError):
                db.wait_ready()
            self.assertNotIn("game", db._session)
        table[23] = loader
        self.assertEqual(db.wait_ready()["pid"], game["pid"])
        self.assertEqual(db._session["game"], game)
        self.health.return_value = dict(HEALTH, pid=99)
        with self.assertRaises(db.HarnessError):
            db.teardown()
        self.post.assert_not_called()

    def test_only_a_proved_loader_lifetime_can_bridge_a_missing_parent(self):
        game = dict(GAME, parent=23)
        loader = dict(pid=23, parent=12, exe="skse64_loader.exe", created=65, exited=105)
        table = {12: LAUNCHER, 73: game}
        self.mock(db, "_process_identity", side_effect=table.get)
        evidence = {}
        db._session.update(launcher=LAUNCHER, loader_watch=evidence)
        for changed in (dict(exited=99), dict(exited=100), dict(created=101), dict(created=49),
                        dict(parent=11), dict(pid=24), dict(exe="other.exe")):
            evidence["loader"] = dict(loader, **changed)
            with self.subTest(changed=changed), self.assertRaisesRegex(db.HarnessError, "cannot link"):
                db._bind_endpoint(HEALTH)
        evidence["loader"] = loader
        table[23] = dict(loader, created=110)
        with self.assertRaisesRegex(db.HarnessError, "cannot link"):
            db._bind_endpoint(HEALTH)
        del table[23]
        table[12] = dict(LAUNCHER, created=45)
        with self.assertRaisesRegex(db.HarnessError, "cannot link"):
            db._bind_endpoint(HEALTH)
        table[12] = LAUNCHER
        self.assertEqual(db.wait_ready()["pid"], game["pid"])
        self.assertEqual(db._session["game"], game)

    @unittest.skipUnless(os.name == "nt", "real Windows process handles")
    def test_short_lived_child_observed_until_exit_on_one_handle(self):
        launcher = db._process_identity(os.getpid())
        evidence = {}
        db._session.update(launcher=launcher, loader_watch=evidence)
        with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as proc:
            try:
                child = db._process_identity(proc.pid)
                self.mock(db, "_SKSE_LOADERS", {child["exe"].casefold()})
                self.assertIn(proc.pid, db._loader_pids(os.getpid()))
                # Release the stand-in only once its handle is open.
                identity = db._process_identity

                def inspect(pid, *, observe=None):
                    if observe is None:
                        return identity(pid)

                    def release(k, h, row):
                        proc.stdin.write(b"\n")
                        proc.stdin.flush()
                        observe(k, h, row)

                    return identity(pid, observe=release)

                self.mock(db, "_loader_pids", return_value=[proc.pid])
                self.mock(db, "_process_identity", side_effect=inspect)
                db._watch_loader(launcher, evidence, timeout=5)
                self.assertEqual(proc.wait(timeout=2), 0)
                lifetime = evidence["loader"].copy()
                self.assertGreater(lifetime.pop("exited"), child["created"])
                self.assertEqual(lifetime, child)
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_recorded_exit_ends_boot_and_cell_waits_without_another_request(self):
        db._session.update(game=GAME)
        self.mock(db, "_process_identity", return_value=None)
        with self.assertRaisesRegex(db.HarnessError, "exited"):
            db.wait_ready()
        with self.assertRaisesRegex(db.HarnessError, "exited"):
            db.wait_loaded()
        self.assertTrue(db.teardown()["exited"])
        self.health.assert_not_called()
        self.post.assert_not_called()

    def test_unapproved_pid_and_reuse_refused(self):
        identity = self.mock(db, "_process_identity", return_value=GAME)
        with self.assertRaises(db.HarnessError):
            db.attach_game(99)
        self.assertEqual(db.attach_game(73), GAME)
        identity.return_value = dict(GAME, created=200)
        with self.assertRaisesRegex(db.HarnessError, "reused"):
            db.teardown()
        self.post.assert_not_called()

    def test_forced_shutdown_ignores_second_process_and_checks_handle(self):
        table = {73: GAME, 99: dict(GAME, pid=99)}

        def identity(pid, *, terminate=None):
            if terminate:
                self.assertEqual(terminate, GAME)
                return table.pop(pid)
            return table.get(pid)

        self.mock(db, "_process_identity", side_effect=identity)
        self.mock(db, "_game_pids", return_value=["73", "99"])
        db.attach_game(73)
        self.assertTrue(db.teardown(clean_wait=0)["forced"])
        self.assertEqual(list(table), [99])
        self.assertEqual(self.post.call_args.args[1]["command"], "qqq")
        db.release_instance.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "real Windows process handles")
    def test_same_handle_checks_with_a_disposable_python_child(self):
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(45)"]) as proc:
            try:
                child = db._process_identity(proc.pid)
                self.assertEqual(child["parent"], os.getpid())
                self.assertTrue(db._descendant(child, db._process_identity(os.getpid())))
                with self.assertRaises(db.HarnessError):
                    db._process_identity(proc.pid, terminate=dict(child, created=0))
                self.assertIsNone(proc.poll())
                db._process_identity(proc.pid, terminate=child)
                self.assertEqual(proc.wait(timeout=5), 1)
                self.assertIsNone(db._process_identity(proc.pid))
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_each_logging_failure_leaves_cleanup_and_refusals_intact(self):
        lease = {"instance": "fixture", "token": "example"}
        self.mock(db, "_runlog_state", {})
        self.mock(db, "_process_identity", return_value=GAME)
        for name in ("Run", "stage", "liveness", "note", "tally", "complete", "refuse", "fail",
                     "__enter__", "__exit__"):
            with self.subTest(name=name):
                db._runlog_state.clear()
                adapter = Mock()
                if name == "Run":
                    adapter.Run.side_effect = OSError()
                elif name.startswith("__"):
                    setattr(adapter.Run.return_value, name, Mock(side_effect=OSError()))
                else:
                    getattr(adapter.Run.return_value, name).side_effect = OSError()
                db._RUNLOG = adapter
                db._session.update(game=GAME, lease=lease)
                db._process_identity.return_value = GAME
                self.post.side_effect = lambda *a, **kw: setattr(db._process_identity, "return_value", None)
                self.assertTrue(db.teardown()["exited"])
                db.release_instance.assert_called_once_with(lease)
                db.release_instance.reset_mock()
                self.post.assert_called_once()
                self.post.reset_mock()
                with db._SafeRun(adapter, "selftest"):
                    pass
                with db._op("test") as op:
                    op.alive(every=0)
                for exc in (ValueError, db.HarnessError):
                    with self.assertRaisesRegex(exc, "original"):
                        with db._op("test"):
                            raise exc("original")
                self.assertIn("last_error", db.runlog_status())

    def test_no_access_to_unowned_obs_or_other_active_output(self):
        self.mock(db, "_video", dict(db._video, proc=None, ws=None, recording_ws=None))
        self.mock(db, "_pids_of", return_value=[11, 12])
        self.mock(db, "_ws_settings", return_value=(1234, None, True, "fixture"))
        self.mock(db, "_load_config_once")
        connect = self.mock(db, "obs_connect")
        close = self.mock(db, "_post_close")
        stop = self.mock(db, "video_stop")
        for fn in (db.obs_launch, db.obs_close):
            with self.assertRaises(db.HarnessError):
                fn()
        connect.assert_not_called()
        proc, ws = Mock(pid=11), Mock()
        proc.poll.return_value = None
        db._video.update(proc=proc, ws=ws)
        with self.assertRaises(db.HarnessError):
            db.obs_close()
        ws.request.assert_not_called()
        self.mock(db, "_owned_obs", return_value=proc)
        for stream in (False, True):
            ws.request.side_effect = lambda name: {"outputActive": stream or name == "GetRecordStatus"}
            with self.assertRaises(db.HarnessError):
                db.obs_close()
        stop.assert_not_called()
        close.assert_not_called()

    def test_websocket_must_belong_to_the_owned_process(self):
        proc, ws = Mock(pid=11), Mock()
        proc.poll.return_value = None
        ws.sock.getpeername.return_value = ("127.0.0.1", 4000)
        ws.sock.getsockname.return_value = ("127.0.0.1", 5000)
        self.mock(db, "_video", dict(db._video, proc=proc, ws=ws))
        self.mock(db, "_pids_of", return_value=[11])
        row = "TCP 127.0.0.1:4000 127.0.0.1:5000 ESTABLISHED "
        netstat = self.mock(db.subprocess, "run", return_value=Mock(stdout=row + "12"))
        with self.assertRaises(db.HarnessError):
            db._owned_obs(ws)
        netstat.return_value.stdout = row + "11"
        self.assertIs(db._owned_obs(ws), proc)
        proc.poll.return_value = 0
        with self.assertRaises(db.HarnessError):
            db._owned_obs(ws)

    def test_owned_obs_only_closes_after_checked_recording_stops(self):
        proc, ws = Mock(pid=11), Mock()
        proc.poll.return_value = None
        self.mock(db, "_video", dict(db._video, proc=proc, ws=ws, recording_ws=ws, orig=None))
        self.mock(db, "_owned_obs", return_value=proc)
        self.mock(db, "_pids_of", return_value=[])
        self.mock(db, "_obs_active", side_effect=[True, False])
        self.mock(db, "_obs_state_clear")
        self.mock(db, "_new_crash_logs", return_value=([], []))
        self.mock(db, "_obs_user_state", return_value={})
        self.mock(db.time, "sleep")
        events = []
        self.mock(db, "video_stop", side_effect=lambda: events.append("stop"))
        ws.close.side_effect = lambda: events.append("disconnect")
        self.mock(db, "_post_close", side_effect=lambda pid: events.append(("close", pid)))
        proc.wait.side_effect = lambda timeout: events.append("wait")
        db.obs_close()
        self.assertEqual(events, ["stop", "disconnect", ("close", 11), "wait"])
        self.assertIsNone(db._video["ws"])

    def test_websocket_closes_after_peer_reply_or_timeout(self):
        for replies in ([b"\x88\x02\x03\xe8", b""], [TimeoutError()]):
            ws = db._ObsWs("localhost", 1)
            sock = ws.sock = Mock()
            sock.recv.side_effect = replies
            ws.close()
            self.assertEqual(sock.sendall.call_args.args[0][0], 0x88)
            self.assertEqual(sock.recv.call_count, len(replies))
            self.assertLessEqual(sock.settimeout.call_args.args[0], 1)
            sock.close.assert_called_once()
            self.assertEqual(sock.method_calls[-1][0], "close")

    def test_obs_close_timeout_retains_recovery_without_a_stale_socket(self):
        proc, ws = Mock(pid=11), Mock()
        proc.poll.return_value = None
        proc.wait.side_effect = subprocess.TimeoutExpired("obs", 1)
        self.mock(db, "_video", dict(db._video, proc=proc, ws=ws, orig={"raw": {"Profile": "saved"}}))
        self.mock(db, "_owned_obs", return_value=proc)
        self.mock(db, "_obs_active", return_value=False)
        self.mock(db, "_post_close")
        clear = self.mock(db, "_obs_state_clear")
        restore = self.mock(db, "_ini_set")
        with self.assertRaisesRegex(db.HarnessError, "still running"):
            db.obs_close(limit=1)
        ws.close.assert_called_once()
        self.assertIsNone(db._video["ws"])
        self.assertIs(db._video["proc"], proc)
        restore.assert_not_called()
        clear.assert_not_called()


class WorldState(Fixture):
    def setUp(self):
        super().setUp()
        self.mock(db.time, "sleep")
        self.mock(db, "clear_modals", return_value=True)
        self.mock(db, "player_dead", return_value=False)
        self.scene = self.mock(db, "scene")

    def test_unknown_or_unnamed_never_authorizes_fresh_game(self):
        for r in (BUSY, {"_transport": "offline"}, {"cell": {"formId": "0x2"}}, OLD, {}, {"cell": None}):
            self.scene.return_value = r
            for fn in (db.new_game_at_cell, db.new_game_at_ref):
                with self.assertRaises(db.HarnessError):
                    fn("Target")
        self.assertFalse(any(c.args[0] == "console" for c in self.post.call_args_list))

    def test_rejected_command_does_not_poll_a_stale_destination(self):
        for ack in (BUSY, {}, {"queued": False}, {"completed": True, "error": "refused"}):
            self.scene.side_effect = [MENU]
            self.post.return_value = ack
            with self.assertRaisesRegex(db.HarnessError, "acknowledgement"):
                db.new_game_at_cell("Target")

    def test_confirmed_fresh_start_and_changed_cell_after_settle(self):
        self.scene.side_effect = [MENU, BUSY, TARGET, TARGET, TARGET]
        self.assertEqual(db.new_game_at_cell("target"), "Target")
        self.scene.side_effect = [MENU, TARGET, TARGET, {"cell": dict(TARGET["cell"], formId="0x3")}]
        with self.assertRaisesRegex(db.HarnessError, "cell changed"):
            db.new_game_at_cell("Target")

    def test_wrong_cell_timeout_never_stages_matching_coordinates(self):
        self.scene.return_value = OLD
        move = self.mock(db, "move_within_cell", return_value=(1, 2, 3))
        self.mock(db.time, "monotonic", side_effect=[0, 1, 121, 122])
        with self.assertRaisesRegex(db.HarnessError, "intended cell"):
            db.goto_cell("Target", 1, 2, 3)
        move.assert_not_called()
        self.post.assert_called_once()

    def test_landing_and_survival_require_positive_readings(self):
        self.scene.return_value = TARGET
        self.mock(db, "marker", return_value="0x44")
        self.mock(db, "pos", return_value=(1, 2, 3))
        self.mock(db, "player_falling", return_value=(None, []))
        with self.assertRaises(db.HarnessError):
            db.goto_cell("Target", 1, 2, 3)
        db.player_falling.return_value = False, [3, 3, 3]
        db.player_dead.return_value = None
        with self.assertRaisesRegex(db.HarnessError, "survival"):
            db.goto_cell("Target", 1, 2, 3)
        db.player_dead.return_value = False
        self.assertEqual(db.goto_cell("Target", 1, 2, 3), (1, 2, 3))
        self.assertTrue(all(c.args[1]["command"].startswith("player.moveto ") for c in self.post.call_args_list))


class Restoration(Fixture):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ini = self.root / "ModOrganizer.ini"
        self.original = b"selected_profile=@ByteArray(Current)\r\n"
        self.ini.write_bytes(self.original)
        for profile in ("A", "B"):
            (self.root / "profiles" / profile).mkdir(parents=True)
        self.mock(db, "_backup_hashes", {})
        self.mock(db, "instance_blockers", return_value=([], []))
        self.mock(db, "instance_lease_status", return_value={"available": False, "leases": []})
        self.mock(db, "lease_instance", return_value=None)

    def test_stale_plugin_backup_is_not_a_baseline(self):
        plugins = self.root / "profiles" / "A" / "plugins.txt"
        plugins.write_bytes(b"*New.esp")
        backup = Path(str(plugins) + db.ARM_BAK_SUFFIX)
        backup.write_bytes(b"*Old.esp")
        with self.assertRaises(db.HarnessError):
            db._backup_as(str(plugins), db.ARM_BAK_SUFFIX)
        with self.assertRaises(db.HarnessError):
            db.restore_plugins(str(self.root), "A")
        self.assertEqual(plugins.read_bytes(), b"*New.esp")
        self.assertEqual(backup.read_bytes(), b"*Old.esp")

    def test_interrupted_switch_needs_an_independent_digest(self):
        first = db.select_profile(str(self.root), "A")
        db.select_profile(str(self.root), "B")
        backup = Path(first["backup"])
        self.assertEqual(backup.read_bytes(), self.original)
        db._backup_hashes.clear()
        current = self.ini.read_bytes()
        for opts in (dict(profile="A"), dict(restore=True), dict(restore=True, backup_sha256="bad")):
            with self.assertRaises(db.HarnessError):
                db.select_profile(str(self.root), **opts)
            self.assertEqual(self.ini.read_bytes(), current)
            self.assertEqual(backup.read_bytes(), self.original)
        db.select_profile(str(self.root), restore=True, backup_sha256=hashlib.sha256(self.original).hexdigest())
        self.assertEqual(self.ini.read_bytes(), self.original)
        self.assertFalse(backup.exists())

    def test_bad_backup_preserves_both_files(self):
        backup = Path(db.select_profile(str(self.root), "A")["backup"])
        backup.write_bytes(b"damaged")
        current = self.ini.read_bytes()
        with self.assertRaises(db.HarnessError):
            db.select_profile(str(self.root), restore=True)
        self.assertEqual(self.ini.read_bytes(), current)
        self.assertEqual(backup.read_bytes(), b"damaged")

    def test_steamvr_checks_backup_before_writing(self):
        settings = self.root / "settings"
        settings.write_bytes(b"{}")
        state = self.root / "state.json"
        self.mock(db, "_steamvr_state_path", return_value=str(state))
        self.mock(db, "steamvr_paths", return_value={"settings": str(settings)})
        self.mock(db, "steamvr_running", return_value={})
        db.steamvr_headless_begin()
        before = settings.read_bytes()
        backup = Path(db.steamvr_headless_status()["backup"])
        backup.write_bytes(b"damaged")
        with self.assertRaises(db.HarnessError):
            db.steamvr_headless_end(limit=0)
        self.assertEqual(settings.read_bytes(), before)
        self.assertTrue(state.is_file())
        self.assertEqual(backup.read_bytes(), b"damaged")


class Measurements(Fixture):
    def test_fps_needs_two_counters_one_game_and_positive_time(self):
        self.mock(db.time, "sleep")
        clock = self.mock(db.time, "monotonic")
        a, b = dict(HEALTH, frame=10000), dict(HEALTH, frame=10300)
        for start, end, elapsed in ((HEALTH, b, 5), (a, dict(b, pid=88), 5), (a, b, 0),
                                    (dict(a, frame=False), b, 5), (a, a, 5), (a, BUSY, 5)):
            self.health.side_effect = [start, end]
            clock.side_effect = [0, elapsed]
            self.assertTrue(db.failed(db.game_fps()))
        self.health.side_effect = [a, b]
        clock.side_effect = [0, 5]
        self.assertEqual(db.game_fps(), 60)

    def test_mark_counts_exclude_skips_and_refuse_no_checks(self):
        marks = [dict(i=i, label=str(i), video_ms=i * 1000, rgb=[i * 100, 0, 0]) for i in range(3)]
        self.mock(db, "_video", dict(db._video, marks=marks))
        read = self.mock(db, "video_region_rgb")
        for bad in ([], marks[:1], [marks[0], dict(marks[1], video_ms=200)], list(reversed(marks))):
            with self.assertRaises(db.HarnessError):
                db.video_verify_marks("fixture", bad, offset_ms=550)
        read.assert_not_called()
        read.side_effect = [tuple(marks[i]["rgb"]) for i in (0, 1, 0, 1)]
        v = db.video_verify_marks("fixture", offset_ms=550)
        self.assertEqual((v["verified"], v["skipped"], v["transitions"]), (2, 1, 1))
        self.assertIsNone(v["rows"][-1]["after_ok"])
        read.side_effect = [(0, 0, 0)] * 4
        with self.assertRaisesRegex(db.HarnessError, "inconclusive"):
            db.video_verify_marks("fixture", [dict(m, rgb=[0, 0, 0]) for m in marks], offset_ms=0)
