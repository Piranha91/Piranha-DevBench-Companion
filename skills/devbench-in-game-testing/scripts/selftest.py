#!/usr/bin/env python3
"""Self-test for dbharness — exercises FAILURE paths, not just success paths.

A template that has never been run is a set of plausible-looking function
names, so this script drives every wrapper against a live game, including the
three deliberate failures the module exists to catch:

  * a deliberate cross-cell `setpos` (the fall-through-the-world case),
  * a deliberately unloaded actor (must refuse to score, never report False),
  * a deliberately paused game (must be detected by the clock, then cleared).

Run it with the game at the MAIN MENU (fresh launch, nothing loaded):

    python selftest.py --offline-only
    python selftest.py --video-only
    python selftest.py --game-pid PID [--port N | --runtime-json PATH] [--shot-dir DIR]
                       [--cell-a WhiterunDragonsreach] [--cell-b WhiterunBanneredMare]
                       [--skip-danger] [--teardown] [--video]

It starts a NEW GAME (vanilla cells by default), so nothing from an existing
session survives into it. --skip-danger omits the deliberate fall.

--video adds the OBS session-video half (no game needed; OBS must be
installed and closed, its websocket server enabled; DBH_OBS_EXE / DBH_FFMPEG
or the defaults): setup, a short recording with marks, the file checks, the
mark verification against the file, and the two refusals (mark without a
session, stop with nothing recording). --video-only runs just that half.
Exit code 0 iff no check FAILED. Results also stream to selftest-log.jsonl
in the working directory.
"""
import argparse
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbharness as db  # noqa: E402


# ---------------------------------------------------------------- run log --
# Optional: the same adapter the harness loaded from DBH_RUNLOG_PY, or none
# (references/run-logging-adapter.md). Without one every call below is a no-op.
_RUNLOG = db._RUNLOG


def _run(op, **kw):
    return db._SafeRun(_RUNLOG, op, **kw)


GUARD_BASE = "0x0010107B"   # vanilla guard NPC base: measured 18 u self-drift
                            # in 90 s at one spot (2026-09-01), ~92 u in 30 s
                            # at another (2026-09-02) — usable, not anchored.
FAR_ACHR = "0x000198A5"     # Rorlund, Solitude Temple (vanilla ACHR): reliably
                            # NOT loaded while the player is in a Whiterun
                            # interior. A spawned persist=True clone is NOT a
                            # substitute — one kept reading back a position
                            # after the player left its cell (2026-09-02).

RESULTS = []


def report(name, status, detail=""):
    RESULTS.append((name, status, detail))
    print(f"  [{status}] {name}" + (f" — {detail}" if detail else ""), flush=True)


def check(name, fn):
    """Run fn; PASS unless it raises, or unless fn reported this check's outcome
    itself (a SKIP): that outcome stands and no PASS is added to it."""
    before = len(RESULTS)
    try:
        detail = fn()
        if any(r[0] == name for r in RESULTS[before:]):
            return detail
        report(name, "PASS", str(detail or ""))
        return detail
    except Exception as e:
        report(name, "FAIL", repr(e))
        return None


def expect_raise(name, fn, exc=db.HarnessError):
    """PASS only if fn raises exc — these are the failure paths."""
    try:
        v = fn()
    except exc as e:
        report(name, "PASS", f"refused as it must: {e}")
        return True
    except Exception as e:
        report(name, "FAIL", f"raised the WRONG thing: {e!r}")
        return False
    report(name, "FAIL", f"did NOT refuse (returned {v!r})")
    return False


# ------------------------------------------------------------ offline half --

def offline():
    print("— offline checks (no game needed) —", flush=True)

    def log_no_clobber():
        p = os.path.join(tempfile.gettempdir(), f"dbh-selftest-{os.getpid()}.jsonl")
        log = db.Log(p)
        log.rec(step="x", wall=123.456)      # caller's key must survive
        log.f.close()
        row = json.loads(open(p).read().strip())
        os.unlink(p)
        assert row["wall"] == 123.456, f"Log clobbered caller's wall: {row}"
        return "caller keys survive"
    check("log-does-not-clobber-caller-keys", log_no_clobber)

    def dists():
        overhead = ((0, 0, 0), (0, 0, 3000))    # the D1 negative control
        assert db.dist2(*overhead) == 0.0
        assert db.dist3(*overhead) == 3000.0
        assert db.dist2(None, (1, 2, 3)) is None
        return "dist2 is horizontal, dist3 is 3-D, None-safe"
    check("dist2-dist3-explicit", dists)

    def unwrap_shapes():
        run_shape = {"ok": True, "results": [{"index": 0}]}
        status_shape = {"done": True, "result": {"results": [{"index": 1}]}}
        assert db.unwrap(run_shape)[0]["index"] == 0
        assert db.unwrap(status_shape)[0]["index"] == 1
        assert db.unwrap({"garbage": 1}) == []
        return "both scenario response shapes parse"
    check("unwrap-run-and-status-shapes", unwrap_shapes)

    # -- responses replayed through the real functions --------------------
    # Each stub answers with a RETAINED real response shape (the source is
    # named beside it), never an invented one. db.post is swapped for the
    # duration of one check and always put back.
    class _Stub:
        def __init__(self, answers):
            self.answers, self.calls = answers, []

        def __call__(self, tool, args, timeout=600):
            self.calls.append((tool, dict(args)))
            key = (tool, args.get("action"))
            a = self.answers[key]
            return a.pop(0) if isinstance(a, list) else a

        def __enter__(self):
            self._real, db.post = db.post, self
            return self

        def __exit__(self, *exc):
            db.post = self._real

    # Retained real Papyrus envelopes, runs/2026-09-01-line-of-sight/E0-log.jsonl
    # (DevBench 1.16.1). The failure: runs/2026-09-04-cell-boundary-water-seams/
    # partc-water-on.jsonl kept ret()'s unwrapping of a real 404; the envelope is
    # rebuilt with DevBench's error writer, `{error, code}` (RestAdapter.cpp:98,
    # identical in 1.16.1 and 1.22.0), plus post()'s own `_httpError`.
    ENV_FALSE = {"called": True, "returned": False, "returnedType": "bool"}
    ENV_NONE = {"called": True, "returned": None, "returnedType": "none"}
    ENV_404 = {"_httpError": 404, "code": 404,
               "error": "papyrus call 'ObjectReference.IsInWater': no such member "
                        "function 'IsInWater' on script 'ObjectReference'"}

    def envelope_vs_value():
        # The page's statement, read from the page itself: if it stops saying
        # this, or the functions stop doing it, this check fails.
        page = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                            "references", "unattended-driver.md")
        row = next((ln for ln in open(page, encoding="utf-8")
                    if ln.startswith("| `papyrus()`")), None)
        assert row, "unattended-driver.md no longer has the papyrus()/ret() row"
        for phrase in ("**response envelope**", "`ret()` returns the value",
                       "`{CALL-FAILED: why}`", "`failed(v)`"):
            assert phrase in row, f"page row lost {phrase!r}: {row.strip()}"
        with _Stub({("papyrus", "call"): [ENV_FALSE, ENV_FALSE, ENV_NONE, ENV_404, ENV_404]}):
            env = db.papyrus("ObjectReference", "IsDisabled", form="0x14")
            assert env == ENV_FALSE, f"papyrus() must return the envelope, got {env!r}"
            v = db.ret("ObjectReference", "IsDisabled", form="0x14")
            assert v is False and not db.failed(v), f"ret() must return the value False, got {v!r}"
            v = db.ret("ObjectReference", "SetAngle", form="0x14")
            assert v is None and not db.failed(v), f"a none-returning call is None, not a failure: {v!r}"
            env = db.papyrus("ObjectReference", "IsInWater", form="0x14")
            assert env.get("_httpError") == 404 and "returned" not in env, env
            v = db.ret("ObjectReference", "IsInWater", form="0x14")
            assert db.failed(v), f"a 404 must come back as CALL-FAILED, got {v!r}"
            assert "IsInWater" in json.dumps(v), f"the reason must survive: {v!r}"
        return "papyrus()=envelope, ret()=value (False stays False), 404 -> failed(v)"
    check("papyrus-envelope-vs-ret-value", envelope_vs_value)

    # Console capture. 1.16.1 exec answered {queued, command, capturing}
    # (v1.16.1 Tools.cpp ConsoleHandler). 1.22.0 exec with capture blocks and
    # answers {queued:false, completed}; 504 = begin marker never seen and the
    # command NOT run; 409 = another capture is running (v1.22.0 Tools.cpp
    # console description). The read line is upstream's own measured output
    # (commit 85398eff message: `getgs fJumpHeightMin`).
    READ_OK = {"markersFound": True, "sawBegin": True, "sawEnd": True, "count": 1,
               "lines": ["GameSetting fJumpHeightMin >> 76.00"],
               "source": "sampler", "lossPossible": True}

    def console_122_ok():
        with _Stub({("console", "exec"): {"queued": False, "completed": True},
                    ("console", "read"): READ_OK}) as s:
            t0 = time.time()
            r = db.exec_read("getgs fJumpHeightMin", settle=5)
            assert r == READ_OK["lines"], r
            assert time.time() - t0 < 1, "1.22 exec already waited; no settle sleep"
            assert [c[1]["action"] for c in s.calls] == ["exec", "read"]
        return "completed capture read without a settle"
    check("exec-read-122-completed", console_122_ok)

    def console_122_refusals():
        cases = (({"_httpError": 504, "error": "begin marker never seen", "code": 504}, "not run"),
                 ({"_httpError": 409, "error": "capture in progress", "code": 409}, "409"),
                 ({"queued": False, "completed": False}, "end marker"))
        for exec_answer, needle in cases:
            with _Stub({("console", "exec"): exec_answer, ("console", "read"): READ_OK}) as s:
                r = db.exec_read("getgs fJumpHeightMin", settle=0)
                assert db.failed(r), f"{exec_answer} must be CALL-FAILED, got {r!r}"
                assert needle in json.dumps(r), f"reason must say {needle!r}: {r!r}"
                if exec_answer.get("_httpError"):
                    assert [c[1]["action"] for c in s.calls] == ["exec"], \
                        "a refused exec must not read the previous capture's fence"
        return "504, 409 and completed:false are CALL-FAILED, and a refused exec is not read"
    check("exec-read-122-refusals", console_122_refusals)

    def console_multiline_loss():
        with _Stub({("console", "exec"): {"queued": False, "completed": True},
                    ("console", "read"): READ_OK}):
            r = db.exec_read("help player 1", settle=0, multiline=True)
            assert db.failed(r) and "lossPossible" in json.dumps(r), r
        buf = dict(READ_OK, source="buffer", lossPossible=False, lines=["a", "b"], count=2)
        with _Stub({("console", "exec"): {"queued": False, "completed": True},
                    ("console", "read"): buf}):
            assert db.exec_read("help player 1", settle=0, multiline=True) == ["a", "b"]
        return "multi-line read refuses the sampler path, accepts the buffer"
    check("exec-read-multiline-loss", console_multiline_loss)

    def console_1161_shape():
        with _Stub({("console", "exec"): {"queued": True, "command": "x", "capturing": True},
                    ("console", "read"): {"markersFound": False, "lines": []}}):
            r = db.exec_read("getgs fJumpHeightMin", settle=0)
            assert db.failed(r) and "MISSING DATA" in json.dumps(r), r
        with _Stub({("console", "exec"): {"queued": True, "command": "x", "capturing": True},
                    ("console", "read"): {"markersFound": True, "lines": ["y"]}}):
            assert db.exec_read("x", settle=0) == ["y"]
        return "1.16.1 queued shape keeps the old settle-then-read path"
    check("exec-read-1161-compat", console_1161_shape)

    # 1.28+ exec with capture returns the lines itself. Retained real reply,
    # runs/2026-10-28-devbench-1-32/accept.json (DevBench 1.32.0).
    EXEC_132 = {"queued": False, "capturing": True, "command": "getgs fJumpHeightMin", "completed": True,
                "lines": ["GameSetting fJumpHeightMin >> 76.00"], "lossPossible": False}

    def console_128_lines_in_exec():
        with _Stub({("console", "exec"): EXEC_132, ("console", "read"): READ_OK}) as s:
            assert db.exec_read("getgs fJumpHeightMin", settle=0) == EXEC_132["lines"]
            assert [c[1]["action"] for c in s.calls] == ["exec"], "1.28+ needs no separate read"
        with _Stub({("console", "exec"): dict(EXEC_132, lossPossible=True), ("console", "read"): READ_OK}):
            r = db.exec_read("help player 1", settle=0, multiline=True)
            assert db.failed(r) and "lossPossible" in json.dumps(r), r
        return "exec lines used without a read; multiline refuses lossPossible"
    check("exec-read-128-lines", console_128_lines_in_exec)

    # Retained real reply, runs/2026-10-28-devbench-1-32/accept.json: the first state read
    # at dataLoaded on 1.32.0.
    BUSY_504 = {"_httpError": 504, "code": 504, "error": "main-thread task did not start within "
                "5000ms; queued task abandoned (37 frames elapsed -- main thread busy)"}

    def health_check_retries_busy_menu():
        real_health, real_sleep = db.health, db.time.sleep
        db.health = lambda: {"ok": True, "exe": "SkyrimSE.exe", "vr": False, "lastLifecycle": "dataLoaded"}
        db.time.sleep = lambda s: None
        try:
            state = {"version": "1.32.0", "alwaysActive": False, "windowFocused": False, "warning": "paused"}
            with _Stub({("inspect", None): [BUSY_504, BUSY_504, state]}) as s:
                h = db.health_check()
                assert h["devbenchVersion"] == "1.32.0" and len(s.calls) == 3, (h, s.calls)
                assert (h["alwaysActive"], h["windowFocused"], h["stateWarning"]) == (False, False, "paused"), h
            with _Stub({("inspect", None): [BUSY_504] * 6}):
                assert db.failed(db.health_check()["devbenchVersion"])
            with _Stub({("inspect", None): [{"_httpError": 500, "code": 500, "error": "x"}, {"version": "1"}]}) as s:
                assert db.failed(db.health_check()["devbenchVersion"]) and len(s.calls) == 1
        finally:
            db.health, db.time.sleep = real_health, real_sleep
        return "a 'did not start' 504 is retried; other errors and a persistent 504 stay CALL-FAILED"
    check("health-check-busy-menu-retry", health_check_retries_busy_menu)

    def port_from_localappdata_mirror():
        # 1.18.1+ mirrors runtime.json to %LOCALAPPDATA%\devbench\se\ (Server.cpp
        # ExternalStateDir), outside MO2's VFS.
        saved = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "DEVBENCH_PORT", "DEVBENCH_RUNTIME_JSON")}
        saved_base = db._cfg["base"]
        d = tempfile.mkdtemp()
        try:
            for k in ("DEVBENCH_PORT", "DEVBENCH_RUNTIME_JSON"):
                os.environ.pop(k, None)
            os.environ["LOCALAPPDATA"] = d
            db._cfg["base"] = None
            assert db.base_url().endswith(":8920"), "no mirror: the default"
            os.makedirs(os.path.join(d, "devbench", "se"))
            with open(os.path.join(d, "devbench", "se", "runtime.json"), "w") as f:
                f.write('{"port":8931}\n')
            db._cfg["base"] = None
            assert db.base_url().endswith(":8931"), db.base_url()
            os.environ["DEVBENCH_PORT"] = "8940"
            db._cfg["base"] = None
            assert db.base_url().endswith(":8940"), "an explicit port still wins"
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            db._cfg["base"] = saved_base
            shutil.rmtree(d, ignore_errors=True)
        return "mirror read when no port is configured; explicit port wins"
    check("port-from-localappdata-mirror", port_from_localappdata_mirror)

    def teardown_clean_and_forced():
        # 1.19.0 (#88) stops the DLL tearing its server down at exit, so qqq
        # should end the process by itself; teardown must say which happened.
        from unittest.mock import patch
        game = dict(pid=111, exe=db.game_exe(), created=1, parent=22)
        h = dict(pid=111, ok=True, exe=db.game_exe(), vr=db.runtime() == "vr")
        for forced in (False, True):
            alive = [game]
            stopped = []

            def identity(pid, *, terminate=None):
                assert pid == game["pid"]
                if terminate is not None:
                    assert terminate == game
                    stopped.append(pid)
                    return alive.pop()
                return alive[0] if alive else None

            def quit_game(tool, args, **kw):
                assert tool == "console" and args["command"] == "qqq"
                if not forced:
                    alive.clear()
                return {"queued": True}

            with patch.object(db, "_session", {"game": game}), patch.object(db, "post", quit_game), \
                    patch.object(db, "_process_identity", identity), patch.object(db, "health", return_value=h):
                r = db.teardown(clean_wait=0)
                assert r["forced"] is forced and stopped == ([111] if forced else []), (r, stopped)
        return "clean exit is not forced; a lingering pid is terminated and reported"
    check("teardown-reports-forced", teardown_clean_and_forced)

    # -- video helpers, the parts that need no OBS ------------------------
    def ws_frames_roundtrip():
        a, b = socket.socketpair()
        try:
            client = db._ObsWs("x", 1)
            client.sock = a
            server = db._ObsWs("x", 1)
            server.sock = b
            for payload in (b"{}", b"x" * 200, b"y" * 70000):    # 7-, 16-, 64-bit lengths
                client._send_frame(0x1, payload)
                fin, op, got = server._recv_frame()
                assert fin and op == 0x1 and got == payload, (len(payload), len(got))
            # a ping from the "server" must come back as a pong, transparently
            server._send_frame(0x9, b"hb")
            server._send_frame(0x1, b'{"op":5}')
            kind, data = client._recv_msg()
            assert data == b'{"op":5}', data
            fin, op, got = server._recv_frame()
            assert op == 0xA and got == b"hb", (op, got)
        finally:
            a.close()
            b.close()
        return "masked text frames at 3 length classes; ping answered with pong"
    check("obs-websocket-framing", ws_frames_roundtrip)

    def auth_string():
        # the documented recipe: b64(sha256(b64(sha256(pw+salt)) + challenge))
        import base64
        import hashlib
        pw, salt, chal = "supersecretpassword", "s4lt", "ch4ll"
        secret = base64.b64encode(hashlib.sha256((pw + salt).encode()).digest()).decode()
        want = base64.b64encode(hashlib.sha256((secret + chal).encode()).digest()).decode()
        assert len(want) == 44 and want.endswith("=")
        return "sha256/base64 chain builds a 44-char string"
    check("obs-auth-recipe-shape", auth_string)

    def mp4_boxes():
        p = os.path.join(tempfile.gettempdir(), f"dbh-selftest-{os.getpid()}.mp4")
        with open(p, "wb") as f:
            for typ, body in ((b"ftyp", b"isom" * 2), (b"moov", b"\0" * 20), (b"mdat", b"\1" * 5)):
                f.write(struct.pack(">I4s", 8 + len(body), typ) + body)
        boxes = db._mp4_boxes(p)
        os.unlink(p)
        assert boxes == ["ftyp", "moov", "mdat"], boxes
        return "top-level boxes walked"
    check("mp4-box-walker", mp4_boxes)

    def ini_set_keeps_bom():
        p = os.path.join(tempfile.gettempdir(), f"dbh-selftest-{os.getpid()}.ini")
        open(p, "wb").write("\ufeff[General]\r\nName=x\r\n\r\n[Video]\r\nBaseCX=1\r\n".encode("utf-8"))
        db._ini_set(p, "Video", "BaseCX", "3840")       # existing key
        db._ini_set(p, "Video", "FPSNum", "30")         # new key, existing section
        db._ini_set(p, "Output", "Mode", "Simple")      # new section
        raw = open(p, "rb").read()
        os.unlink(p)
        assert raw.startswith(b"\xef\xbb\xbf"), "BOM lost"
        txt = raw.decode("utf-8-sig")
        assert db._ini_get(txt, "Video", "BaseCX") == "3840"
        assert db._ini_get(txt, "Video", "FPSNum") == "30"
        assert db._ini_get(txt, "Output", "Mode") == "Simple"
        assert db._ini_get(txt, "General", "Name") == "x"
        assert "\r\n" in txt, "line endings changed"
        return "BOM and CRLF kept; set/add/new-section all read back"
    check("ini-set-preserves-file", ini_set_keeps_bom)

    def ms_at():
        marks = [{"wall": 100.0, "video_ms": 1000}, {"wall": 110.0, "video_ms": 11000}]
        assert db.video_ms_at(105.0, marks) == 6000.0
        assert db.video_ms_at(105.0, marks, offset_ms=550) == 6550.0
        assert db.video_ms_at(112.0, marks) == 13000.0            # past the last mark
        assert db.video_ms_at(90.0, marks) is None                # before the recording
        return "interpolates, extrapolates past the end, refuses before the start"
    check("video-ms-at", ms_at)

    def colours():
        assert db._obs_color(255, 0, 0) == 0xFF0000FF            # libobs ABGR
        assert db._rgb_close((250, 3, 0), (255, 0, 0), 70)
        assert not db._rgb_close({"CALL-FAILED": "x"}, (255, 0, 0), 70)
        x, y, w, h = db.mark_box_output()
        assert 0 < x < db._output()[0] and w > 0 and h > 0
        return "ABGR packing; CALL-FAILED never compares equal; box inside the output"
    check("mark-colour-helpers", colours)


    # -- popup preflight: a synthetic MO2 instance, so this needs no real one --

    def _fake_instance(with_mod=True, mod_dir_name="Some Installer Folder Name",
                       local_settings="true", cc=True):
        root = tempfile.mkdtemp(prefix="dbh-selftest-mo2-")
        prof = os.path.join(root, "profiles", "TestProfile")
        os.makedirs(prof)
        os.makedirs(os.path.join(root, "mods"))
        w = lambda p, s: open(p, "w", encoding="utf-8", newline="\n").write(s)
        w(os.path.join(prof, "settings.ini"),
          f"[General]\nLocalSettings={local_settings}\n" if local_settings else "[General]\n")
        w(os.path.join(prof, "modlist.txt"),
          "# This file was automatically generated by Mod Organizer.\n-Something Else\n")
        w(os.path.join(prof, "loadorder.txt"),
          "skyrim.esm\n" + (db.SURVIVAL_CC + "\n" if cc else ""))
        w(os.path.join(prof, "skyrim.ini"), "[General]\nsLanguage=ENGLISH\n")
        w(os.path.join(prof, "skyrimprefs.ini"), "[Display]\niSize W=3840\n")
        if with_mod:
            md = os.path.join(root, "mods", mod_dir_name)
            os.makedirs(os.path.join(md, "Scripts"))
            w(os.path.join(md, "meta.ini"), f"[General]\nmodid={db.SURVIVAL_MODID}\n")
            open(os.path.join(md, "Scripts", db.SURVIVAL_SCRIPT), "wb").write(b"\0")
        return root, "TestProfile"

    def popup_apply():
        root, prof = _fake_instance()
        try:
            pre = db.popup_preflight(root, prof)
            assert not pre["ok"] and len(pre["missing"]) == 2, pre["missing"]
            rep = db.quiet_popups(root, prof, consent="selftest, 2026-09-03")
            assert len(rep["changed"]) == 2, rep
            post = db.popup_preflight(root, prof)
            assert post["ok"] and post["survival"]["rank"] == 0, post
            again = db.quiet_popups(root, prof, consent="selftest, 2026-09-03")
            assert not again["changed"] and len(again["already"]) == 2, again
            return "found by modid despite the folder name; applied, then idempotent"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("popup-preflight-applies-and-is-idempotent", popup_apply)

    def popup_no_consent():
        root, prof = _fake_instance()
        try:
            return db.quiet_popups(root, prof)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("popup-refuses-without-consent", popup_no_consent)

    def popup_not_installed():
        root, prof = _fake_instance(with_mod=False)
        try:
            pre = db.popup_preflight(root, prof)
            assert any("install Nexus mod" in m for m in pre["missing"]), pre
            return db.quiet_popups(root, prof, consent="x, 2026-09-03", tutorials=False)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("popup-refuses-to-invent-an-install", popup_not_installed)

    def popup_outranked():
        root, prof = _fake_instance()
        rival = os.path.join(root, "mods", "Rival", "Scripts")
        os.makedirs(rival)
        open(os.path.join(rival, db.SURVIVAL_SCRIPT), "wb").write(b"\0")
        p = os.path.join(root, "profiles", prof, "modlist.txt")
        open(p, "w", encoding="utf-8", newline="\n").write(
            "#\n+Rival\n+Some Installer Folder Name\n")
        try:
            pre = db.popup_preflight(root, prof)
            assert not pre["survival"]["ok"] and "outranked" in pre["survival"]["why"], pre
            return db.quiet_popups(root, prof, consent="x, 2026-09-03", tutorials=False)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("popup-refuses-to-reorder-for-the-user", popup_outranked)

    def popup_inert_prefs_copy():
        # bShowTutorials belongs to skyrim.ini; SkyrimPrefs's [Interface] owns a
        # DIFFERENT four keys, so a copy there is inert, not an override. Treating
        # it as a winner would refuse the fix that works over a line that does
        # nothing — so this asserts the write happens and the stray is flagged.
        root, prof = _fake_instance()
        p = os.path.join(root, "profiles", prof, "skyrimprefs.ini")
        open(p, "a", encoding="utf-8", newline="\n").write("\n[Interface]\nBSHOWTUTORIALS = 1\n")
        try:
            pre = db.popup_preflight(root, prof)
            assert pre["tutorials"]["home"] is None, pre["tutorials"]
            assert len(pre["tutorials"]["stray"]) == 1, pre["tutorials"]
            assert any("has no effect" in w for w in pre["warnings"]), pre["warnings"]
            rep = db.quiet_popups(root, prof, consent="x, 2026-09-03", survival=False)
            assert rep["changed"] and rep["warnings"], rep
            post = db.popup_preflight(root, prof)
            assert post["tutorials"]["ok"] and post["warnings"], post
            return "wrote the home ini; flagged the inert copy without refusing"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("popup-treats-a-prefs-copy-as-inert-not-a-winner", popup_inert_prefs_copy)

    def popup_unstated_localsettings():
        root, prof = _fake_instance(local_settings="")
        try:
            return db.popup_preflight(root, prof)
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("popup-refuses-to-guess-which-inis-the-game-reads",
                 popup_unstated_localsettings)

    def popup_no_cc():
        root, prof = _fake_instance(with_mod=False, cc=False)
        try:
            pre = db.popup_preflight(root, prof)
            assert pre["survival"]["ok"] and not pre["survival"]["applies"], pre
            return "no Survival CC plugin: reported as inapplicable, not as missing"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("popup-skips-survival-when-the-cc-plugin-is-absent", popup_no_cc)

    # -- the arm's plugin set: a synthetic instance whose plugins carry real
    #    TES4 headers, so the closure is read the way it is read for real --

    def _tes4(masters):
        hedr = struct.pack("<fII", 1.7, 0, 0x800)
        subs = b"HEDR" + struct.pack("<H", len(hedr)) + hedr
        for m in masters:
            z = m.encode("cp1252") + b"\0"
            subs += b"MAST" + struct.pack("<H", len(z)) + z
            subs += b"DATA" + struct.pack("<H", 8) + b"\0" * 8
        return b"TES4" + struct.pack("<IIIHHHH", len(subs), 0, 0, 0, 0, 44, 0) + subs

    def _arm_instance():
        """Base <- Patch <- Dep1; Patch <- Dep2 <- Grand; Base <- Other. Disabling
        Patch must take Dep1, Dep2 and Grand with it and leave Base and Other."""
        root = tempfile.mkdtemp(prefix="dbh-selftest-arm-")
        prof, ref = (os.path.join(root, "profiles", n) for n in ("Arm", "Ref"))
        os.makedirs(prof)
        os.makedirs(ref)
        w = lambda p, s: open(p, "w", encoding="utf-8", newline="\r\n").write(s)
        w(os.path.join(root, "ModOrganizer.ini"),
          "[General]\ngameName=Skyrim Special Edition\n"
          "gamePath=@ByteArray(C:\\\\Games\\\\Nowhere)\nselected_profile=@ByteArray(Ref)\n")
        mods = {"ModA": {"Base.esp": []}, "ModB": {"Patch.esp": ["Base.esp"]},
                "ModC": {"Dep1.esp": ["Patch.esp"], "Dep2.esp": ["Skyrim.esm", "Patch.esp"]},
                "ModD": {"Grand.esp": ["Dep2.esp"], "Other.esp": ["Base.esp"]}}
        for mod, files in mods.items():
            os.makedirs(os.path.join(root, "mods", mod))
            for name, masters in files.items():
                open(os.path.join(root, "mods", mod, name), "wb").write(_tes4(masters))
        plugins = ("# This file was automatically generated by Mod Organizer.\n*Base.esp\n"
                   "*Patch.esp\n*Dep1.esp\n*Dep2.esp\n*Grand.esp\n*Other.esp\n")
        for d in (prof, ref):
            w(os.path.join(d, "modlist.txt"), "#\n+ModD\n+ModC\n+ModB\n+ModA\n")
            w(os.path.join(d, "plugins.txt"), plugins)
        w(os.path.join(prof, "loadorder.txt"),
          "Base.esp\nPatch.esp\nDep1.esp\nDep2.esp\nGrand.esp\nOther.esp\n")
        w(os.path.join(ref, "loadorder.txt"),
          "Base.esp\nPatch.esp\nDep2.esp\nDep1.esp\nGrand.esp\nOther.esp\n")
        return root


    def arm_closure():
        root = _arm_instance()
        try:
            c = db.arm_closure(root, "Arm", ["Patch.esp"])
            want = {"Patch.esp": "requested", "Dep1.esp": "masters Patch.esp",
                    "Dep2.esp": "masters Patch.esp", "Grand.esp": "masters Dep2.esp"}
            assert c["disable"] == want, c["disable"]
            return "Patch + Dep1, Dep2, Grand (transitive); Base and Other untouched"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("arm-closure-read-from-headers", arm_closure)

    def arm_unlisted():
        root = _arm_instance()
        try:
            return db.arm_closure(root, "Arm", ["Nope.esp"])
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("arm-refuses-a-plugin-the-profile-does-not-list", arm_unlisted)

    def arm_no_consent():
        root = _arm_instance()
        try:
            return db.set_arm(root, "Arm", ["Patch.esp"])
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("set-arm-refuses-without-consent", arm_no_consent)

    def not_a_plugin():
        p = os.path.join(tempfile.gettempdir(), f"dbh-selftest-{os.getpid()}.esp")
        open(p, "wb").write(b"not a plugin at all")
        try:
            return db.plugin_masters(p)
        finally:
            os.unlink(p)
    expect_raise("plugin-masters-refuses-a-non-plugin", not_a_plugin)

    def arm_write():
        root = _arm_instance()
        try:
            ppath = os.path.join(root, "profiles", "Arm", "plugins.txt")
            before = open(ppath, "rb").read()
            r = db.set_arm(root, "Arm", ["Patch.esp"], consent="selftest, 2026-09-03",
                           reference_profile="Ref")
            assert (r["enabled_before"], r["enabled_after"]) == (6, 2), r
            assert r["reference"]["only_in_reference"] == ["Dep1.esp", "Dep2.esp", "Grand.esp", "Patch.esp"], r
            raw = open(ppath, "rb").read()       # bytes: text mode would fold the CRLF away
            assert raw.startswith(b"# This file") and b"\r\n" in raw, "header or CRLF lost"
            assert db.enabled_plugins(root, "Arm") == ["Base.esp", "Other.esp"]
            db.restore_plugins(root, "Arm")
            assert open(ppath, "rb").read() == before, "restore not byte-identical"
            return "6 -> 2 enabled, header and CRLF kept, reference diff named, restore identical"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("set-arm-writes-and-restores", arm_write)

    def select_profile_roundtrip():
        root = _arm_instance()
        try:
            ini = os.path.join(root, "ModOrganizer.ini")
            before = open(ini, "rb").read()
            r = db.select_profile(root, "Arm")
            assert r["selected_profile"] == "Arm" and r["was"] == "Ref", r
            assert db.selected_profile(root) == "Arm"
            r2 = db.select_profile(root, restore=True)
            assert r2["byte_identical"] and open(ini, "rb").read() == before
            assert not os.path.exists(ini + db.PROFILE_BAK_SUFFIX), "backup should be gone after restore"
            return "Ref -> Arm -> Ref, byte-identical, backup consumed"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("select-profile-and-restore", select_profile_roundtrip)

    def select_profile_missing():
        root = _arm_instance()
        try:
            return db.select_profile(root, "NoSuchProfile")
        finally:
            shutil.rmtree(root, ignore_errors=True)
    expect_raise("select-profile-refuses-a-missing-profile", select_profile_missing)

    def loadorder_restore():
        root = _arm_instance()
        try:
            r = db.restore_loadorder(root, "Arm", "Ref")
            assert r["changed"] and any("Dep1" in ln for ln in r["diff"]), r
            a = open(os.path.join(root, "profiles", "Arm", "loadorder.txt"), "rb").read()
            b = open(os.path.join(root, "profiles", "Ref", "loadorder.txt"), "rb").read()
            assert a == b
            r2 = db.restore_loadorder(root, "Arm", "Ref")
            assert not r2["changed"]
            return "copied, diff names the moved lines, second call is a no-op"
        finally:
            shutil.rmtree(root, ignore_errors=True)
    check("restore-loadorder-diff", loadorder_restore)

    # -- the crash-log baseline across processes ------------------------------

    def crash_attribution():
        d = tempfile.mkdtemp(prefix="dbh-selftest-obs-")
        crashes = os.path.join(d, "crashes")
        os.makedirs(crashes)
        old = os.path.join(crashes, "Crash 2026-09-01 14-12-06.txt")
        new = os.path.join(crashes, "Crash new.txt")
        open(old, "w").write("x")
        os.utime(old, (time.time() - 4 * 3600, time.time() - 4 * 3600))
        open(new, "w").write("y")
        real_appdata, real_state = db._obs_appdata, db._OBS_STATE
        db._obs_appdata = lambda *parts: os.path.join(d, *parts)
        db._OBS_STATE = os.path.join(d, "obs-session.json")
        saved = {k: db._video.get(k) for k in ("crashes_before", "launched_at", "orig")}
        try:
            # process 1: launch baseline written to the state file
            db._video.update(crashes_before=None, launched_at=None, orig=None)
            db._obs_session_begin(time.time() - 60, {"profile": "Untitled", "collection": "Untitled",
                                                     "raw": {"Profile": "Untitled"}},
                                  before={"Crash 2026-09-01 14-12-06.txt"})
            # process 2: nothing in memory, adopts the file
            db._video.update(crashes_before=None, launched_at=None, orig=None)
            st = db._obs_session_adopt()
            assert st and db._video["orig"]["profile"] == "Untitled", st
            newl, ignored = db._new_crash_logs()
            assert newl == ["Crash new.txt"], (newl, ignored)
            assert ignored and ignored[0][0].startswith("Crash 2026-09-01"), ignored
            # no baseline at all, launch time only: the old log is still not ours
            db._video.update(crashes_before=None, launched_at=time.time() - 60)
            newl2, ignored2 = db._new_crash_logs()
            assert newl2 == ["Crash new.txt"] and "older than" in ignored2[0][1], (newl2, ignored2)
            db._obs_state_clear()
            assert db._obs_state_read() is None
            return "stale log ignored by name in both paths; the fresh one still reported"
        finally:
            db._obs_appdata, db._OBS_STATE = real_appdata, real_state
            db._video.update(saved)
            shutil.rmtree(d, ignore_errors=True)
    check("crash-log-attribution-across-processes", crash_attribution)

    # -- worklist shots: feet and doors ----------------------------------------

    def worklist_feet():
        p = os.path.join(tempfile.gettempdir(), f"dbh-selftest-{os.getpid()}.worklist.json")
        json.dump({"label": "t", "eyeHeight": 120, "cells": [{"cell": "SomeCell", "shots": [
            {"label": "a", "eye": [100, 200, 120], "floorZ": 0, "feet": [100, 200, 0],
             "yaw": 90, "pitch": 0, "doors": ["012345:Skyrim.esm"]},
            {"label": "b", "eye": [0, 0, 100], "look": [0, 100, 100]}]}]}, open(p, "w"))
        try:
            shots = db.worklist_shots(p)
            a, b = shots
            assert a["feet"] == [100.0, 200.0, 0.0] and a["feet_from_file"] and a["doors"] == ["012345:Skyrim.esm"]
            assert db.shot_spot(a) == (100.0, 200.0, 0.0)
            assert b["feet"] == [0.0, 0.0, -20.0] and not b["feet_from_file"] and not b["floor_measured"]
            assert abs(b["yaw_deg"] - 0.0) < 1e-6 and abs(a["yaw"] - 1.5708) < 1e-3
            return "feet from the file or derived (and said which); doors carried; look -> yaw"
        finally:
            os.unlink(p)
    check("worklist-shots-feet-and-doors", worklist_feet)

    # -- worklist spelling: a renderer's worklist reader reads names case-insensitively, so a PascalCase worklist is
    # a worklist; read it the same way, or refuse BY NAME - never 0 shots silently. RED before the fix.
    def wl_file(doc):
        p = os.path.join(tempfile.gettempdir(), f"dbh-selftest-{os.getpid()}-case.worklist.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        return p

    def worklist_pascal():
        p = wl_file({"Label": "t", "EyeHeight": 120, "Cells": [{"Cell": "SomeCell", "Shots": [
            {"Label": "a", "Eye": [100, 200, 120], "FloorZ": 0, "Yaw": 90, "Doors": ["012345:Skyrim.esm"]},
            {"Label": "b", "Eye": [0, 0, 100], "Look": [0, 100, 100]}]}]})
        try:
            a, b = db.worklist_shots(p)
            assert a["label"] == "a" and a["cell"] == "SomeCell" and a["doors"] == ["012345:Skyrim.esm"]
            assert a["floorZ"] == 0.0 and a["floor_measured"] and abs(b["yaw_deg"]) < 1e-6
            return "PascalCase worklist read case-insensitively, as a renderer reads it"
        finally:
            os.unlink(p)
    check("worklist-shots-pascalcase-read", worklist_pascal)

    def worklist_mixed():
        p = wl_file({"cells": [{"cell": "C", "Shots": [{"label": "a", "eye": [0, 0, 100], "yaw": 0}]}]})
        try:
            got = db.worklist_shots(p)
            assert [s["label"] for s in got] == ["a"], got
            return "a cell spelling Shots gives its shot"
        finally:
            os.unlink(p)
    check("worklist-shots-mixed-spelling-read", worklist_mixed)

    # Each refusal fixture carries a drivable shot elsewhere, so the 0-shots rule cannot answer for it.
    one = {"cell": "C", "shots": [{"label": "a", "eye": [0, 0, 100], "yaw": 0}]}
    for name, doc in (("worklist-shots-no-shots-list-refused", {"cells": [one, {"cell": "D", "views": []}]}),
                      ("worklist-shots-two-spellings-refused",
                       {"cells": [one], "Cells": [{"Cell": "D", "Shots": [{"Label": "b", "Eye": [0, 0, 100], "Yaw": 0}]}]}),
                      ("worklist-shots-zero-shots-refused", {"label": "x", "status": "refused", "cells": []})):
        p = wl_file(doc)
        try:
            expect_raise(name, lambda: db.worklist_shots(p))
        finally:
            os.unlink(p)


# ------------------------------------------------------------- video half --

def video_live(args):
    print("— OBS session-video checks (no game needed; OBS closed) —", flush=True)
    if db._pids_of("obs64.exe"):
        report("obs-closed-precondition", "FAIL", "OBS is running; close it first")
        return
    try:
        found = db.obs_find()
        report("obs-found", "PASS", f"{found['exe']} via {found['how']}")
    except db.HarnessError as e:
        report("obs-found", "SKIP", str(e)[:200])
        return
    out = tempfile.mkdtemp(prefix="dbh-video-")
    expect_raise("mark-without-session-refused", lambda: db.video_mark("x"))
    # the policy precondition: no confirmed policy, no recording
    db._video["policy"] = None
    expect_raise("start-without-confirmed-policy-refused",
                 lambda: db.video_start(out, label="selftest", hook_limit=1,
                                        allow_display=True, require_capture=False))
    db.video_configure(policy={"confirmed_by": "selftest (synthetic, not a user)"})
    s = check("video-setup", lambda: db.video_setup())
    if s is None:
        return
    st = check("video-start-no-capture-reported",
               lambda: db.video_start(out, label="selftest", hook_limit=3,
                                      allow_display=True, require_capture=False))
    if st is None:
        try:
            db.obs_close()
        except Exception as e:  # noqa: BLE001
            report("obs-close-after-failed-start", "FAIL", repr(e))
        return
    if st.get("mode") == "none":
        report("no-capture-is-reported-not-hidden", "PASS", "mode: none in the start record")
    for k in range(3):
        time.sleep(1.5)
        check(f"video-mark-{k}", lambda: db.video_mark(f"selftest {k}")["video_ms"])
    r = check("video-stop-playable", lambda: db.video_stop())
    expect_raise("stop-with-nothing-recording-refused", lambda: db.video_stop())
    if r and db._ffmpeg():
        def verify():
            v = db.video_verify_marks(r["path"])
            return (f"offset {v['offset_ms']} ms, jitter "
                    f"{(v['calibration'] or {}).get('jitter_ms')} ms, {len(v['rows'])} marks")
        check("video-marks-verified-against-file", verify)
    elif r:
        report("video-marks-verified-against-file", "SKIP", "no ffmpeg (DBH_FFMPEG)")
    c = check("obs-close-clean", lambda: db.obs_close())
    if c is not None:
        report("obs-no-crash-log", "PASS" if not c["crash_logs"] else "FAIL", str(c["crash_logs"]))
    for f in os.listdir(out):
        try:
            os.unlink(os.path.join(out, f))
        except OSError:
            pass
    try:
        os.rmdir(out)
    except OSError:
        pass


# --------------------------------------------------------------- live half --

def live(args):
    print("— live checks (game at the MAIN MENU) —", flush=True)
    log = db.Log("selftest-log.jsonl")

    h = check("health-answers", lambda: db.health_check())
    if h is None:
        report("everything-else", "SKIP", "no server — start the game first")
        return
    log.rec(step="health", h=h)

    expect_raise("wrong-exe-refused",
                 lambda: db.health_check(expect_exe="DefinitelyNotAGame"))

    if not check("wait-ready", lambda: db.wait_ready(limit=120)):
        return

    def version_recorded():
        # which DevBench measured this run must be in the health record, as a
        # version string once the main menu is up — never a bare None
        v = db.health_check(log=log).get("devbenchVersion")
        assert isinstance(v, str) and v.count(".") >= 1 and v[0].isdigit(), f"devbenchVersion={v!r}"
        return f"DevBench {v}"
    check("health-records-devbench-version", version_recorded)

    if not check("main-menu-precondition", db.require_main_menu):
        return

    # -- new game, and the refusals that protect the fresh-game rule --------
    cell_a = check("new-game-at-cell", lambda: db.new_game_at_cell(args.cell_a))
    if cell_a != args.cell_a:
        report("everything-else", "SKIP", "no fresh game to test against")
        return
    expect_raise("second-new-game-refused",
                 lambda: db.new_game_at_cell(args.cell_a))
    expect_raise("new-game-at-ref-refused-in-game",
                 lambda: db.new_game_at_ref("0x0000434E"))

    check("unpause-proves-clock", lambda: db.assert_running())
    p_a = db.pos(db.PLAYER)
    log.rec(step="start", cell=cell_a, player=p_a)

    # -- console contract ----------------------------------------------------
    def read_contract():
        r = db.exec_read("player.getpos x")
        assert isinstance(r, list) or db.failed(r), f"ambiguous return: {r!r}"
        assert not isinstance(r, list) or r, "empty list would be ambiguous"
        return "lines or explicit CALL-FAILED, never a bare nothing"
    check("exec-read-contract", read_contract)

    # -- placement postconditions -------------------------------------------
    check("marker-readback",
          lambda: db.marker(p_a[0] + 60, p_a[1], p_a[2] + 5))
    expect_raise("bogus-spawn-refused",
                 lambda: db.spawn("0x0DEADBEE", *p_a))
    guard = check("spawn-guard", lambda: db.spawn(GUARD_BASE, *p_a))

    if guard:
        drift = check("prove-static",
                      lambda: db.prove_static(guard, seconds=30, gap=5.0))
        if drift and drift["drift"] > 100:
            report("prove-static-drift-note", "FAIL",
                   f"guard drifted {drift['drift']} u — wrong base for a walker?")

        # -- a real commanded walk, arrival by position ----------------------
        def walk_somewhere():
            last = None
            for dx, dy in ((0, 300), (0, -300), (300, 0), (-300, 0)):
                try:
                    db.move_within_cell(p_a[0] + dx, p_a[1] + dy, p_a[2])
                except db.HarnessError as e:
                    last = f"direction ({dx},{dy}) unplaceable: {e}"
                    continue
                w = db.walk_until(guard, db.PLAYER, attempts=2, limit=45,
                                  log=log, tag=f"selftest-{dx}-{dy}")
                if w["arrived"]:
                    db.move_within_cell(*p_a)
                    return f"arrived, {w['attempts']} attempt(s), path {w['total_path']} u"
                last = f"({dx},{dy}): arrived={w['arrived']} closest={w['closest']}"
            raise AssertionError(f"no direction produced an arrival; last: {last}")
        check("walk-until-arrives", walk_somewhere)

    # -- runtime formid ------------------------------------------------------
    expect_raise("runtime-formid-unknown-plugin-refused",
                 lambda: db.runtime_formid("0x123456", "NotARealPlugin.esp"))
    check("runtime-formid-verified-by-position",
          lambda: db.runtime_formid("0x000014", "Skyrim.esm",
                                    expect_pos=db.pos(db.PLAYER)))

    # -- deliberately paused game -------------------------------------------
    def paused_game():
        db.post("menu", {"action": "open", "name": "Journal Menu"})
        time.sleep(2)
        m = db.post("menu", {"action": "list"})
        stuck = [x for x in (m.get("openMenus") or []) if x not in db.BENIGN_MENUS]
        if not stuck:
            report("paused-game-detected", "SKIP",
                   f"menu open did not take (openMenus={m.get('openMenus')})")
            return None
        ok, hours = db.running(samples=3, gap=1.5)
        assert not ok, f"clock advanced with {stuck} open: {hours}"
        ok2, hours2 = db.unpause(strict=True)
        assert ok2, f"unpause failed: {hours2}"
        report("paused-game-detected", "PASS",
               f"{stuck} froze the clock; unpause proved recovery by the clock")
        return None
    try:
        paused_game()
    except Exception as e:
        report("paused-game-detected", "FAIL", repr(e))

    # -- deliberately unloaded actor: travel away, then refuse to score ------
    db.exec_console(f"coc {args.cell_b}", settle=3)
    t0 = time.time()
    while time.time() - t0 < 120 and db.loaded() != args.cell_b:
        time.sleep(3)
    time.sleep(6)
    db.clear_modals(6)
    if db.loaded() != args.cell_b:
        report("travel-to-cell-b", "FAIL", f"loaded()={db.loaded()}")
        return
    p_b = db.pos(db.PLAYER)
    log.rec(step="cell-b", player=p_b)

    def unloaded_refusal():
        # The trap this guards: a far persistent NPC READS BACK a position
        # (its stored placement) and PathToReference on it returns a clean
        # False with zero movement — a false UNREACHABLE unless refused.
        if db.is_3d_loaded(FAR_ACHR) is True:
            report("unloaded-actor-refused-not-scored", "SKIP",
                   f"{FAR_ACHR} unexpectedly 3D-loaded here — nothing to test")
            return None
        w = db.walk_until(FAR_ACHR, db.PLAYER, attempts=2, limit=30)
        assert w["arrived"] is None and w["actor_unloaded"], \
            f"scored a non-3D-loaded actor: {w['arrived']!r} / {w['actor_unloaded']}"
        report("unloaded-actor-refused-not-scored", "PASS",
               f"pos reads {db.pos(FAR_ACHR)} yet refused: arrived=None ({w.get('why')})")
        return None
    try:
        unloaded_refusal()
    except Exception as e:
        report("unloaded-actor-refused-not-scored", "FAIL", repr(e))

    check("goto-cell-same-cell-arm",
          lambda: db.goto_cell(args.cell_b, p_b[0] + 40, p_b[1], p_b[2]))

    # -- the deliberate cross-cell setpos: the fall must be CAUGHT -----------
    if args.skip_danger:
        report("cross-cell-setpos-caught", "SKIP", "--skip-danger")
    else:
        db.god_mode(log=log, note="selftest fall protection ON")   # survive layer
        expect_raise("cross-cell-setpos-caught",
                     lambda: db.move_within_cell(p_b[0] + 20000, p_b[1], p_b[2]))
        check("recover-after-fall",
              lambda: db.goto_cell(args.cell_b, *p_b))
        db.god_mode(log=log, note="selftest fall protection OFF")

    # -- cross-cell travel back; the persistent guard must reload ------------
    check("goto-cell-cross-cell-arm", lambda: db.goto_cell(args.cell_a, *p_a))
    if guard:
        def guard_readable():
            p = db.pos(guard)
            assert p is not None, "spawned clone no longer resolves after round-trip travel"
            return f"clone still resolves, at {p}"
        check("spawned-clone-survives-travel", guard_readable)




def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int)
    ap.add_argument("--runtime-json")
    ap.add_argument("--shot-dir")
    ap.add_argument("--cell-a", default="WhiterunDragonsreach")
    ap.add_argument("--cell-b", default="WhiterunBanneredMare")
    ap.add_argument("--offline-only", action="store_true")
    ap.add_argument("--skip-danger", action="store_true",
                    help="skip the deliberate fall-through-the-world check")
    ap.add_argument("--game-pid", type=int, help="independently confirmed game PID to authorize")
    ap.add_argument("--teardown", action="store_true",
                    help="shut the game down at the end")
    ap.add_argument("--video", action="store_true",
                    help="also run the OBS session-video half (OBS closed, no game needed)")
    ap.add_argument("--video-only", action="store_true",
                    help="run only the offline checks and the OBS session-video half")
    args = ap.parse_args()
    if args.offline_only and (args.video or args.video_only or args.game_pid or args.teardown):
        ap.error("--offline-only cannot be combined with live operations")
    if args.video_only and (args.game_pid or args.teardown):
        ap.error("--video-only cannot be combined with game control")
    if not (args.offline_only or args.video_only) and not args.game_pid:
        ap.error("live checks require --game-pid PID for the operator-approved game")
    db.configure(port=args.port, runtime_json=args.runtime_json,
                 shot_dir=args.shot_dir, recording="selftest")

    # Only temporary files are used by offline(). Simulate an idle inventory
    # for those instances, including when a real MO2 is open elsewhere.
    from unittest.mock import patch
    with patch.object(db, "_exe_running", return_value=[]), patch.object(db, "_mo2_processes", return_value=[]), \
            patch.object(db, "_lock_tool", return_value=None):
        offline()
    if args.video or args.video_only:
        try:
            video_live(args)
        finally:
            if db._video.get("proc"):
                check("obs-close-after-interruption", db.obs_close)
    if not (args.offline_only or args.video_only):
        if check("attach-game", lambda: db.attach_game(args.game_pid)):
            try:
                live(args)
            finally:
                if args.teardown:
                    check("teardown", db.teardown)

    fails = [r for r in RESULTS if r[1] == "FAIL"]
    skips = [r for r in RESULTS if r[1] == "SKIP"]
    # The tallies are the point here: passes, failures and SKIPS stay three different
    # things, so history never reads a skipped check as a passing one.
    with _run("dbharness-selftest", stage_source="counted") as _r:
        _r.feature("checks", len(RESULTS), "checks", at="final")
        _r.stage("checks", "harness self-test", total=len(RESULTS), unit="checks")
        _r.progress(len(RESULTS))
        _r.tally(ok=len(RESULTS) - len(fails) - len(skips), failed=len(fails), skipped=len(skips))
        if fails:
            _r.refuse(f"{len(fails)} check(s) failed", exit_code=1)
    print(f"\n{len(RESULTS)} checks: {len(RESULTS) - len(fails) - len(skips)} pass, "
          f"{len(fails)} fail, {len(skips)} skip", flush=True)
    for name, _, detail in fails:
        print(f"  FAIL {name}: {detail}", flush=True)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
