"""Known answers: the runtime selector and the headless SteamVR session (C2530-C2545); no game, no SteamVR.
Run: python -m unittest -v test_vr_runtime

SteamVR's folder is a temporary one named by a temporary path registry, the process table is faked, and the
harness's sleeps are skipped. What these show is the file handling and the refusals; that SteamVR then starts
on its null driver is a live claim (docs/SUPPORT.md).

Runtime selector
    C2530  no runtime chosen: flat defaults (SkyrimSE.exe, port 8920, the `se` mirror), nothing expected of health
    C2531  configure(runtime="vr"): port 8921 with no mirror; the `vr` mirror's port when there is one, and a port
           in the `se` mirror is not read
    C2532  DEVBENCH_RUNTIME=vr does the same; an unknown name is refused from either place
    C2533  health_check on the VR runtime refuses a flat game's reply and accepts a VR one
    C2534  a launch leaves the window up on VR unless told otherwise; the flat default is unchanged
    C2535  teardown() and the window helpers look for the selected runtime's executable

Headless SteamVR session
    C2540  begin writes the null-driver keys, keeps every other key, and leaves a state file and a byte copy;
           end puts the bytes back exactly and removes both
    C2541  begin refuses while SteamVR runs, while a session is open, on a missing registry and on a file that is
           not JSON, each time leaving the settings file untouched
    C2542  render and refresh become the null driver's keys; an absurd size is refused before anything is written
    C2543  end refuses while SteamVR runs and keeps the session; it succeeds once SteamVR is gone
    C2544  end with no session open changes nothing and says so
    C2545  sabotage: with the restore copy step removed, C2540's byte comparison fails
"""
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import dbharness as db

USER_SETTINGS = {
    "steamvr": {"installID": "1", "supersampleManualOverride": True, "enableHomeApp": True},
    "driver_other": {"enable": True},
    "LastKnown": {"HMDModel": "Some Headset"},
}


class _Box(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vr-runtime-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = dict(db._cfg)
        self.addCleanup(lambda: (db._cfg.clear(), db._cfg.update(self.saved)))
        db._cfg.update(base=None, runtime=None)
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEVBENCH_")}
        env["LOCALAPPDATA"] = self.tmp
        env["DBH_RUNLOG_DIR"] = os.path.join(self.tmp, "run-store")
        p = patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)

    def mirror(self, folder, port):
        d = os.path.join(self.tmp, "devbench", folder)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "runtime.json"), "w", encoding="utf-8") as f:
            json.dump({"port": port}, f)


class RuntimeTests(_Box):
    def test_c2530_no_runtime_chosen_is_the_flat_game(self):
        self.assertIsNone(db.runtime_selected())
        self.assertEqual((db.runtime(), db.game_exe()), ("se", "SkyrimSE.exe"))
        self.assertTrue(db.base_url().endswith(":8920"))
        db._cfg["base"] = None
        self.mirror("vr", 8977)
        self.assertTrue(db.base_url().endswith(":8920"), "C2530: a flat driver read the VR mirror")
        with patch.object(db, "health", lambda: {"ok": True, "exe": "SkyrimVR.exe", "vr": True}):
            self.assertTrue(db.health_check()["ok"], "C2530: a driver that chose no runtime is not second-guessed")

    def test_c2531_vr_runtime_port_and_mirror(self):
        db.configure(runtime="vr")
        self.assertEqual((db.runtime(), db.game_exe()), ("vr", "SkyrimVR.exe"))
        self.assertTrue(db.base_url().endswith(":8921"))
        self.mirror("se", 8955)
        db.configure(runtime="vr")
        self.assertTrue(db.base_url().endswith(":8921"), "C2531: the VR runtime read the flat mirror")
        self.mirror("vr", 8977)
        db.configure(runtime="vr")
        self.assertTrue(db.base_url().endswith(":8977"))
        db.configure(runtime="vr", port=9001)
        self.assertTrue(db.base_url().endswith(":9001"), "C2531: an explicit port lost to the runtime default")

    def test_c2532_environment_and_unknown_names(self):
        with patch.dict(os.environ, {"DEVBENCH_RUNTIME": "VR"}):
            self.assertEqual(db.runtime_selected(), "vr")
            self.assertTrue(db.base_url().endswith(":8921"))
        with patch.dict(os.environ, {"DEVBENCH_RUNTIME": "quest"}):
            with self.assertRaises(db.HarnessError):
                db.runtime()
        with self.assertRaises(db.HarnessError):
            db.configure(runtime="le")
        self.assertIsNone(db._cfg["runtime"], "C2532: a refused name was kept")

    def test_c2533_health_check_expects_the_selected_runtime(self):
        db.configure(runtime="vr")
        with patch.object(db, "health", lambda: {"ok": True, "exe": "SkyrimSE.exe", "vr": False}):
            with self.assertRaises(db.HarnessError):
                db.health_check()
        with patch.object(db, "health", lambda: {"ok": True, "exe": "C:/x/SkyrimVR.exe", "vr": True}):
            self.assertTrue(db.health_check()["ok"])
        with patch.object(db, "health", lambda: {"ok": True, "exe": "SkyrimVR.exe", "vr": False}):
            with self.assertRaises(db.HarnessError):
                db.health_check()

    def test_c2534_window_stays_up_on_vr_by_default(self):
        self.assertFalse(db.watching())
        db.configure(runtime="vr")
        self.assertTrue(db.watching())
        self.assertFalse(db.watching(False))
        with patch.dict(os.environ, {"DEVBENCH_WATCH": "0"}):
            self.assertFalse(db.watching(), "C2534: DEVBENCH_WATCH=0 was overridden")
        with patch.object(db, "minimize_game", side_effect=AssertionError("minimized")):
            self.assertEqual(db.launch_window(), {"watch": True})

    def test_c2535_teardown_and_windows_use_the_runtime_executable(self):
        asked = []

        def no_pids(name):
            asked.append(name)
            return []
        db.configure(runtime="vr")
        game = dict(pid=1234, exe="SkyrimVR.exe", created=10, parent=1)
        with patch.object(db, "_session", {"game": game}), patch.object(db, "_process_identity", return_value=None):
            with self.assertRaises(db.HarnessError):
                db.teardown("SkyrimSE.exe")
            r = db.teardown()
        self.assertTrue(r["exited"])
        self.assertEqual(r["pid"], game["pid"])
        with patch.object(db, "_pids_of", no_pids):
            del asked[:]
            self.assertIsNone(db.game_window())
            self.assertEqual(db.window_state(), {"found": False})
            self.assertEqual(set(asked), {"SkyrimVR.exe"})
            del asked[:]
            self.assertIsNone(db.game_window("SkyrimSE.exe"))
            self.assertEqual(asked, ["SkyrimSE.exe"], "C2535: an explicit executable lost to the runtime")


class HeadlessTests(_Box):
    def setUp(self):
        super().setUp()
        self.config = os.path.join(self.tmp, "steamvr-config")
        os.makedirs(self.config)
        os.makedirs(os.path.join(self.tmp, "openvr"))
        with open(os.path.join(self.tmp, "openvr", "openvrpaths.vrpath"), "w", encoding="utf-8") as f:
            json.dump({"config": [self.config], "log": [self.config], "runtime": ["R"]}, f)
        self.settings = os.path.join(self.config, "steamvr.vrsettings")
        # tabs and a trailing newline: a rewrite through json would not reproduce these bytes
        self.original = (json.dumps(USER_SETTINGS, indent="\t") + "\n").encode("utf-8")
        with open(self.settings, "wb") as f:
            f.write(self.original)
        self.running = {}
        for target, repl in (("steamvr_running", lambda: dict(self.running)),):
            p = patch.object(db, target, repl)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(db.time, "sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)
        self.state = os.path.join(self.tmp, "dbharness", "steamvr-session.json")

    def bytes_now(self):
        with open(self.settings, "rb") as f:
            return f.read()

    def test_c2540_begin_applies_and_end_restores_the_bytes(self):
        self.assertEqual(db.steamvr_paths()["settings"], self.settings)
        r = db.steamvr_headless_begin()
        self.assertEqual(r["settings"], self.settings)
        now = json.loads(self.bytes_now())
        self.assertIs(now["driver_null"]["enable"], True)
        for k, v in db.STEAMVR_HEADLESS["steamvr"].items():
            self.assertEqual(now["steamvr"][k], v, k)
        self.assertEqual(now["steamvr"]["installID"], "1", "C2540: a key of the user's was dropped")
        self.assertEqual(now["driver_other"], {"enable": True})
        self.assertEqual(now["LastKnown"], {"HMDModel": "Some Headset"})
        st = db.steamvr_headless_status()
        self.assertEqual(st["settings"], self.settings)
        with open(st["backup"], "rb") as f:
            self.assertEqual(f.read(), self.original)
        end = db.steamvr_headless_end()
        self.assertTrue(end["restored"])
        self.assertEqual(self.bytes_now(), self.original, "C2540: the user's file is not byte-identical")
        self.assertFalse(os.path.exists(self.state))
        self.assertFalse(os.path.exists(st["backup"]))
        self.assertIsNone(db.steamvr_headless_status())

    def test_c2541_begin_refusals_leave_the_file_alone(self):
        self.running = {"vrserver.exe": [4242]}
        with self.assertRaises(db.HarnessError) as c:
            db.steamvr_headless_begin()
        self.assertIn("4242", str(c.exception))
        self.assertEqual(self.bytes_now(), self.original)
        self.assertFalse(os.path.exists(self.state), "C2541: a refused begin left a session open")

        self.running = {}
        db.steamvr_headless_begin()
        changed = self.bytes_now()
        with self.assertRaises(db.HarnessError) as c:
            db.steamvr_headless_begin()
        self.assertIn("steamvr_headless_end", str(c.exception))
        self.assertEqual(self.bytes_now(), changed)
        db.steamvr_headless_end()

        with open(self.settings, "wb") as f:
            f.write(b"{ not json")
        with self.assertRaises(db.HarnessError):
            db.steamvr_headless_begin()
        self.assertEqual(self.bytes_now(), b"{ not json")
        self.assertFalse(os.path.exists(self.state))

        os.remove(os.path.join(self.tmp, "openvr", "openvrpaths.vrpath"))
        with self.assertRaises(db.HarnessError) as c:
            db.steamvr_headless_begin()
        self.assertIn("path registry", str(c.exception))

    def test_c2542_render_and_refresh(self):
        with self.assertRaises(db.HarnessError):
            db.steamvr_headless_begin(render=(40000, 2000))
        self.assertEqual(self.bytes_now(), self.original)
        self.assertFalse(os.path.exists(self.state))
        r = db.steamvr_headless_begin(render=(4028, 3380), refresh=90, settings={"steamvr": {"x": 1}})
        null = json.loads(self.bytes_now())["driver_null"]
        self.assertEqual((null["renderWidth"], null["renderHeight"], null["displayFrequency"]), (4028, 3380, 90.0))
        self.assertAlmostEqual(null["secondsFromVsyncToPhotons"], 1 / 90, places=6)
        self.assertEqual(json.loads(self.bytes_now())["steamvr"]["x"], 1)
        self.assertEqual(r["applied"]["driver_null"]["renderWidth"], 4028)
        db.steamvr_headless_end()
        self.assertEqual(self.bytes_now(), self.original)

    def test_c2543_end_waits_for_steamvr(self):
        db.steamvr_headless_begin()
        self.running = {"vrserver.exe": [7]}
        clock = iter(range(0, 100000, 10))
        with patch.object(db.time, "time", lambda: next(clock)):
            with self.assertRaises(db.HarnessError) as c:
                db.steamvr_headless_end(limit=30)
        self.assertIn("still running", str(c.exception))
        self.assertNotEqual(self.bytes_now(), self.original)
        self.assertIsNotNone(db.steamvr_headless_status(), "C2543: a refused end closed the session")
        self.running = {}
        self.assertTrue(db.steamvr_headless_end()["restored"])
        self.assertEqual(self.bytes_now(), self.original)

    def test_c2544_end_with_no_session(self):
        r = db.steamvr_headless_end()
        self.assertFalse(r["restored"])
        self.assertEqual(self.bytes_now(), self.original)

    def test_c2545_sabotage_no_restore_copy(self):
        db.steamvr_headless_begin()
        with patch.object(db.shutil, "copyfile", lambda a, b: None):
            with self.assertRaises(db.HarnessError) as c:
                db.steamvr_headless_end()
        self.assertIn("does not match", str(c.exception))
        self.assertIsNotNone(db.steamvr_headless_status(), "C2545: the copy was thrown away on a failed restore")
        self.assertTrue(db.steamvr_headless_end()["restored"])
        self.assertEqual(self.bytes_now(), self.original)


class StopTests(_Box):
    def test_c2543b_stop_reports_nothing_running(self):
        with patch.object(db, "_pids_of", lambda name: []):
            self.assertEqual(db.steamvr_running(), {})
            self.assertEqual(db.steamvr_stop(), {"wasRunning": False, "forced": [], "seconds": 0.0})
        with patch.object(db, "_pids_of", lambda name: [11] if name == "vrserver.exe" else []):
            self.assertEqual(db.steamvr_running(), {"vrserver.exe": [11]})


if __name__ == "__main__":
    unittest.main()
