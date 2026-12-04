"""Offline OBS acquisition regressions; real video_start, no game/OBS/network.

The inventory uses OBS's actual propertyItems schema, including its disabled
saved entry and a same-executable D3DProxyWindow. Run: python -m unittest -v
test_obs_capture. Hardware success still requires inspected game footage.
"""
import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import dbharness as db


EXE = "ExampleGame.exe"
REAL = "Example Game:EngineWindow:" + EXE
STALE = "Old Title:OldClass:" + EXE
PROXY = "D3DProxyWindow:D3DProxyWindow:" + EXE


def item(value, enabled=True):
    return {"itemEnabled": enabled, "itemName": value, "itemValue": value}


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeObs:
    def __init__(self, rows=None, frames=True, noop=False, active=False):
        self.rows = rows if rows is not None else [item(STALE, False), item(PROXY), item(REAL)]
        self.settings = {"window": STALE, "priority": 2, "capture_mode": "window",
                         "anti_cheat_hook": False, "unrelated_setting": "retain"}
        self.frames, self.noop, self.active = frames, noop, active
        self.calls = []
        self.enabled = {1: True, 2: True}
        self.directory = ""
        self.writes = 0

    def request(self, name, data=None):
        data = data or {}
        self.calls.append((name, copy.deepcopy(data)))
        if name == "GetRecordStatus":
            return {"outputActive": self.active, "outputBytes": 4000 if self.active else 0,
                    "outputDuration": 3000 if self.active else 0}
        if name == "GetProfileParameter":
            return {"parameterValue": next(v for c, n, v in db._profile_params()
                                           if (c, n) == (data["parameterCategory"], data["parameterName"]))}
        if name == "SetRecordDirectory":
            self.directory = data["recordDirectory"]
            return {}
        if name == "GetRecordDirectory":
            return {"recordDirectory": self.directory}
        if name == "SetCurrentProgramScene":
            return {}
        if name == "GetSceneItemList":
            return {"sceneItems": [{"sourceName": n, "sceneItemId": i}
                                    for i, n in enumerate(("game", "display", "mark", "label"), 1)]}
        if name == "SetSceneItemEnabled":
            self.enabled[data["sceneItemId"]] = data["sceneItemEnabled"]
            return {}
        if name == "GetSceneItemTransform":
            live = self.frames and self.enabled[data["sceneItemId"]]
            return {"sceneItemTransform": {"sourceWidth": 1920 if live else 0,
                                            "sourceHeight": 1080 if live else 0}}
        if name == "GetInputSettings":
            return {"inputKind": "game_capture", "inputSettings": dict(self.settings)}
        if name == "GetInputPropertiesListPropertyItems":
            if data["inputName"] == "game":
                return {"propertyItems": copy.deepcopy(self.rows)}
            return {"propertyItems": []}
        if name == "SetInputSettings":
            if data["inputName"] == "game":
                self.writes += 1
                if not self.noop:
                    self.settings.update(data["inputSettings"])
            return {}
        if name == "StartRecord":
            self.active = True
            return {}
        raise AssertionError("Unexpected OBS request: " + name)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = self.tmp.name
        state = dict(db._video)
        self.addCleanup(lambda: (db._video.clear(), db._video.update(state)))
        db._video.update(exe_match=EXE, window_match=None, anti_cheat_hook=True,
                         policy={"confirmed_by": "offline test"}, config_loaded=True)
        self.clock = FakeClock()

    def start(self, ws, **kwargs):
        with patch.object(db, "obs_launch", return_value=ws), \
                patch.object(db, "_apply_layout", return_value={}), \
                patch.object(db, "video_mark", return_value={}), \
                patch.object(db, "ffmpeg_find", return_value={}), \
                patch.object(db.time, "time", self.clock.time), \
                patch.object(db.time, "monotonic", self.clock.time), \
                patch.object(db.time, "sleep", self.clock.sleep):
            try:
                return db.video_start(self.out, hook_limit=kwargs.pop("hook_limit", 8), **kwargs)
            finally:
                log = db._video.get("mark_log")
                if log:
                    log.f.close()

    def evidence(self):
        with open(os.path.join(self.out, "video-acquisition.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_stale_title_and_same_exe_proxy_select_real_window(self):
        ws = FakeObs()
        result = self.start(ws)
        self.assertEqual(result["mode"], "game")
        self.assertEqual(ws.settings["window"], REAL)
        self.assertTrue(ws.settings["anti_cheat_hook"])
        self.assertEqual(ws.settings["unrelated_setting"], "retain")
        self.assertEqual(result["acquisition"]["windows"], ws.rows)
        self.assertEqual(self.evidence()["after"]["inputSettings"]["window"], REAL)
        selection = next(i for i, (n, d) in enumerate(ws.calls)
                         if n == "SetInputSettings" and d["inputName"] == "game")
        enable = next(i for i, (n, d) in enumerate(ws.calls)
                      if n == "SetSceneItemEnabled" and d["sceneItemId"] == 1 and d["sceneItemEnabled"])
        self.assertLess(selection, enable)
        self.assertFalse(any(n == "SetSceneItemEnabled" and d["sceneItemId"] == 2
                             and d["sceneItemEnabled"] for n, d in ws.calls))

    def test_disabled_unknown_and_proxy_are_not_evidence(self):
        for rows in ([item(STALE, False), item(PROXY)], [item(REAL, False)],
                     [item("Other:EngineWindow:Other.exe")], [],
                     [{"itemValue": REAL}], [item("malformed")]):
            with self.subTest(rows=rows):
                ws = FakeObs(rows)
                with self.assertRaisesRegex(db.HarnessError, "exactly one enabled window"):
                    self.start(ws)
                self.assertFalse(ws.active)
                self.assertEqual(ws.writes, 0)
                self.assertEqual(self.evidence()["windows"], rows)
                self.assertIn("error", self.evidence())

    def test_ambiguity_including_duplicate_selectors_refuses(self):
        for rows in ([item(REAL), item("Second:EngineWindow:" + EXE)], [item(REAL), item(REAL)]):
            with self.subTest(rows=rows):
                ws = FakeObs(rows)
                with self.assertRaisesRegex(db.HarnessError, "exactly one enabled window"):
                    self.start(ws, allow_display=True)
                self.assertFalse(ws.active)
                self.assertEqual(ws.writes, 0)

    def test_explicit_selector_still_needs_a_live_unique_match(self):
        other = "Second:EngineWindow:" + EXE
        db._video["window_match"] = other
        self.assertEqual(self.start(FakeObs([item(REAL), item(other)]))["acquisition"]["selected"], other)
        for requested in (STALE, PROXY):
            db._video["window_match"] = requested
            with self.assertRaisesRegex(db.HarnessError, "exactly one enabled window"):
                self.start(FakeObs())

    def test_encoded_title_is_preserved_and_exe_match_ignores_case(self):
        value = "Example#3A Game #22one:EngineWindow:" + EXE.lower()
        self.assertEqual(self.start(FakeObs([item(value)]))["acquisition"]["selected"], value)

    def test_silent_settings_noop_refuses_before_recording(self):
        ws = FakeObs(noop=True)
        with self.assertRaisesRegex(db.HarnessError, "settings did not take"):
            self.start(ws)
        self.assertFalse(ws.active)
        self.assertEqual(self.evidence()["after"]["inputSettings"]["window"], STALE)
        self.assertFalse(ws.enabled[1])

    def test_no_frame_refuses_and_preserves_selection(self):
        ws = FakeObs(frames=False)
        with self.assertRaisesRegex(db.HarnessError, "game capture produced no frame"):
            self.start(ws, hook_limit=2)
        self.assertFalse(ws.active)
        self.assertEqual(self.clock.now, 2.0)
        self.assertEqual(self.evidence()["selected"], REAL)
        self.assertIn("no game frame", self.evidence()["error"])

    def test_existing_recording_is_not_touched(self):
        ws = FakeObs(active=True)
        with self.assertRaisesRegex(db.HarnessError, "already recording"):
            self.start(ws)
        self.assertEqual([n for n, _ in ws.calls], ["GetRecordStatus"])

    def test_transient_capture_does_not_count_as_stable_acquisition(self):
        ws = FakeObs()
        request = ws.request
        def transient(name, data=None):
            result = request(name, data)
            if name == "GetSceneItemTransform" and ws.enabled[1] and self.clock.now >= 0.5:
                result["sceneItemTransform"] = {"sourceWidth": 0, "sourceHeight": 0}
            return result
        ws.request = transient
        with self.assertRaisesRegex(db.HarnessError, "game capture produced no frame"):
            self.start(ws)
        self.assertFalse(ws.active)
        samples = self.evidence()["hook_samples"]
        self.assertEqual(samples[0]["size"], [1920, 1080])
        self.assertEqual(samples[-1]["size"], [0, 0])

    def test_interrupted_capture_must_restart_the_stability_interval(self):
        ws = FakeObs()
        request = ws.request
        def interruption(name, data=None):
            result = request(name, data)
            if name == "GetSceneItemTransform" and ws.enabled[1] and 1 <= self.clock.now < 2:
                result["sceneItemTransform"] = {"sourceWidth": 0, "sourceHeight": 0}
            return result
        ws.request = interruption
        self.start(ws)
        self.assertGreaterEqual(self.evidence()["hook_samples"][-1]["elapsed_s"], 5)

    def test_disabled_source_must_finish_stopping_before_settings_change(self):
        ws = FakeObs()
        request = ws.request
        def slow_shutdown(name, data=None):
            result = request(name, data)
            if name == "GetSceneItemTransform" and not ws.enabled[1] and self.clock.now < 1:
                result["sceneItemTransform"] = {"sourceWidth": 1920, "sourceHeight": 1080}
            if name == "SetInputSettings" and data.get("inputName") == "game":
                self.assertGreaterEqual(self.clock.now, 1)
            return result
        ws.request = slow_shutdown
        self.start(ws)
        self.assertEqual(self.evidence()["shutdown_samples"][-1], [0, 0])

    def test_disabled_source_that_never_stops_refuses_without_changing_settings(self):
        ws = FakeObs()
        request = ws.request
        def stuck(name, data=None):
            result = request(name, data)
            if name == "GetSceneItemTransform":
                result["sceneItemTransform"] = {"sourceWidth": 1920, "sourceHeight": 1080}
            return result
        ws.request = stuck
        with self.assertRaisesRegex(db.HarnessError, "disabled game source did not stop"):
            self.start(ws)
        self.assertFalse(ws.active)
        self.assertEqual(ws.writes, 0)
        self.assertIn("disabled game source", self.evidence()["error"])

    def test_hook_setting_can_be_explicitly_disabled(self):
        db._video["anti_cheat_hook"] = False
        self.assertFalse(self.start(FakeObs())["acquisition"]["after"]["inputSettings"]["anti_cheat_hook"])

    def test_explicit_obs_only_lane_needs_no_game(self):
        ws = FakeObs(rows=[])
        result = self.start(ws, require_capture=False, allow_display=True)
        self.assertEqual(result["mode"], "display")
        self.assertIn("skipped", result["acquisition"])
        self.assertEqual(ws.writes, 0)

    def test_configuration_validates_types_and_accepts_false(self):
        with patch.object(db, "_harness_config", return_value={}):
            db.video_configure(anti_cheat_hook=False, window_match=REAL)
            self.assertIs(db._video["anti_cheat_hook"], False)
            self.assertEqual(db._video["window_match"], REAL)
            for value in ("false", 1):
                with self.assertRaisesRegex(db.HarnessError, "Boolean"):
                    db.video_configure(anti_cheat_hook=value)

    def test_second_start_keeps_failed_acquisition_evidence(self):
        with self.assertRaises(db.HarnessError):
            self.start(FakeObs(rows=[]))
        original = self.evidence()
        self.start(FakeObs())
        with open(os.path.join(self.out, "video-acquisition.1.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), original)
        self.assertEqual(self.evidence()["selected"], REAL)

    def test_window_query_failure_is_preserved_and_does_not_record(self):
        ws = FakeObs()
        request = ws.request
        def fail_query(name, data=None):
            if name == "GetInputPropertiesListPropertyItems":
                raise db.ObsError(name, 600, "input unavailable")
            return request(name, data)
        ws.request = fail_query
        with self.assertRaises(db.ObsError):
            self.start(ws)
        self.assertFalse(ws.active)
        self.assertIn("input unavailable", self.evidence()["error"])

    def test_scene_without_capture_is_only_an_explicit_obs_test(self):
        ws = FakeObs(rows=[], frames=False)
        result = self.start(ws, require_capture=False, allow_display=True)
        self.assertEqual(result["mode"], "none")
        self.assertFalse(ws.enabled[1])

    def test_encoder_obs_replaced_with_x264_refuses_with_the_setting(self):
        ws = FakeObs()
        request = ws.request
        def fallback(name, data=None):
            if name == "GetProfileParameter" and data["parameterName"] == "RecEncoder":
                return {"parameterValue": "x264"}
            return request(name, data)
        ws.request = fallback
        with self.assertRaisesRegex(db.HarnessError, "video.rec_encoder"):
            self.start(ws)
        self.assertFalse(ws.active)


class GeometryTests(unittest.TestCase):
    def setUp(self):
        state = dict(db._video)
        self.addCleanup(lambda: (db._video.clear(), db._video.update(state)))
        db._video.update(canvas=None, output=None, rec_encoder=None, config_loaded=True)

    def test_defaults_are_the_measured_4k_layout(self):
        self.assertEqual(db._canvas(), (3840, 2160))
        self.assertEqual(db._output(), (1920, 1080))
        self.assertEqual(db._mark_box(), (3660, 20, 160, 160))
        self.assertEqual(db._label_pos(), (3630, 20))
        self.assertIn(("SimpleOutput", "RecEncoder", "nvenc_hevc"), db._profile_params())

    def test_output_keeps_the_canvas_aspect(self):
        for canvas, output in (((2560, 1440), (1920, 1080)), ((3440, 1440), (2580, 1080)),
                               ((1920, 1080), (1920, 1080)), ((1280, 720), (1280, 720))):
            db._video["canvas"] = canvas
            self.assertEqual(db._output(), output)
            x, y, w, h = db.mark_box_output()
            self.assertTrue(0 < x and x + w < output[0] and 0 < y and y + h < output[1])

    def test_configure_validates_and_applies(self):
        with patch.object(db, "_harness_config", return_value={}):
            with self.assertRaises(db.HarnessError):
                db.video_configure(canvas=[2560, 1441])
            with self.assertRaises(db.HarnessError):
                db.video_configure(rec_encoder="hevc_nvenc")
            db.video_configure(canvas=[2560, 1440], rec_encoder="amd_hevc")
        self.assertEqual(db._canvas(), (2560, 1440))
        self.assertIn(("SimpleOutput", "RecEncoder", "amd_hevc"), db._profile_params())


if __name__ == "__main__":
    unittest.main()
