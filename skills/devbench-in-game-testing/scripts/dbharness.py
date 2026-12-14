#!/usr/bin/env python3
"""dbharness — the shared client for driving Skyrim through DevBench.

One file, stdlib only. Import it from a run script instead of rebuilding a
client: three sessions (2026-08-31 npc-positioning, 2026-09-01 line-of-sight,
2026-09-01 revalidation) each rebuilt this and each re-derived at least one
gotcha the previous session had already paid for. This module is where those
lessons are ENFORCED rather than documented.

Two failure styles, on purpose:

  * SETUP mutations (new game, placement, spawn, teardown) raise HarnessError
    when their postcondition fails. A broken setup must stop the run — every
    measurement taken after one is a plausible-looking wrong number.
  * MEASUREMENT reads return an explicit marker ({"CALL-FAILED": why},
    arrived=None) and NEVER a bare None for "it failed". A helper that returns
    None for both "the call failed" and "the answer is nothing" turns a stalled
    VM into a plausible null result. `pos()` is the one exception: its None
    means exactly "not loaded", which is an answer, and callers must treat it
    as such.

On a failed postcondition the module also captures a native screenshot named
after the failure (when a shot directory is configured), so the picture exists
before anyone decides whether to look at it.

Connection: set DEVBENCH_PORT, or DEVBENCH_RUNTIME_JSON to the game's
Data/SKSE/Plugins/devbench/runtime.json, or call configure(). Otherwise the
%LOCALAPPDATA%/devbench/se/runtime.json mirror (DevBench 1.18.1+), else 8920.
For Skyrim VR, configure(runtime="vr") or DEVBENCH_RUNTIME=vr switches the
mirror folder to `vr`, the default port to 8921 and the game's executable to
SkyrimVR.exe; the `headless VR` section runs it on SteamVR's null driver.

Extending this module: nothing goes in without a postcondition and a dated
note of what it was verified against. An unverified helper in a shared module
is worse than a one-off in a run directory, because the next session will
trust it.

Provenance: helpers are generalized from run scripts that exercised them
against a live game; each docstring says which. The assembled module is
exercised by selftest.py in this directory — failure paths included.
"The lab" in a docstring is the scratch MO2 test instance those runs used.

Machine settings (OBS and ffmpeg locations, the confirmed recording policy)
come from the `video` block of the JSON file DBH_CONFIG names; see
references/configuration.md. Waits are logged through runlog.py beside this
file unless DBH_RUNLOG_PY names another adapter or says `off`; see
references/run-logging-adapter.md. Nothing here reads another project's
checkout.

Session video: the `video (OBS)` section at the end records the whole
session through OBS Studio over its bundled websocket (video_setup /
video_start / video_mark / video_stop / obs_close), with a burned-in label
and colour-coded mark square that video_verify_marks() proves against the
file, and game_fps() reads the game's frame rate off /api/health. Still
stdlib-only; frame reads shell out to an ffmpeg binary (DBH_FFMPEG).
"""
import base64
import difflib
import functools
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import statistics
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

PLAYER = "0x00000014"
XMARKER = "0x0000003B"          # Static XMarker, 00003B:Skyrim.esm
CALL_FAILED = "CALL-FAILED"

# Menus that do NOT pause the game. Everything else in `openMenus` does, and a
# paused game answers every query with frozen data.
BENIGN_MENUS = {"HUD Menu", "Cursor Menu"}

ARRIVED = 120.0     # u. A commanded actor stops AT the target, not on it; measured
                    # arrivals cluster at 26-36 u and non-arrivals at 900-1600 u
                    # (2026-09-01), so nothing sits near this line.


class HarnessError(RuntimeError):
    """A setup postcondition failed. Do not measure past one of these."""


# ------------------------------------------------------------------ run log --
#
# 2026-12-13: offline tests cover process identity, adapter faults, restoration,
# travel and evidence checks. No live revalidation of these changes.
#
# On by default since 2026-12-04. Launch, wait_ready, wait_loaded and teardown each open a run
# on a run-logging adapter, so a driver that has gone quiet for four minutes can
# still say what it is waiting for and how long it has waited. The adapter is
# runlog.py beside this file. DBH_RUNLOG_PY names another one (any Python file
# exposing a `Run` class with the methods used here), or says `off`. The
# interface is in references/run-logging-adapter.md. Nothing is looked for
# anywhere else.
#
# Three deliberate limits:
#   * The game and OBS are EXTERNAL and opaque. Their runs are labelled
#     `external-opaque`: they report their own stage, elapsed time and poll
#     count, and say plainly that internal progress is unavailable. Nothing here
#     invents a percentage for a game load.
#   * Instrumentation must not change experiment timing, the camera, or cleanup.
#     Inside a sample loop only a THROTTLED liveness call is made, never one per
#     poll, and every runlog call is wrapped so a store failure cannot take a
#     measurement down.
#   * If logging is off, or the adapter cannot be loaded, every call here
#     becomes a no-op and the harness behaves exactly as it does without one. A
#     timing log is never worth a failed experiment. runlog_status() says which
#     of those happened, so "no timings" is never mistaken for "logging is on".
_BUNDLED_RUNLOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runlog.py")
_runlog_state = {"path": None, "loaded": False, "source": None, "why": "not loaded yet"}


def _load_runlog():
    """Load the run-logging adapter and record what happened in _runlog_state.
    Postcondition: the returned module has a callable `Run`, or None is
    returned and `why` says in one sentence why logging is off. (The bundled
    default was verified offline 2026-12-04: a harness wait leaves one record
    in a temporary store. Not yet exercised against a running game.)"""
    import importlib.util
    cand = (os.environ.get("DBH_RUNLOG_PY") or "").strip()
    if cand.lower() == "off":
        _runlog_state.update(path=None, loaded=False, source=None,
                             why="DBH_RUNLOG_PY is `off`")
        return None
    source = "DBH_RUNLOG_PY" if cand else "bundled"
    path = cand or _BUNDLED_RUNLOG
    _runlog_state.update(path=path, loaded=False, source=source, why=None)
    if not os.path.isfile(path):
        _runlog_state["why"] = ("the file DBH_RUNLOG_PY names does not exist" if cand else
                                "DBH_RUNLOG_PY is not set and no runlog.py is beside the harness")
        return None
    try:
        spec = importlib.util.spec_from_file_location("dbharness_runlog_adapter", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        _runlog_state["why"] = "the adapter failed to load: %s: %s" % (type(e).__name__, e)
        return None
    if not callable(getattr(mod, "Run", None)):
        _runlog_state["why"] = "the adapter has no callable `Run`"
        return None
    _runlog_state.update(loaded=True, why=None)
    return mod


_RUNLOG = _load_runlog()


def runlog_status():
    """Whether a run-logging adapter is in use: {"path", "loaded", "source",
    "why"}. `source` is "bundled" (runlog.py beside this file),
    "DBH_RUNLOG_PY", or None when logging was turned off. `why` is the reason
    logging is off, or None when an adapter is loaded. Read at import; an
    adapter is never required. last_error records the latest failed call."""
    return dict(_runlog_state)


class _SafeRun:
    """No adapter failure may interrupt a chain or hide the driver's exception."""

    def __init__(self, adapter, *args, **kwargs):
        self._target = None
        self.run_id = None
        if adapter is not None:
            try:
                self._target = adapter.Run(*args, **kwargs)
                self.run_id = getattr(self._target, "run_id", None)
            except Exception as e:
                self._error("Run", e)

    def _error(self, method, exc):
        _runlog_state["last_error"] = f"{method}: {type(exc).__name__}"

    def _call(self, method, *args, **kwargs):
        if self._target is not None:
            try:
                getattr(self._target, method)(*args, **kwargs)
            except Exception as e:
                self._error(method, e)
        return self

    def __getattr__(self, name):
        return lambda *a, **kw: self._call(name, *a, **kw)

    def __enter__(self):
        return self._call("__enter__")

    def __exit__(self, *args):
        self._call("__exit__", *args)
        return False


class _op:
    """Open a run for one harness operation. Never raises: an operation that
    cannot be logged still runs."""

    def __init__(self, name, stage_source="external-opaque", **kw):
        self.name, self.stage_source, self.kw = name, stage_source, kw
        self._last_liveness = 0.0

    def __enter__(self):
        self.run = _SafeRun(_RUNLOG, "dbharness." + self.name,
                            stage_source=self.stage_source, **self.kw)
        return self

    def alive(self, note=None, every=15.0):
        """A throttled liveness beat for a polling loop. Never touches processed
        work: a game that is loading is alive and doing nothing we can count, and
        that distinction is the whole point of the pair."""
        now = time.time()
        if now - self._last_liveness < every:
            return
        self._last_liveness = now
        self.run.liveness(note)

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.run.complete()
        elif issubclass(exc_type, HarnessError):
            self.run.refuse(str(exc))
        else:
            self.run.fail("%s: %s" % (exc_type.__name__, exc))
        return False        # never swallow the caller's exception


# ------------------------------------------------------------ configuration --

_cfg = {"base": None, "shot_dir": None, "recording": "dbharness", "runtime": None}

# What differs between DevBench's two runtimes: the game's executable, DevBench's default port, and the
# folder under %LOCALAPPDATA%\devbench that holds its runtime.json mirror. (The `vr` row was read off a
# running Skyrim VR 1.4.15 with DevBench 1.39.0, 2026-12-07.)
RUNTIMES = {
    "se": {"exe": "SkyrimSE.exe", "port": 8920, "mirror": "se", "vr": False},
    "vr": {"exe": "SkyrimVR.exe", "port": 8921, "mirror": "vr", "vr": True},
}


def _runtime_name(name):
    key = str(name).strip().lower()
    if key not in RUNTIMES:
        raise HarnessError(f"unknown runtime {name!r}: expected one of {sorted(RUNTIMES)}")
    return key


def runtime_selected():
    """The runtime a driver chose, by configure(runtime=) or DEVBENCH_RUNTIME, or None when it chose none."""
    if _cfg.get("runtime"):
        return _cfg["runtime"]
    env = (os.environ.get("DEVBENCH_RUNTIME") or "").strip()
    return _runtime_name(env) if env else None


def runtime():
    """`se` (flat Special or Anniversary Edition, the default) or `vr`."""
    return runtime_selected() or "se"


def game_exe():
    """The executable name of the selected runtime's game."""
    return RUNTIMES[runtime()]["exe"]


def configure(port=None, runtime_json=None, shot_dir=None, recording=None, runtime=None):
    """Point the module at a DevBench server and (optionally) a directory for
    failure screenshots. Environment fallbacks for the server: DEVBENCH_PORT,
    DEVBENCH_RUNTIME_JSON. The shot directory has no environment fallback:
    pass it here or per call.

    `runtime` ("se" or "vr"; DEVBENCH_RUNTIME is its environment fallback) says
    which game this driver means. It sets the mirror folder and default port
    base_url() falls back to, the executable teardown() and the window helpers
    look for, what health_check() expects, and whether launch() minimizes the
    window. An unknown name is refused. (Added 2026-12-07 and used that day
    for three launches of Skyrim VR 1.4.15 with DevBench 1.39.0: the port came
    from the `vr` mirror, health_check() and teardown() needed no arguments,
    and the window stayed up.)"""
    if runtime is not None:
        _cfg["runtime"] = _runtime_name(runtime)
        _cfg["base"] = None             # resolved again, against this runtime's mirror and port
    if port:
        _cfg["base"] = f"http://127.0.0.1:{int(port)}"
    elif runtime_json:
        _cfg["base"] = "http://127.0.0.1:{}".format(
            json.loads(Path(runtime_json).read_text(encoding="utf-8-sig"))["port"])
    if shot_dir:
        _cfg["shot_dir"] = shot_dir
    if recording:
        _cfg["recording"] = recording


def base_url():
    if _cfg["base"]:
        return _cfg["base"]
    port = os.environ.get("DEVBENCH_PORT")
    _cfg["base_from_mirror"] = False
    if not port:
        rj = os.environ.get("DEVBENCH_RUNTIME_JSON")
        if not rj and os.environ.get("LOCALAPPDATA"):
            # DevBench 1.18.1+ mirrors runtime.json to %LOCALAPPDATA%\devbench\se\
            # (`vr` for Skyrim VR), which Mod Organizer's VFS does not redirect into
            # overwrite/. It is the LAST server's port until a new server rewrites
            # it, so wait_ready() re-reads it while the connection is refused.
            rj = os.path.join(os.environ["LOCALAPPDATA"], "devbench",
                              RUNTIMES[runtime()]["mirror"], "runtime.json")
            _cfg["base_from_mirror"] = True
        if rj and os.path.exists(rj):
            try:
                port = json.loads(Path(rj).read_text(encoding="utf-8-sig")).get("port")
            except Exception:
                port = None
    _cfg["base"] = f"http://127.0.0.1:{port or RUNTIMES[runtime()]['port']}"
    return _cfg["base"]


# ----------------------------------------------------------------- plumbing --

def post(tool, args, timeout=600):
    """POST /api/tool/<tool>. DevBench returns a JSON body with the reason on
    HTTP errors; surface it rather than letting a status code stand in for an
    answer. (Verified 2026-08-31.)"""
    req = urllib.request.Request(
        f"{base_url()}/api/tool/{tool}",
        data=json.dumps(args).encode(),
        headers={"content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return {"_httpError": e.code, **json.loads(body)}
        except Exception:
            return {"_httpError": e.code, "_body": body}
    except OSError as e:
        return {"_httpError": None, "_transport": repr(e)}


def get(path, timeout=10):
    with urllib.request.urlopen(f"{base_url()}{path}", timeout=timeout) as r:
        return json.load(r)


def unwrap(resp):
    """Step list from either a scenario 'run' or 'status' response. `status`
    NESTS the run under `result`; a parser written against the `run` shape
    yields zero samples silently. (Verified 2026-08-31.)"""
    if isinstance(resp, dict) and isinstance(resp.get("result"), dict):
        inner = resp["result"]
        if "results" in inner:
            return inner["results"]
    return resp.get("results", []) if isinstance(resp, dict) else []


def papyrus(script, fn, form=None, args=None, timeout_ms=8000, http_timeout=None):
    a = {"action": "call", "script": script, "function": fn, "timeoutMs": timeout_ms}
    if form:
        a["self"] = {"form": form}
    if args is not None:
        a["args"] = args
    return post("papyrus", a, timeout=http_timeout or (timeout_ms / 1000 + 30))


def ret(script, fn, form=None, args=None, timeout_ms=8000):
    """The returned value, or {"CALL-FAILED": why} — never a silent None."""
    r = papyrus(script, fn, form, args, timeout_ms)
    if _reply_ok(r) and "returned" in r and r.get("called", True) is True:
        return r["returned"]
    if not isinstance(r, dict):
        return {CALL_FAILED: r}
    why = {k: r.get(k) for k in ("error", "_httpError", "message") if k in r}
    return {CALL_FAILED: why or r}


def failed(v):
    return isinstance(v, dict) and CALL_FAILED in v


# ---------------------------------------------------- failure hook + capture --

def shot(checkpoint, out_dir=None, variant="default", timeout_ms=25000):
    """Capture a frame into out_dir (or the configured shot dir). Uses
    kind='auto' with allowNative so it works with or without a registered
    capture provider. A native frame arrives `inconclusive` with the HUD
    burned in — a visual aid, never a verdict; never read `passed` off one.
    (Native path verified 2026-09-01; provider path per devbench-screenshots.)"""
    out = out_dir or _cfg["shot_dir"]
    if not out:
        return {CALL_FAILED: "no shot directory configured"}
    # DevBench resolves a relative folder against the game's directory, which MO2 maps into overwrite/Root.
    out = os.path.abspath(out)
    return post("capture", {
        "kind": "auto", "allowNative": True, "checkpointId": checkpoint,
        "variant": variant, "recording": _cfg["recording"], "outDir": out,
        "timeoutMs": timeout_ms, "cleanup": False,
    }, timeout=timeout_ms / 1000 + 30)


def _fail(msg, checkpoint=None):
    """Capture evidence, then raise. The frame is named after the failure so
    it exists before anyone decides whether to read it."""
    note = ""
    if checkpoint:
        try:
            s = shot(f"fail-{checkpoint}")
        except Exception as e:
            s = {CALL_FAILED: repr(e)}
        ok = isinstance(s, dict) and not failed(s) and "_httpError" not in s
        note = (" [failure frame captured: fail-%s]" % checkpoint if ok
                else " [no failure frame: %s]" % json.dumps(s, default=str)[:200])
    raise HarnessError(msg + note)


# ---------------------------------------------------------------- lifecycle --

def health(timeout=10):
    return get("/api/health", timeout=timeout)


# One driver owns one session. A pid alone cannot distinguish a recycled id.
_session = {}


def _process_identity(pid, *, terminate=None, observe=None):
    """Read pid, creation ticks, image and parent from one live Windows handle.
    Return None only for an exited process. Force only on that same checked handle."""
    import ctypes as ct
    from ctypes import wintypes as wt
    if type(pid) is not int or not 0 < pid <= 0xffffffff:
        raise HarnessError(f"invalid process id {pid!r}")
    k = ct.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wt.HANDLE
    # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION [| PROCESS_TERMINATE]
    h = wt.HANDLE(k.OpenProcess(0x101000 | int(terminate is not None), False, wt.DWORD(pid)))
    if not h:
        code = ct.get_last_error()
        if code == 87:  # ERROR_INVALID_PARAMETER: no such process
            return None
        raise HarnessError(f"cannot open pid {pid}: Windows error {code}")
    try:
        wait = k.WaitForSingleObject(h, 0)
        if wait == 0:
            return None
        times = [ct.c_ulonglong() for _ in range(4)]
        path = ct.create_unicode_buffer(32768)
        n = wt.DWORD(len(path))
        # PROCESS_BASIC_INFORMATION ends in UniqueProcessId and InheritedFromUniqueProcessId.
        info = (ct.c_size_t * 6)()
        if (wait != 258 or not k.GetProcessTimes(h, *(ct.byref(t) for t in times))
                or not k.QueryFullProcessImageNameW(h, 0, path, ct.byref(n))
                or ct.WinDLL("ntdll").NtQueryInformationProcess(h, 0, info, ct.sizeof(info), None)
                or info[4] != pid):
            raise HarnessError(f"cannot establish identity of pid {pid}")
        identity = {"pid": pid, "created": times[0].value, "exe": os.path.basename(path.value),
                    "parent": info[5]}
        if observe is not None:
            observe(k, h, identity)
        if terminate is not None:
            if identity != terminate:
                raise HarnessError(f"pid {pid} changed identity before termination")
            if not k.TerminateProcess(h, 1):
                raise HarnessError(f"termination of pid {pid} failed: Windows error {ct.get_last_error()}")
        return identity
    finally:
        k.CloseHandle(h)


_SKSE_LOADERS = {"skse64_loader.exe", "sksevr_loader.exe"}


def _loader_pids(parent):
    """Candidate SKSE children only. A snapshot never proves process identity."""
    import ctypes as ct
    from ctypes import wintypes as wt

    class Entry(ct.Structure):  # PROCESSENTRY32W
        _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD),
                    ("heap", ct.c_size_t), ("module", wt.DWORD), ("threads", wt.DWORD),
                    ("parent", wt.DWORD), ("priority", wt.LONG), ("flags", wt.DWORD),
                    ("exe", wt.WCHAR * 260)]

    k = ct.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snapshot = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snapshot == wt.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        entry = Entry()
        entry.size = ct.sizeof(entry)
        found = []
        more = k.Process32FirstW(wt.HANDLE(snapshot), ct.byref(entry))
        while more:
            if entry.parent == parent and entry.exe.casefold() in _SKSE_LOADERS:
                found.append(entry.pid)
            more = k.Process32NextW(wt.HANDLE(snapshot), ct.byref(entry))
        return found
    finally:
        k.CloseHandle(wt.HANDLE(snapshot))


def _watch_loader(launcher, evidence, timeout=300):
    """Retain a short-lived loader's exact lifetime from one Windows handle.

    The SE loader exited before the first health reply on 2026-12-14. Missing
    the loader still requires live ancestry or an explicit attach_game(pid).
    """
    import ctypes as ct

    deadline = time.monotonic() + timeout

    def active():
        return (_session.get("loader_watch") is evidence and not _session.get("game")
                and time.monotonic() < deadline)

    def observe(k, handle, identity):
        if (identity["exe"].casefold() not in _SKSE_LOADERS or identity["parent"] != launcher["pid"]
                or identity["created"] < launcher["created"]
                or _process_identity(launcher["pid"]) != launcher):
            return
        while active():
            status = k.WaitForSingleObject(handle, 100)
            if status == 258:  # WAIT_TIMEOUT
                continue
            times = [ct.c_ulonglong() for _ in range(4)]
            if status == 0 and k.GetProcessTimes(handle, *(ct.byref(t) for t in times)):
                if times[0].value == identity["created"] and times[1].value > identity["created"]:
                    evidence["loader"] = dict(identity, exited=times[1].value)
            return

    try:
        while active() and "loader" not in evidence:
            for pid in _loader_pids(launcher["pid"]):
                _process_identity(pid, observe=observe)
            if "loader" not in evidence:
                time.sleep(0.04)
    except (OSError, HarnessError) as e:
        evidence["error"] = str(e)


def _start_loader_watch(launcher):
    import threading
    evidence = {}
    _session["loader_watch"] = evidence
    threading.Thread(target=_watch_loader, args=(launcher, evidence), daemon=True,
                     name="DevBench SKSE observer").start()


def _descendant(game, launcher):
    """Require live ancestry or a verified SKSE lifetime spanning creation of the game."""
    child = game
    seen = set()
    while child and child["pid"] not in seen:
        if child == launcher:
            return True
        seen.add(child["pid"])
        if not child["parent"] or child["created"] < launcher["created"]:
            break
        parent = _process_identity(child["parent"])
        if not parent and child is game and launcher == _session.get("launcher"):
            loader = _session.get("loader_watch", {}).get("loader")
            return bool(loader and loader["pid"] == game["parent"]
                        and loader["exe"].casefold() in _SKSE_LOADERS
                        and loader["parent"] == launcher["pid"]
                        and launcher["created"] <= loader["created"] <= game["created"] < loader["exited"]
                        and _process_identity(launcher["pid"]) == launcher)
        if not parent or parent["created"] > child["created"]:
            break
        child = parent
    return False


def _game_live(game):
    current = _process_identity(game["pid"])
    if current and current != game:
        raise HarnessError(f"game pid {game['pid']} has been reused, refusing control")
    return current is not None


def _check_game_alive():
    if _session.get("game"):
        if not _game_live(_session["game"]):
            raise HarnessError("the recorded game exited during the wait")
    elif _session.get("launcher"):
        launcher = _session["launcher"]
        if _process_identity(launcher["pid"]) != launcher:
            raise HarnessError("the launcher exited or changed before game identity could be verified")


def _bind_endpoint(h, *, authorized_pid=None):
    """Match both DevBench and Windows to this launch or an operator-supplied PID."""
    pid = h.get("pid") if isinstance(h, dict) else None
    expected = _session.get("game")
    if (type(pid) is not int or pid <= 0 or not _reply_ok(h) or h.get("ok") is not True
            or os.path.basename(str(h.get("exe"))).casefold() != game_exe().casefold()
            or h.get("vr") is not RUNTIMES[runtime()]["vr"]
            or (expected and pid != expected["pid"])
            or (authorized_pid is not None and pid != authorized_pid)):
        raise HarnessError(f"DevBench does not match the expected game (pid={pid}, runtime={runtime()})")
    game = _process_identity(pid)
    if not game or game["exe"].casefold() != game_exe().casefold() or (expected and expected != game):
        raise HarnessError(f"cannot verify live game identity for pid {pid}")
    if not expected and authorized_pid is None:
        if not _session.get("launcher") or not _descendant(game, _session["launcher"]):
            raise HarnessError(f"cannot link game pid {pid} to this launch, verify it before attach_game(pid)")
    _session["game"] = game
    return dict(game)


def attach_game(pid):
    """Authorize control and shutdown of one independently identified, operator-approved game."""
    if type(pid) is not int or pid <= 0:
        raise HarnessError("attach_game requires an explicit positive game PID")
    return _bind_endpoint(health(), authorized_pid=pid)


def health_check(expect_exe=None, expect_vr=None, log=None):
    """Assert the server answers AND that it is the intended game — `exe`/`vr`
    exist precisely so a client can confirm the process, not just `ok`.
    (Verified 2026-08-30.)

    Also records WHICH DevBench measured the run: `inspect kind=state` carries
    the plugin's `version`, returned here as `devbenchVersion` and written to
    `log` (a Log) when one is given, so a run's JSONL says which build produced
    its numbers — the 2026-08-30 table was measured on a version nobody wrote
    down. `state` is a main-thread read, so it is only attempted once the game
    reports `dataLoaded` (the main menu) or later; before that, and on any
    failed read, the value is an explicit {CALL-FAILED: why}, never a bare
    None. (Version read verified on 1.16.1, 2026-09-05; selftest asserts it.)

    A driver that selected a runtime (configure(runtime=) or DEVBENCH_RUNTIME)
    gets that runtime's executable and `vr` flag as the expectations it did
    not pass, so a VR driver that reaches a flat game's server is refused
    without having to say so twice. (Added 2026-12-07.)"""
    chosen = runtime_selected()
    if chosen:
        expect_exe = expect_exe or RUNTIMES[chosen]["exe"]
        expect_vr = RUNTIMES[chosen]["vr"] if expect_vr is None else expect_vr
    h = health()
    if _session:
        _bind_endpoint(h)
    if not _reply_ok(h) or h.get("ok") is not True:
        raise HarnessError(f"DevBench health not ok: {h}")
    if expect_exe and expect_exe.lower() not in str(h.get("exe", "")).lower():
        raise HarnessError(f"wrong game: exe={h.get('exe')!r}, expected ~{expect_exe!r}")
    if expect_vr is not None and h.get("vr") is not bool(expect_vr):
        raise HarnessError(f"wrong runtime: vr={h.get('vr')}, expected vr={expect_vr}")
    if h.get("lastLifecycle") == "dataLoaded" or h.get("playerLoaded"):
        # The main menu can still be loading at dataLoaded: on 1.32.0 the first state read
        # met a 504 "did not start" (nothing ran), so retry that read-only case for a while.
        for _ in range(6):
            st = post("inspect", {"kind": "state"}, timeout=12)
            if not (st.get("_httpError") == 504 and "did not start" in str(st.get("error"))):
                break
            time.sleep(5)
        v = st.get("version") if st.get("_httpError") is None else None
        h["devbenchVersion"] = v if isinstance(v, str) and v else {
            CALL_FAILED: st.get("error") or st.get("_transport") or f"inspect state: {st}"}
        # 1.32+: the live background-pause state, and the engine's own paused-in-background warning
        for k, out in (("alwaysActive", "alwaysActive"), ("windowFocused", "windowFocused"),
                       ("warning", "stateWarning")):
            if k in st:
                h[out] = st[k]
    else:
        h["devbenchVersion"] = {CALL_FAILED: f"not read yet: lastLifecycle={h.get('lastLifecycle')!r} "
                                             "(the main thread does not answer before dataLoaded)"}
    if log:
        log.rec(step="health", **h)
    return h


def wait_ready(limit=300, poll=5):
    """Poll /api/health to `dataLoaded` (the main menu). The server BINDS
    before the game can answer, so a fixed sleep either wastes minutes or
    races the load. (Verified 2026-08-31.)"""
    with _op("wait_ready") as op:
        op.run.feature("limitSeconds", limit, "s")
        op.run.stage("boot", "waiting for the game to reach the main menu")
        deadline = time.monotonic() + limit
        last = None
        polls = 0
        while (left := deadline - time.monotonic()) > 0:
            _check_game_alive()
            try:
                h = health(timeout=min(10, left))
            except OSError as e:
                last = str(e)
                if _cfg.get("base_from_mirror"):
                    _cfg["base"] = None
            else:
                if _session:
                    _bind_endpoint(h)
                if not _reply_ok(h) or h.get("ok") is not True:
                    raise HarnessError(f"unhealthy DevBench endpoint: {h}")
                last = h.get("lastLifecycle")
                if last == "dataLoaded" or h.get("playerLoaded") is True:
                    op.run.note(f"ready after {polls} poll(s)").tally(ok=1)
                    return h
            polls += 1
            op.alive(f"lastLifecycle={last}, the game reports no internal load progress")
            time.sleep(max(0, min(poll, deadline - time.monotonic())))
        raise HarnessError(f"game not ready after {limit}s (lastLifecycle={last})")


def watching(watch=None):
    """Whether a launch leaves the game window up: `watch` when given, else DEVBENCH_WATCH=1/true/yes.
    With neither, the window stays up on the VR runtime: the minimized launch was measured on the flat
    game only, and on VR the desktop window is the only place an overlay menu is drawn."""
    if watch is not None:
        return bool(watch)
    env = os.environ.get("DEVBENCH_WATCH", "").strip().lower()
    if env:
        return env in ("1", "true", "yes")
    return runtime() == "vr"


def launch_window(watch=None):
    """After a launch: minimize the game window (the default) unless watching. Measured 2026-10-29 with
    bAlwaysActive=1: minimized and front launches matched on game time, frame rate, NPC movement, havok,
    console, save/load, native captures and OBS game capture. Returns the read-back, or {error} when the
    window could not be minimized (the run goes on, visibly)."""
    if watching(watch):
        return {"watch": True}
    try:
        return minimize_game()
    except HarnessError as e:
        return {"error": f"the game window was not minimized, so it stays on screen: {e}"}


def in_any_job(pid=None):
    """IsProcessInJob(pid, NULL): True or False, or None when the process cannot be opened (gone, or
    no rights). pid None asks about this process."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    own = pid is None
    h = k32.GetCurrentProcess() if own else k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        r = wintypes.BOOL()
        if not k32.IsProcessInJob(wintypes.HANDLE(h), None, ctypes.byref(r)):
            return None
        return bool(r.value)
    finally:
        if not own:
            k32.CloseHandle(wintypes.HANDLE(h))


# The lock tool beside this file owns the per-instance lease (idle_lock.py, "instance leases"). It is loaded by
# path on first use, because a driver may load this module by path too.
_lock_tool_state = {"tried": False, "mod": None, "why": None}


def _lock_tool():
    """idle_lock.py beside this file, or None with the reason kept in _lock_tool_state["why"]."""
    st = _lock_tool_state
    if st["tried"]:
        return st["mod"]
    st["tried"] = True
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "idle_lock.py")
    if not os.path.isfile(path):
        st["why"] = "no idle_lock.py is beside the harness"
        return None
    try:
        spec = importlib.util.spec_from_file_location("dbharness_idle_lock", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        st["why"] = "idle_lock.py failed to load: %s: %s" % (type(e).__name__, e)
        return None
    st["mod"] = mod
    return mod


def _bounded_run(argv, timeout=30):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise HarnessError(f"{argv[0]} did not finish: {e}") from e


def _shortcut_target(lnk):
    """{target, cwd} of a shortcut, read without starting anything. HarnessError when it cannot be read."""
    q = lnk.replace("'", "''")
    script = (
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q}'); "
        "if (-not $s.TargetPath) { throw 'the shortcut has no target' }; "
        "$cwd=if ($s.WorkingDirectory) { $s.WorkingDirectory } else { Split-Path -Parent $s.TargetPath }; "
        "@{target=$s.TargetPath; cwd=$cwd} | ConvertTo-Json -Compress")
    p = _bounded_run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference='Stop'; " + script])
    if p.returncode != 0:
        raise HarnessError(f"could not read the shortcut {lnk!r}: {(p.stderr or p.stdout).strip()}")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise HarnessError(f"could not read the shortcut {lnk!r}: unreadable reply {p.stdout!r}")


def lease_instance(instance, purpose="dbharness.launch"):
    """Take the Mod Organizer instance in the folder `instance` for this process, so that another driver's
    launch() on the same instance refuses until this one's Mod Organizer has exited and this process has torn
    down or ended. Returns {instance, token}, or None when the lock tool is not beside the harness (the instance
    is then not leased, and instance_lease_status() says why).

    Postcondition: the lease file names this process as a running owner; otherwise HarnessError, naming the
    owner that has it. Cooperative: it stops only a tool that asks (launch() here, or `idle_lock.py lease take`).
    (Verified with stand-ins and a live launch on 2026-12-04. On 2026-12-14 a
    second process's select_profile call was refused by the lease while MO2
    2.5.2 and Skyrim SE 1.7.104 with DevBench 1.36.0 were running.)"""
    tool = _lock_tool()
    if tool is None:
        return None
    try:
        token, why = tool.take_lease(instance, purpose)
    except OSError as e:
        raise HarnessError(f"the lease on the instance {instance} could not be taken ({type(e).__name__}: {e}), "
                           "so nothing was started")
    if why:
        raise HarnessError(why[len("refusing: "):] if why.startswith("refusing: ") else why)
    mine = [o for o in tool.leases() if o.get("instance") and
            os.path.normcase(os.path.abspath(o["instance"])) == os.path.normcase(os.path.abspath(instance))
            and any(x["pid"] == os.getpid() and x["running"] for x in o["owners"])]
    if not mine:
        raise HarnessError(f"the lease on the instance {instance} does not name this process after it was taken")
    return {"instance": instance, "token": token}


def release_instance(lease=None):
    """Give up this process's share of a lease from lease_instance(), or of every lease it owns when `lease` is
    None. Never raises. Returns [{instance, result}]: "released", or "kept" while a Mod Organizer this process
    started still runs (the lease ends when it exits)."""
    tool = _lock_tool()
    if tool is None:
        return []
    try:
        if lease:
            return [{"instance": lease["instance"], "result": tool.release_lease(lease["instance"], lease["token"])}]
        return tool.drop_owner()
    except Exception:
        return []


def instance_lease_status():
    """{"available", "why", "leases"}: whether launch() can lease an instance here, and every lease on the machine."""
    tool = _lock_tool()
    if tool is None:
        return {"available": False, "why": _lock_tool_state["why"], "leases": []}
    try:
        return {"available": True, "why": None, "leases": tool.leases()}
    except Exception as e:
        return {"available": True, "why": "the leases could not be listed: %s: %s" % (type(e).__name__, e), "leases": []}


def _driver_holds(instance):
    """Identify a lease that belongs to an enclosing driver, so it alone releases it."""
    status = instance_lease_status()
    if status["available"] and status["why"]:
        raise HarnessError(status["why"])
    return any(os.path.normcase(os.path.abspath(row["instance"])) == os.path.normcase(os.path.abspath(instance))
               and any(o["running"] and o["pid"] == os.getpid() for o in row["owners"])
               for row in status["leases"])


def _profile_write(fn):
    """Serialize cooperating writers with launch, preserving an enclosing driver's lease."""
    @functools.wraps(fn)
    def guarded(instance, *args, **kwargs):
        own = _driver_holds(instance)
        lease = lease_instance(instance, purpose=fn.__name__)
        try:
            return fn(instance, *args, **kwargs)
        finally:
            if lease and not own:
                release_instance(lease)
    return guarded


def _start_outside_job(lnk, expected_target):
    """Resolve the shortcut (target, arguments, working directory) and create that process through WMI,
    so its parent is WmiPrvSE rather than this process. Returns {target, args, cwd, rv, pid}.

    When the target is ModOrganizer.exe and a ModOrganizer.exe is already running, nothing is created
    and the reply is {target, args, cwd, busy: ["<pid> <path>", ...]}: see launch()."""
    q = lnk.replace("'", "''")
    target = expected_target.replace("'", "''")
    script = (
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q}'); "
        f"if (-not $s.TargetPath -or $s.TargetPath -ine '{target}') {{ throw 'shortcut target changed' }}; "
        "$cmd='\"'+$s.TargetPath+'\" '+$s.Arguments; "
        "$cwd=if ($s.WorkingDirectory) { $s.WorkingDirectory } else { Split-Path -Parent $s.TargetPath }; "
        "$busy=@(); "
        "if ((Split-Path -Leaf $s.TargetPath) -ieq 'ModOrganizer.exe') { "
        "$busy=@(Get-CimInstance Win32_Process -Filter \"Name='ModOrganizer.exe'\" | "
        "ForEach-Object { \"$($_.ProcessId) $($_.ExecutablePath)\" }) }; "
        "if ($busy.Count -gt 0) { "
        "@{target=$s.TargetPath; args=$s.Arguments; cwd=$cwd; busy=$busy} | ConvertTo-Json -Compress; exit 0 }; "
        "$r=Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
        "-Arguments @{CommandLine=$cmd; CurrentDirectory=$cwd}; "
        "@{target=$s.TargetPath; args=$s.Arguments; cwd=$cwd; rv=[int]$r.ReturnValue; pid=[int]$r.ProcessId} "
        "| ConvertTo-Json -Compress")
    p = _bounded_run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference='Stop'; " + script])
    if p.returncode != 0:
        raise HarnessError(f"could not start the shortcut {lnk!r}: {(p.stderr or p.stdout).strip()}")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise HarnessError(f"could not start the shortcut {lnk!r}: unreadable reply {p.stdout!r}")


def launch(shortcut=None, watch=None, *, expected_instance=None):
    """Start the game through an MO2 shortcut (.lnk path, or set
    DEVBENCH_LAUNCH), then minimize its window unless `watch` (or
    DEVBENCH_WATCH=1): see launch_window(). Returns that window read-back
    plus the launcher's `pid`. Pass expected_instance to pin the shortcut to
    its Mod Organizer folder. Follow with wait_ready(). The window takes the
    foreground for a few seconds before it is minimized. Needs
    bAlwaysActive=1. Windows-only.

    MO2 starts outside the caller's job object. A Claude Code shell runs in a
    job that forbids breakaway, and MO2 always spawns the game with
    CREATE_BREAKAWAY_FROM_JOB, so a launch that inherits the job ends on MO2's
    "Cannot launch program" dialog with ERROR_ACCESS_DENIED (verified
    2026-11-02; first worked around in a 2026-09-24 run script). The
    shortcut is resolved and created through WMI, and the new process is
    checked with IsProcessInJob: one still in a job is terminated by its pid
    and the launch refused.

    When the shortcut starts a Mod Organizer, the instance (the folder that
    Mod Organizer is in) is leased to this process first: see
    lease_instance(). A launch on an instance another running driver has
    leased refuses, starting nothing. The started Mod Organizer is added as
    an owner, so the lease lasts until it has exited and this process has
    called teardown() or ended. If a driver leased the instance first, it
    remains responsible for release after restoring any edits. The returned
    `instanceLease` is {instance, token, mo2Owner}, or None when the shortcut
    starts something else or the lock tool is not beside the harness.
    (One live lease check on 2026-12-04, before the new ownership checks.)

    Refuses, starting nothing, while any ModOrganizer.exe is running, another
    instance's included. MO2 2.5.2 keeps one machine-wide single-process key:
    a second process given a shortcut hands it to the one already running and
    exits, and that one starts the named program from its own instance and
    profile, with no check that the shortcut was meant for it. (Read from the
    MO2 v2.5.2 source, 2026-12-04; the refusal was exercised that day with
    another instance's MO2 open. The wrong-instance launch itself was not
    provoked.)"""
    with _op("launch") as op:
        if _session.get("game"):
            raise HarnessError("finish teardown of the recorded game before another launch")
        lnk = shortcut or os.environ.get("DEVBENCH_LAUNCH")
        if not lnk:
            raise HarnessError("no launch shortcut: pass one or set DEVBENCH_LAUNCH")
        op.run.input("shortcut", lnk)     # opaque id: the store never carries the path itself
        target = (_shortcut_target(lnk).get("target") or "")
        is_mo2 = os.path.basename(target.replace("\\", "/")).lower() == "modorganizer.exe"
        if expected_instance is not None and (not is_mo2 or not os.path.samefile(
                os.path.dirname(target), expected_instance)):
            raise HarnessError("shortcut does not target the selected instance")
        enclosing_lease = is_mo2 and _driver_holds(os.path.dirname(target))
        lease = lease_instance(os.path.dirname(target)) if is_mo2 else None
        try:
            made = _start_outside_job(lnk, target)
            busy = made.get("busy")
            if busy:
                if isinstance(busy, str):
                    busy = [busy]
                raise HarnessError("a Mod Organizer is already running (" + "; ".join(busy) + "), so nothing was "
                                   "started: MO2 hands a shortcut to the process already running, which starts "
                                   "the game from its own instance and profile. Close it first")
            pid = made.get("pid")
            if made.get("rv") != 0 or not pid:
                raise HarnessError(f"WMI could not start the shortcut's target (Win32_Process.Create "
                                   f"returned {made.get('rv')}); try running the driver from a Terminal tab")
            job = in_any_job(pid)
            if job is None:
                raise HarnessError(f"the started process {pid} exited at once or cannot be inspected; check "
                                   "whether an MO2 is already running for this instance")
            if job:
                made_identity = _process_identity(pid)
                if not made_identity or made_identity["exe"].casefold() != os.path.basename(target).casefold():
                    raise HarnessError(f"started pid {pid} no longer matches the shortcut, refusing termination")
                _process_identity(pid, terminate=made_identity)
                raise HarnessError(f"the started process {pid} is inside a job object, where MO2 cannot "
                                   "start the game, so it was stopped; run the driver from a Terminal tab")
        except BaseException:
            if lease and not enclosing_lease:
                release_instance(lease)
            raise
        if lease:
            try:
                lease["mo2Owner"] = bool(_lock_tool().lease_add_owner(lease["instance"], lease["token"], pid))
            except Exception:
                lease["mo2Owner"] = False
        if is_mo2:
            _session.clear()
            _session.update(lease=None if enclosing_lease else lease, launcher=_process_identity(pid))
            if not _session["launcher"] or _session["launcher"]["exe"].casefold() != "modorganizer.exe":
                raise HarnessError(f"cannot verify launched Mod Organizer pid {pid}")
            _start_loader_watch(_session["launcher"])
        w = dict(launch_window(watch), pid=pid, instanceLease=lease)
        if "error" in w:
            op.run.note(w["error"])
        if lease is None and is_mo2:
            op.run.note("the instance was not leased: " + str(_lock_tool_state["why"]))
        op.run.tally(ok=1)
        return w


def _game_pids(exe_name):
    return [str(pid) for pid in _pids_of(exe_name)]


def _terminate(pid):
    _bounded_run(["cmd", "/c", "wmic", "process", "where", f"processid={pid}", "call", "terminate"])


def teardown(exe_name=None, limit=120, clean_wait=30):
    """Stop only the game bound by launch + readiness, or attach_game(pid).
    Send qqq after rechecking health. Force only the same process, then verify
    exit before releasing this launch's lease. Identity uncertainty raises."""
    with _op("teardown") as op:
        op.run.stage("quit", "checking game identity before shutdown")
        if not _session or (exe_name and exe_name.casefold() != game_exe().casefold()):
            raise HarnessError("no matching owned game, use launch or explicitly authorize attach_game(pid)")
        start = time.monotonic()
        forced = False
        game = _session.get("game")
        if not game or _game_live(game):
            try:
                game = _bind_endpoint(health())
            except (OSError, ValueError) as e:
                raise HarnessError(f"cannot verify DevBench before shutdown: {e}") from e
            # The server may go away before it replies. Process exit is the postcondition.
            try:
                post("console", {"action": "exec", "command": "qqq"}, timeout=15)
            except (OSError, ValueError) as e:
                op.run.note(f"quit reply lost: {e}")
            deadline = start + clean_wait
            while _game_live(game):
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                time.sleep(min(2, left))
            if _game_live(game):
                forced = _process_identity(game["pid"], terminate=game) is not None
                deadline = time.monotonic() + limit
                while _game_live(game):
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise HarnessError(f"owned game pid {game['pid']} still running after termination")
                    op.alive(f"waiting for pid {game['pid']} to exit")
                    time.sleep(min(2, left))
        lease = _session.get("lease")
        releases = release_instance(lease) if lease else []
        _session.clear()
        op.run.note(f"pid {game['pid']} exited").tally(ok=1)
        return {"exited": True, "forced": forced, "pid": game["pid"],
                "seconds": round(time.monotonic() - start, 1), "instanceLeases": releases}


# ------------------------------------------------------------- headless VR --
#
# Skyrim VR starts with no headset when SteamVR is told to use its own null driver. That means editing
# SteamVR's settings file, which is the user's: steamvr_headless_begin() keeps a byte copy and a state file
# first, and steamvr_headless_end() puts the copy back and checks it. The state file is on disk so that a
# later process can end a session whose driver died.
#
# Measured 2026-12-07 on SteamVR 2.19.6, Skyrim VR 1.4.15, DevBench 1.39.0, Windows 11:
#   * SteamVR reads and rewrites <config>\steamvr.vrsettings, where <config> is the folder that
#     %LOCALAPPDATA%\openvr\openvrpaths.vrpath names. A steamvr.vrsettings under Steam's own config folder
#     can exist and is not read.
#   * SteamVR writes the file when it exits, so the file is changed and restored only while SteamVR is closed.
#   * With the status window allowed to start (startMonitorFromAppLaunch), SteamVR started Room Setup for
#     the null headset, Room Setup became the scene application and SteamVR told the game to quit.
#   * The game starts SteamVR itself and SteamVR exits by itself a few seconds after the game does.
#   * The null driver's own render target is 1512x1680 for one eye at 90 Hz. With driver_null.renderWidth and
#     renderHeight set, the game rendered and captured exactly that size (4028x3380 was tried), and SteamVR's
#     log named it as the recommended size for the application.
#   * The frame rate was 60 on a 60 Hz desktop monitor with displayFrequency at 90 and at 72: the reported
#     frequency did not pace the game. A frame-rate figure from a headless session is the monitor's.
#   * In one of three sessions SteamVR's compositor ended with an access violation four seconds into a cell
#     load. The game went on at about 5 frames a second and exited when a recording was stopped. It did not
#     happen again on the same steps; steamvr_running() says whether vrcompositor.exe is still there.

STEAMVR_EXES = ("vrmonitor.exe", "vrserver.exe", "vrcompositor.exe", "vrdashboard.exe", "vrwebhelper.exe",
                "vrstartup.exe")
STEAMVR_HEADLESS = {
    "driver_null": {"enable": True},
    "steamvr": {"forcedDriver": "null", "activateMultipleDrivers": True, "enableHomeApp": False,
                "startMonitorFromAppLaunch": False, "startDashboardFromAppLaunch": False,
                "startOverlayAppsFromDashboard": False},
}


def _steamvr_state_path():
    return os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "dbharness", "steamvr-session.json")


def _sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def steamvr_paths():
    r"""{registry, config, settings, log, runtime} as SteamVR's own path registry states them
    (%LOCALAPPDATA%\openvr\openvrpaths.vrpath). HarnessError when the registry is absent or names no config
    folder: SteamVR is then not installed for this user, or has never run."""
    reg = os.path.join(os.environ.get("LOCALAPPDATA") or "", "openvr", "openvrpaths.vrpath")
    try:
        with open(reg, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise HarnessError(f"SteamVR's path registry could not be read ({reg}): {type(e).__name__}: {e}")

    def first(key):
        v = d.get(key)
        return v[0] if isinstance(v, list) and v and isinstance(v[0], str) else None
    config = first("config")
    if not config:
        raise HarnessError(f"SteamVR's path registry names no config folder ({reg})")
    return {"registry": reg, "config": config, "settings": os.path.join(config, "steamvr.vrsettings"),
            "log": first("log"), "runtime": first("runtime")}


def steamvr_running():
    """{executable name: [pid, ...]} for the SteamVR programs that are running; {} when none is."""
    return {n: p for n, p in ((n, _pids_of(n)) for n in STEAMVR_EXES) if p}


def steamvr_stop(limit=45, force=True):
    """Close SteamVR: ask its status window to close, wait up to `limit` s, then (with `force`) end what is
    left by pid. Closing a SteamVR the user started is the operator's decision, like closing a game.
    Postcondition: no SteamVR program is running, else HarnessError. Returns {wasRunning, forced, seconds}.
    (Offline only. The same sequence in a run script closed a running SteamVR on 2026-12-07; this function
    has not met one.)"""
    before = steamvr_running()
    if not before:
        return {"wasRunning": False, "forced": [], "seconds": 0.0}
    t0 = time.time()
    _bounded_run(["taskkill", "/IM", "vrmonitor.exe"])   # WM_CLOSE, not /F
    while time.time() - t0 < limit and steamvr_running():
        time.sleep(2)
    forced = []
    if force:
        for name, pids in steamvr_running().items():
            for pid in pids:
                _terminate(pid)
                forced.append(f"{name}:{pid}")
        t1 = time.time()
        while forced and steamvr_running() and time.time() - t1 < 20:
            time.sleep(2)
    left = steamvr_running()
    if left:
        raise HarnessError(f"SteamVR is still running after {time.time() - t0:0.0f}s: {left}")
    return {"wasRunning": True, "forced": forced, "seconds": round(time.time() - t0, 1)}


def steamvr_headless_status():
    """The headless session a begin() left open, as its state file records it, or None."""
    try:
        with open(_steamvr_state_path(), encoding="utf-8") as f:
            state = json.load(f)
        if not isinstance(state, dict) or not all(isinstance(state.get(k), str) and state[k]
                                                  for k in ("settings", "backup", "sha256")):
            raise HarnessError("invalid SteamVR recovery record, preserve it for manual recovery")
        return state
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise HarnessError(f"cannot read SteamVR recovery record: {e}") from e


def steamvr_headless_begin(render=None, refresh=None, settings=None):
    """Point SteamVR at its null driver so that Skyrim VR starts with no headset, keeping the user's
    settings file to put back. Follow with launch(); end with teardown(), then steamvr_headless_end().

    `render` is (width, height) of ONE eye's render target as the null driver recommends it to the game
    (SteamVR's own render-resolution setting still multiplies it); None leaves the driver's own value.
    `refresh` is the display frequency in Hz the null driver reports. `settings` is {section: {key: value}}
    merged last, for a driver that needs another key.

    Refuses, changing nothing: while a SteamVR program is running (it rewrites the file when it exits; see
    steamvr_stop()), while an earlier headless session is still open (steamvr_headless_end() first), and
    when the settings file is missing or is not JSON.

    Postcondition: the settings file, read back, carries every key that was asked for, and the copy that
    end() restores has the hash of the file as it was. Otherwise HarnessError; when the write itself went
    wrong the copy has already been put back. Returns {settings, sha256, applied}.
    (Keys and order measured 2026-12-07 on SteamVR 2.19.6: see the notes above. Used that day for three
    launches, one with render=(4028, 3380) and refresh=72. The refusals are verified offline only.)"""
    open_session = steamvr_headless_status()
    if open_session:
        raise HarnessError("a headless SteamVR session from %s is still open: call steamvr_headless_end() "
                           "to put the user's settings back first" % open_session.get("began"))
    running = steamvr_running()
    if running:
        raise HarnessError(f"SteamVR is running ({running}), so its settings were not changed: it rewrites "
                           "the file when it exits. Close it first (steamvr_stop())")
    path = steamvr_paths()["settings"]
    try:
        with open(path, "rb") as f:
            original = f.read()
        data = json.loads(original.decode("utf-8-sig"))
    except (OSError, ValueError) as e:
        raise HarnessError(f"SteamVR's settings file could not be read ({path}): {type(e).__name__}: {e}")
    if not isinstance(data, dict):
        raise HarnessError(f"SteamVR's settings file is not a JSON object ({path})")

    want = {k: dict(v) for k, v in STEAMVR_HEADLESS.items()}
    if render:
        w, h = int(render[0]), int(render[1])
        if not (64 <= w <= 16384 and 64 <= h <= 16384):
            raise HarnessError(f"render size {render!r} is outside 64..16384 per side")
        want["driver_null"].update(renderWidth=w, renderHeight=h)
    if refresh:
        hz = float(refresh)
        if not 1 <= hz <= 1000:
            raise HarnessError(f"refresh {refresh!r} Hz is outside 1..1000")
        want["driver_null"].update(displayFrequency=hz, secondsFromVsyncToPhotons=round(1.0 / hz, 8))
    for section, keys in (settings or {}).items():
        want.setdefault(section, {}).update(keys)

    state_path = _steamvr_state_path()
    backup = state_path[:-len(".json")] + ".vrsettings"
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    _create_backup(backup, original)
    sha = hashlib.sha256(original).hexdigest()
    if _sha256_file(backup) != sha:
        raise HarnessError(f"the copy of SteamVR's settings ({backup}) does not match the file, so nothing was changed")
    state = {"settings": path, "backup": backup, "sha256": sha, "pid": os.getpid(),
             "began": time.strftime("%Y-%m-%d %H:%M:%S"), "applied": want}
    tmp = state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, state_path)

    for section, keys in want.items():
        if not isinstance(data.get(section), dict):
            data[section] = {}
        data[section].update(keys)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=3)
        with open(path, encoding="utf-8") as f:
            back = json.load(f)
        missing = [f"{s}.{k}" for s, keys in want.items() for k, v in keys.items()
                   if (back.get(s) or {}).get(k) != v]
        if missing:
            raise HarnessError(f"SteamVR's settings file does not carry {missing} after the write")
    except (OSError, ValueError, HarnessError) as e:
        try:
            steamvr_headless_end(limit=0)
        except HarnessError as e2:
            raise HarnessError(f"headless settings were not applied ({e}) and the restore failed too: {e2}")
        raise HarnessError(f"headless settings were not applied, and the user's file is back as it was: {e}")
    return {"settings": path, "sha256": sha, "applied": want}


def steamvr_headless_end(limit=60):
    """Put back the settings file steamvr_headless_begin() kept. Waits up to `limit` s for SteamVR to exit
    by itself (it does, a few seconds after the game), and refuses while it is still running: SteamVR
    writes the file on exit, which would undo the restore. The session then stays open; steamvr_stop() and
    call again.

    Postcondition: the settings file has the hash recorded at begin(), checked again after 3 s. Then the
    state file and the copy are removed. Returns {restored: True, settings, seconds}, or {restored: False,
    why} when no session is open. HarnessError otherwise, and the copy is kept.
    (Three live restores on 2026-12-07, SteamVR 2.19.6: each file byte-identical to before, 11 to 12 s
    after the game was asked to quit. The refusal while SteamVR runs is verified offline only.)"""
    st = steamvr_headless_status()
    if not st:
        return {"restored": False, "why": "no headless SteamVR session is open"}
    t0 = time.time()
    while steamvr_running() and time.time() - t0 < limit:
        time.sleep(2)
    running = steamvr_running()
    if running:
        raise HarnessError(f"SteamVR is still running ({running}), so the user's settings were not put back "
                           f"yet; the copy is kept at {st['backup']}. Close SteamVR and call again")
    for attempt in (1, 2):
        try:
            data = _verified_bytes(st["backup"], st["sha256"])
            _replace_bytes(st["settings"], data)
        except OSError as e:
            raise HarnessError(f"the user's SteamVR settings could not be put back from {st['backup']}: "
                               f"{type(e).__name__}: {e}")
        if attempt == 1:
            time.sleep(3 if limit else 0)
        if _sha256_file(st["settings"]) == st["sha256"]:
            break
    else:
        raise HarnessError(f"SteamVR's settings file does not match the copy kept at {st['backup']} after "
                           "two restores; something is still writing it")
    for p in (_steamvr_state_path(), st["backup"]):
        try:
            os.remove(p)
        except OSError:
            pass
    return {"restored": True, "settings": st["settings"], "seconds": round(time.time() - t0, 1)}


# --------------------------------------------- pre-launch: quiet the popups --
#
# A modal popup is this module's most expensive failure mode: it pauses the
# game, freezes the clock, and every reading taken past it is frozen data
# wearing the shape of a measurement. unpause() clears one once it has fired;
# these helpers stop the two commonest ones firing at all, BEFORE the launch.
#
# Both fixes edit the MO2 profile, so both need MO2 and the game closed, and
# both are gated on consent — a modlist is the user's, not the tool's. Run
# popup_preflight() (read-only) on any instance; call quiet_popups() only on a
# development/testing instance, or one the user has said may be modified.

SURVIVAL_MODID = 59049           # Nexus "Survival Mode Prompt Removed" (Parapets)
SURVIVAL_SCRIPT = "Survival_MainScript.pex"   # the single loose file it ships
SURVIVAL_CC = "ccqdrsse001-survivalmode.esl"  # no CC plugin, no prompt to remove
TUTORIALS_KEY = ("Interface", "bShowTutorials", "0")
TUTORIALS_HOME = "skyrim.ini"    # the key's ONE home; a copy elsewhere is inert
PROFILE_INIS = ("skyrim.ini", "skyrimcustom.ini", "skyrimprefs.ini")
BAK_SUFFIX = ".pre-popupquiet-bak"


def _ci(directory, name):
    """Case-insensitive file lookup. MO2 writes lower-case ini names on disk
    while every document spells them Skyrim.ini."""
    try:
        entries = os.listdir(directory)
    except OSError:
        return None
    want = name.lower()
    for f in entries:
        if f.lower() == want:
            return os.path.join(directory, f)
    return None


def _ini_find(text, section, key):
    """Case-insensitive [section] key lookup, or None. Unlike _ini_get (which
    matches OBS's own exact casing), game inis are written every which way
    across mod guides, and a case-sensitive miss reads as 'not set' — the
    false negative that would make this whole check useless."""
    sec, want_s, want_k = None, section.lower(), key.lower()
    for line in (text or "").splitlines():
        t = line.strip()
        if not t or t[0] in ";#":
            continue
        if t.startswith("[") and t.endswith("]"):
            sec = t[1:-1].strip().lower()
        elif sec == want_s and "=" in t and t.split("=", 1)[0].strip().lower() == want_k:
            return t.split("=", 1)[1].strip()
    return None


def _profile_dir(instance, profile):
    d = _ci(os.path.join(instance, "profiles"), profile)
    if not d or not os.path.isdir(d):
        raise HarnessError(
            f"no such MO2 profile: {os.path.join(instance, 'profiles', profile)}")
    return d


def profile_inis(instance, profile, my_games=None):
    """([ini paths in load order], why, containing dir) — the files this
    profile actually hands the game. MO2's per-profile settings.ini decides:
    LocalSettings=true means the profile's own copies, false means the ones
    under Documents/My Games. Editing the wrong pair is worse than editing
    none, because the file reads back correct while the game never sees it —
    so an unstated LocalSettings is a REFUSAL, not an assumption. (The rule a
    shot planner's profile resolver uses too; verified against a 7-profile MO2 test
    instance, 2026-09-03.)"""
    prof = _profile_dir(instance, profile)
    settings = _ci(prof, "settings.ini")
    raw = _ini_find(_ini_read(settings) if settings else None,
                    "General", "LocalSettings")
    if raw is None:
        raise HarnessError(
            f"{prof}: settings.ini does not state [General] LocalSettings, so which "
            "inis the game reads is unknown — set it in MO2, or pass my_games=")
    if raw.strip().lower() in ("true", "1", "yes"):
        base, why = prof, "LocalSettings=true: the profile's own inis"
    elif my_games:
        base, why = my_games, "LocalSettings=false: the Documents/My Games copies"
    else:
        raise HarnessError(
            "LocalSettings=false: the game reads the Documents copies — pass "
            "my_games=<Documents/My Games/Skyrim Special Edition>")
    files = [p for p in (_ci(base, n) for n in PROFILE_INIS) if p]
    if not files:
        raise HarnessError(f"no ini files in {base}")
    return files, why, base


def find_mod(instance, modid=None, name=None):
    """The mod's folder, identified by its meta.ini `modid` FIRST and only
    then by folder name — MO2 names the folder after whichever archive was
    installed, and 59049 ships three differently-named main files, so a name
    match alone misses a correct install. Returns a path or None.
    (Verified against an installed copy of 59049, 2026-09-03.)"""
    mods = os.path.join(instance, "mods")
    try:
        dirs = sorted(d for d in os.listdir(mods)
                      if os.path.isdir(os.path.join(mods, d)))
    except OSError:
        raise HarnessError(f"no mods directory: {mods}")
    if modid is not None:
        for d in dirs:
            got = _ini_find(_ini_read(os.path.join(mods, d, "meta.ini")),
                            "General", "modid")
            if got and got.strip() == str(modid):
                return os.path.join(mods, d)
    if name:
        for d in dirs:
            if d.lower() == name.lower():
                return os.path.join(mods, d)
    return None


def _modlist_path(prof_dir):
    p = _ci(prof_dir, "modlist.txt")
    if not p:
        raise HarnessError(f"no modlist.txt in {prof_dir}")
    return p


def _modlist(path):
    """[(state, name)] in file order. MO2 stores the UI's priority order
    REVERSED, so the FIRST line is the HIGHEST priority — the mod that wins a
    loose-file conflict. ('+' enabled, '-' disabled, '*' separator.) The
    `ZZZ-`-prefixed "must win" convention landing at the top of the file is
    the everyday confirmation of that direction."""
    rows = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        t = line.strip()
        if t and t[0] in "+-*":
            rows.append((t[0], t[1:].strip()))
    return rows


def _loose_providers(instance, filename, rows):
    """Every ENABLED mod shipping this loose file, as [(rank, name)] with rank
    0 = highest priority. Only loose files compete here: a loose file always
    beats the same path inside a BSA, which is why the vanilla copy in the
    Creation Club archive is not a rival."""
    want, out = filename.lower(), []
    for i, (state, name) in enumerate(rows):
        if state != "+":
            continue
        for _dirpath, _dirs, files in os.walk(os.path.join(instance, "mods", name)):
            if any(f.lower() == want for f in files):
                out.append((i, name))
                break
    return out


def popup_preflight(instance, profile, my_games=None):
    """READ-ONLY: what will pop up mid-run, and what is missing to stop it.
    Writes nothing — safe on any instance, including one you must not modify.

    Returns {instance, profile, profile_dir, ini_files, ini_base, why,
    survival{...}, tutorials{...}, ok, missing[], warnings[]}. `missing` is
    the list to show the user when asking permission; `warnings` holds inert
    settings worth deleting but blocking nothing; `ok` is True only when
    neither popup can fire.

    Two sources, because they are the two that have actually cost runs:
      * the Anniversary Survival Mode prompt, raised on every NEW GAME while
        the Survival Mode Creation Club plugin is in the load order — and a
        new game is the default here, so it fires on essentially every test;
      * the Tutorial Menu, which pauses the game WITHOUT setting
        messageBoxOpen and has re-opened mid-run after unpause() had already
        cleared the menus and proven the clock (2026-09-02).

    Verified against a 7-profile MO2 test instance, 2026-09-03."""
    prof = _profile_dir(instance, profile)
    ini_files, why, ini_base = profile_inis(instance, profile, my_games)
    missing, warnings = [], []

    # -- Survival Mode prompt ------------------------------------------------
    lo = _ci(prof, "loadorder.txt") or _ci(prof, "plugins.txt")
    applies = SURVIVAL_CC in ((_ini_read(lo) or "") if lo else "").lower()
    rows = _modlist(_modlist_path(prof))
    mod_dir = find_mod(instance, modid=SURVIVAL_MODID,
                       name="Survival Mode Prompt Removed")
    listed = next(((i, s) for i, (s, n) in enumerate(rows)
                   if mod_dir and n.lower() == os.path.basename(mod_dir).lower()),
                  None)
    surv = {"applies": applies, "mod_dir": mod_dir,
            "rank": listed[0] if listed else None,
            "state": listed[1] if listed else None,
            "rivals": [], "ok": True, "why": ""}
    if not applies:
        surv["why"] = ("the Survival Mode Creation Club plugin is not in this "
                       "profile's load order, so the prompt cannot fire")
    elif mod_dir is None:
        surv.update(ok=False, why=(f"no mod with Nexus modid {SURVIVAL_MODID} is "
                                   f"installed in {instance}/mods"))
        missing.append(
            f"install Nexus mod {SURVIVAL_MODID} (Survival Mode Prompt Removed) — "
            "manager download only; 'Disable Permanently' or 'Disable By Default'")
    elif listed is None or listed[1] != "+":
        surv.update(ok=False, why=("installed but not enabled in this profile"
                                   if listed else
                                   "installed but absent from this profile's modlist.txt"))
        missing.append(f"enable '{os.path.basename(mod_dir)}' in profile '{profile}'")
    else:
        surv["rivals"] = [(r, n) for r, n
                          in _loose_providers(instance, SURVIVAL_SCRIPT, rows)
                          if r != listed[0]]
        above = [n for r, n in surv["rivals"] if r < listed[0]]
        if above:
            surv.update(ok=False,
                        why=f"outranked on {SURVIVAL_SCRIPT} by {', '.join(above)}")
            missing.append(
                f"give '{os.path.basename(mod_dir)}' higher priority than "
                f"{', '.join(above)} (both ship {SURVIVAL_SCRIPT})")
        else:
            surv["why"] = "enabled and winning " + SURVIVAL_SCRIPT

    # -- Tutorial menu -------------------------------------------------------
    #
    # The two [Interface] sections are NOT a precedence chain: each ini has its
    # own setting collection, and their [Interface] sets are disjoint —
    # SkyrimPrefs owns four keys (subtitles, compass, cursor speed) and
    # bShowTutorials is not one of them. So the key has ONE home file, and a
    # copy anywhere else is INERT, not an override. Reporting it as a winner
    # would refuse the real fix over a line that does nothing.
    sec, key, want = TUTORIALS_KEY
    defined = [(p, v) for p, v in
               ((p, _ini_find(_ini_read(p), sec, key)) for p in ini_files)
               if v is not None]
    home = next((pair for pair in defined
                 if os.path.basename(pair[0]).lower() == TUTORIALS_HOME), None)
    stray = [pair for pair in defined if pair is not home]
    tut = {"home": home, "stray": stray, "defined_in": defined,
           "ok": bool(home) and home[1].strip() == want}
    if not home:
        missing.append(f"set [{sec}] {key}={want} in this profile's {TUTORIALS_HOME}")
    elif not tut["ok"]:
        missing.append(f"[{sec}] {key} is {home[1]!r} in {TUTORIALS_HOME} "
                       f"— it must be {want}")
    for p, v in stray:
        warnings.append(
            f"[{sec}] {key}={v} in {os.path.basename(p)} has no effect — the key "
            f"belongs to {TUTORIALS_HOME}; delete it so it cannot mislead")

    return {"instance": instance, "profile": profile, "profile_dir": prof,
            "ini_files": ini_files, "ini_base": ini_base, "why": why,
            "survival": surv, "tutorials": tut, "missing": missing,
            "warnings": warnings, "ok": surv["ok"] and tut["ok"]}


def _exe_running(*names):
    """Which of these process names are running (Windows). Used as a refusal,
    not a convenience: MO2 rewrites the profile's list files when it exits, so
    an edit made while it is open is silently reverted."""
    result = _bounded_run(["tasklist", "/FO", "CSV"])
    if result.returncode or not result.stdout.strip():
        raise HarnessError("process inventory unavailable, refusing edits")
    out = result.stdout.lower()
    return [n for n in names if n.lower() in out]


def _mo2_processes():
    """Running ModOrganizer.exe processes as (pid, executable path or None), or None when they cannot be listed."""
    r = _bounded_run(["powershell", "-NoProfile", "-Command",
                      "$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process -Filter \"Name='ModOrganizer.exe'\" | "
                        "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }"],
                      timeout=15)
    if r.returncode != 0:
        return None
    out = []
    for line in r.stdout.splitlines():
        pid, sep, path = line.strip().partition("|")
        if sep and pid.isdigit():
            out.append((int(pid), path.strip() or None))
    return out


def instance_blockers(instance):
    """What blocks an edit to this MO2 instance's profile files, and which running MO2 is another instance's.

    The game always blocks. An MO2 blocks when its executable sits in the instance folder, when its path cannot be
    read, or when it is not itself a portable instance (a global install can serve any instance). An MO2 that is
    another portable instance (its own folder holds ModOrganizer.ini) cannot rewrite this instance's files on exit:
    it is returned in `ignored`, by pid and path."""
    busy = _exe_running("SkyrimSE.exe", "SkyrimVR.exe")
    ignored = []
    procs = _mo2_processes()
    if procs is None:
        busy += [f"{n} (paths unreadable)" for n in _exe_running("ModOrganizer.exe")]
        return busy, ignored
    inst = os.path.normcase(os.path.normpath(os.path.abspath(instance)))
    for pid, path in procs:
        if not path:
            busy.append(f"ModOrganizer.exe pid {pid} (path unreadable)")
            continue
        home = os.path.dirname(path)
        if os.path.normcase(os.path.normpath(os.path.abspath(home))) == inst:
            busy.append(f"ModOrganizer.exe pid {pid} ({path}, this instance's)")
        elif os.path.isfile(os.path.join(home, "ModOrganizer.ini")):
            ignored.append(f"ModOrganizer.exe pid {pid} ({path}, another portable instance)")
        else:
            busy.append(f"ModOrganizer.exe pid {pid} ({path}, not a portable instance, so it may serve this one)")
    return busy, ignored


def _backup(path):
    bak = path + BAK_SUFFIX
    if not os.path.exists(bak):          # never clobber an older backup
        shutil.copy2(path, bak)
    return bak


def _write_keeping_bom(path, lines, nl, bom):
    Path(path).write_bytes((b"\xef\xbb\xbf" if bom else b"") + nl.join(lines).encode("utf-8"))


@_profile_write
def quiet_popups(instance, profile, consent=None, my_games=None,
                 survival=True, tutorials=True):
    """APPLY the two pre-launch fixes to one MO2 profile. Returns a report of
    what it changed; raises HarnessError on any failed postcondition.

    `consent` is REQUIRED and must name who approved and when
    ("<who>, <date>"), the same shape as the video policy's confirmed_by.
    This function edits the user's modlist and ini files: it is for a
    development/testing instance, or one the user has explicitly said may be
    modified for a run. There is no default consent, so it cannot be called
    reflexively.

    Refuses while MO2 or the game is running, backs each file up once to
    <name>.pre-popupquiet-bak, and re-reads every write. MO2 must be started
    AFTER this for the modlist change to reach the VFS.

    Postconditions, and what each does NOT prove: the modlist line reads back
    '+' and the mod outranks every rival loose provider of the Survival script
    — which proves the file wins the VFS, not that the prompt is gone; the ini
    key reads back 0 in that key's home ini — which proves the setting is
    where the engine looks on the strength of community documentation, not of
    a measurement made here. Confirm both in the game the first time on a new
    instance: start a new game and watch for the two popups. (Write path exercised against copies of real profiles 2026-09-03;
    the in-game effect is documented, not measured.)"""
    if not (isinstance(consent, str) and consent.strip()):
        raise HarnessError(
            "quiet_popups edits the user's MO2 profile and needs consent='<who>, "
            "<date>' — ask first, and only on a dev/testing instance. Use "
            "popup_preflight() to report what is missing without writing.")
    busy, _ = instance_blockers(instance)
    if busy:
        raise HarnessError(f"close {', '.join(busy)} first — MO2 rewrites the "
                           "profile's list files on exit and would revert this")

    pre = popup_preflight(instance, profile, my_games)
    prof, changed, already = pre["profile_dir"], [], []

    if survival and not pre["survival"]["ok"]:
        s = pre["survival"]
        if s["mod_dir"] is None:
            raise HarnessError(
                f"Nexus mod {SURVIVAL_MODID} is not installed in {instance}/mods — "
                "ask the user to download it (manager download only), then re-run")
        if s["rank"] is not None and any(r < s["rank"] for r, _n in s["rivals"]):
            raise HarnessError(
                f"{s['why']} — a priority reorder is the user's call, not this "
                "tool's; fix it in MO2 and re-run")
        name = os.path.basename(s["mod_dir"])
        path = _modlist_path(prof)
        _backup(path)
        raw = Path(path).read_bytes()
        bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig")
        nl = "\r\n" if "\r\n" in text else "\n"
        lines = text.split(nl)
        for i, line in enumerate(lines):
            t = line.strip()
            if t[:1] in ("+", "-", "*") and t[1:].strip().lower() == name.lower():
                lines[i] = "+" + name
                break
        else:
            # Absent entirely: MO2 has not registered the folder yet. Insert at
            # the TOP, which is MO2's highest priority — a script replacer that
            # loses the file conflict is the same as not installing it.
            j = 0
            while j < len(lines) and lines[j].lstrip().startswith("#"):
                j += 1
            lines.insert(j, "+" + name)
        _write_keeping_bom(path, lines, nl, bom)
        if not any(st == "+" and n.lower() == name.lower()
                   for st, n in _modlist(path)):
            raise HarnessError(f"{path}: '{name}' did not read back enabled")
        changed.append(f"enabled '{name}' in {os.path.basename(path)}")
    elif survival:
        already.append("survival prompt: " + pre["survival"]["why"])

    if tutorials and not pre["tutorials"]["ok"]:
        sec, key, want = TUTORIALS_KEY
        # Write the key's HOME file. A copy in another ini is inert rather than
        # an override (see the preflight note), so it is surfaced as a warning
        # to delete — never as a reason to refuse the fix that actually works.
        target = _ci(pre["ini_base"], TUTORIALS_HOME)
        if not target:
            raise HarnessError(
                f"no {TUTORIALS_HOME} in {pre['ini_base']} to edit for '{profile}'")
        _backup(target)
        _ini_set(target, sec, key, want)
        if _ini_find(_ini_read(target), sec, key) != want:
            raise HarnessError(f"{target}: [{sec}] {key} did not read back {want}")
        changed.append(f"set [{sec}] {key}={want} in {os.path.basename(target)}")
    elif tutorials:
        already.append(f"tutorials: {TUTORIALS_KEY[1]} already "
                       f"{pre['tutorials']['home'][1]!r} in {TUTORIALS_HOME}")

    return {"instance": instance, "profile": profile, "consent": consent,
            "changed": changed, "already": already,
            "warnings": pre["warnings"],
            "note": "start MO2 after this — it reads modlist.txt at launch",
            "verify_in_game": "start a new game and confirm neither popup appears"}


# --------------------------------------- pre-launch: the idle vanity camera --
#
# Whenever the FREE camera is off, the picture is the player's own third-person
# camera, and after fAutoVanityModeDelay seconds without input (120 by default)
# the engine starts spinning it round the body — every screenshot and every
# recorded frame from then on is of somewhere else. Piranha caught it on
# 2026-09-05 (a goat block filmed from the player camera: frames of a turning
# wall). The free camera is immune (0.00 u over 200 s, measured 2026-09-01);
# the player camera is not. The exe registers bDisableAutoVanityMode:Camera and
# fAutoVanityModeDelay:Camera (read out of SkyrimSE.exe 1.7.104's own strings,
# 2026-09-06); STEP's Skyrim.ini [Camera] page documents both. The key's home
# is skyrim.ini's [Camera] — the same one-home rule as bShowTutorials.

VANITY_KEY = ("Camera", "bDisableAutoVanityMode", "1")
VANITY_HOME = "skyrim.ini"


def vanity_preflight(instance, profile, my_games=None):
    """Read-only: is the idle vanity camera disabled in this profile's inis?
    {ok, home: (path, value) | None, stray: [(path, value)], missing: [...]}.
    A copy in skyrimprefs.ini is reported as stray (inert, not an override)."""
    files, why, base = profile_inis(instance, profile, my_games)
    sec, key, want = VANITY_KEY
    found = [(p, _ini_find(_ini_read(p), sec, key)) for p in files]
    found = [(p, v) for p, v in found if v is not None]
    home = next((pair for pair in found
                 if os.path.basename(pair[0]).lower() == VANITY_HOME), None)
    stray = [pair for pair in found if pair is not home]
    missing, warnings = [], []
    if home is None:
        missing.append(f"set [{sec}] {key}={want} in this profile's {VANITY_HOME}")
    elif home[1].strip() != want:
        missing.append(f"[{sec}] {key} is {home[1]!r} in {VANITY_HOME} — set it to {want}")
    for p, v in stray:
        warnings.append(f"[{sec}] {key}={v} in {os.path.basename(p)} is inert; the key "
                        f"belongs to {VANITY_HOME}; delete it so it cannot mislead")
    return {"instance": instance, "profile": profile, "ini_base": base, "why": why,
            "home": home, "stray": stray, "missing": missing, "warnings": warnings,
            "ok": not missing}


@_profile_write
def quiet_vanity(instance, profile, consent=None, my_games=None):
    """APPLY [Camera] bDisableAutoVanityMode=1 to one MO2 profile's skyrim.ini.
    Same contract as quiet_popups: `consent` ('<who>, <date>') is required,
    refuses while MO2 or the game is running, backs the file up once, reads
    the write back. The postcondition is the key in its home ini — which
    proves the setting is where the engine looks, not that the camera holds
    still; confirm that once per instance by leaving the player camera idle
    past the delay and reading `camera get` (the check crosscheck1.py runs
    with CC_VANITY_CHECK=1, 2026-09-06)."""
    if not (isinstance(consent, str) and consent.strip()):
        raise HarnessError(
            "quiet_vanity edits the user's MO2 profile ini and needs consent='<who>, "
            "<date>' — ask first, and only on a dev/testing instance. Use "
            "vanity_preflight() to report without writing.")
    busy, _ = instance_blockers(instance)
    if busy:
        raise HarnessError(f"close {', '.join(busy)} first")
    pre = vanity_preflight(instance, profile, my_games)
    sec, key, want = VANITY_KEY
    if pre["ok"]:
        return {"instance": instance, "profile": profile, "consent": consent, "changed": [],
                "already": [f"{key} already {pre['home'][1]!r} in {VANITY_HOME}"], "warnings": pre["warnings"]}
    target = _ci(pre["ini_base"], VANITY_HOME)
    if not target:
        raise HarnessError(f"no {VANITY_HOME} in {pre['ini_base']} to edit for '{profile}'")
    _backup(target)
    _ini_set(target, sec, key, want)
    if _ini_find(_ini_read(target), sec, key) != want:
        raise HarnessError(f"{target}: [{sec}] {key} did not read back {want}")
    return {"instance": instance, "profile": profile, "consent": consent,
            "changed": [f"set [{sec}] {key}={want} in {os.path.basename(target)}"],
            "already": [], "warnings": pre["warnings"],
            "verify_in_game": "leave the player camera idle for longer than fAutoVanityModeDelay "
                              "(120 s by default) and read `camera get`: the yaw must not walk"}


# ------------------------------------------- pre-launch: the arm's plugin set --
#
# MO2 2.5.2 re-enables a disabled plugin that an ENABLED plugin names as a
# master — on launch, silently, rewriting plugins.txt as it starts. Measured
# 2026-09-03: a profile copy with one patch unstarred read "one line apart" on
# disk, and the game loaded the patch anyway, because six enabled sibling
# patches list it in their MAST entries. So "unstar the plugin" is not an arm;
# "unstar the plugin and the closure of everything that masters it" is, and
# set_arm() takes that closure from the plugin headers themselves — never from
# a name. Its postcondition is the FILE. The arm's postcondition is the running
# game's `inspect kind=mods`, which is assert_arm() — call it after the load,
# with a plugin that MUST be present as the positive control.
#
# Two neighbours, both proven by hand in the same arm before they came here:
# select_profile() (ModOrganizer.ini's selected_profile decides which profile
# the SKSE shortcut launches) and restore_loadorder() (MO2 rewrites the
# profile's loadorder.txt on exit, so an arm's second launch inherits a
# reordered file). Every one of these edits an MO2 profile, so every one
# refuses while MO2 or the game is running, backs the file up once, writes,
# and reads back.

ARM_BAK_SUFFIX = ".pre-setarm-bak"
PROFILE_BAK_SUFFIX = ".pre-selectprofile-bak"
LOADORDER_BAK_SUFFIX = ".pre-restoreloadorder-bak"
MO2_EXES = ("ModOrganizer.exe", "SkyrimSE.exe", "SkyrimVR.exe")


def _refuse_if_running(instance):
    """Refuse while this instance's MO2 or the game runs; return the other instances' MO2s it ignored."""
    busy, ignored = instance_blockers(instance)
    if busy:
        raise HarnessError(
            f"close {', '.join(busy)} first — MO2 rewrites the profile's list files and "
            "ModOrganizer.ini from memory on exit and would revert this")
    return ignored


# Each fixed backup has one startup digest. An interrupted driver's files
# require the independently recorded digest for explicit recovery.
_backup_hashes = {}


def _verified_bytes(path, digest):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise HarnessError(f"cannot read backup {path}: {e}") from e
    if hashlib.sha256(data).hexdigest() != digest:
        raise HarnessError(f"backup {path} does not match the startup SHA-256")
    return data


def _create_backup(path, data):
    try:
        with open(path, "xb") as f:
            f.write(data)
    except FileExistsError as e:
        raise HarnessError(f"unclaimed backup {path} already exists, recover it before continuing") from e
    except OSError as e:
        raise HarnessError(f"cannot create backup {path}: {e}") from e


def _replace_bytes(path, data):
    """Publish only complete bytes, in the destination's directory."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(path), delete=False) as f:
            tmp = f.name
            f.write(data)
        os.replace(tmp, path)
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def _backup_as(path, suffix):
    bak = path + suffix
    if bak not in _backup_hashes:
        with open(path, "rb") as f:
            original = f.read()
        _create_backup(bak, original)
        _backup_hashes[bak] = hashlib.sha256(original).hexdigest()
    _verified_bytes(bak, _backup_hashes[bak])
    return bak


def _restore_backup(path, suffix, backup_sha256):
    bak = path + suffix
    digest = _backup_hashes.get(bak, backup_sha256)
    if not digest or (backup_sha256 is not None and backup_sha256 != digest):
        raise HarnessError(f"no matching startup SHA-256 for {bak}, recovery requires backup_sha256=")
    data = _verified_bytes(bak, digest)
    try:
        _replace_bytes(path, data)
        if _sha256_file(path) != digest:
            raise HarnessError(f"{path} does not read back identical to the startup file")
        _verified_bytes(bak, digest)
        os.remove(bak)
    except OSError as e:
        raise HarnessError(f"restore of {path} failed, check {bak}: {e}") from e
    _backup_hashes.pop(bak, None)


def _read_lines(path):
    """(lines, newline, bom) of a text file, verbatim, so a rewrite changes
    only the lines it means to."""
    raw = Path(path).read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in text else "\n"
    return text.split(nl), nl, bom


def _plugins_path(prof_dir):
    p = _ci(prof_dir, "plugins.txt")
    if not p:
        raise HarnessError(f"no plugins.txt in {prof_dir}")
    return p


def _plugins_rows(path):
    """[(enabled, name)] in file order, comments skipped. '*' = enabled."""
    rows = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        rows.append((t.startswith("*"), t.lstrip("*").strip()))
    return rows


def enabled_plugins(instance, profile):
    """The plugins this profile's plugins.txt enables, in file order."""
    return [n for on, n in _plugins_rows(_plugins_path(_profile_dir(instance, profile))) if on]


def plugin_masters(path):
    """The MAST entries of a plugin's TES4 header, in order — read from the
    file. A master list guessed from a name is how the rule this section
    enforces was learned. Raises HarnessError on a file without a TES4 header."""
    with open(path, "rb") as f:
        head = f.read(24)
        if len(head) < 24 or head[:4] != b"TES4":
            raise HarnessError(f"{path}: not a Bethesda plugin (no TES4 header)")
        data = f.read(struct.unpack("<I", head[4:8])[0])
    masters, i, override = [], 0, None
    while i + 6 <= len(data):
        sig = data[i:i + 4]
        ln = struct.unpack("<H", data[i + 4:i + 6])[0]
        i += 6
        if sig == b"XXXX":                # the oversize-subrecord escape
            override = struct.unpack("<I", data[i:i + 4])[0]
            i += ln
            continue
        if override is not None:
            ln, override = override, None
        if sig == b"MAST":
            masters.append(data[i:i + ln].split(b"\0", 1)[0].decode("cp1252", "replace"))
        i += ln
    return masters


def _mo2_ini_path(instance):
    p = _ci(instance, "ModOrganizer.ini")
    if not p:
        raise HarnessError(f"no ModOrganizer.ini in {instance}")
    return p


def _mo2_ini_value(instance, key):
    """One `key=` value of ModOrganizer.ini, with MO2's @ByteArray(...) wrapper
    and its doubled backslashes undone. None when the key is absent."""
    with open(_mo2_ini_path(instance), encoding="utf-8", errors="replace") as f:
        txt = f.read()
    m = re.search(r"^" + re.escape(key) + r"=(.*)$", txt, re.M)
    if not m:
        return None
    v = m.group(1).strip()
    m2 = re.match(r"@ByteArray\((.*)\)$", v)
    if m2:
        v = m2.group(1)
    return v.replace("\\\\", "\\")


def _mod_roots(instance, modlist_rows):
    """[(mod, {lower-case root file names})] for the ENABLED mods, highest
    priority first. Plugins live at a mod folder's root, so only roots are
    listed — one listdir per mod, not a walk."""
    out = []
    for state, mod in modlist_rows:
        if state != "+":
            continue
        try:
            names = {f.lower() for f in os.listdir(os.path.join(instance, "mods", mod))}
        except OSError:
            names = set()
        out.append((mod, names))
    return out


def _plugin_file(instance, name, roots, data_dir=None):
    """Where the VFS takes this plugin from: MO2's overwrite folder, then the
    highest-priority enabled mod whose root carries it, then the game's Data
    folder. None when it is nowhere."""
    want = name.lower()
    p = _ci(os.path.join(instance, "overwrite"), name)
    if p:
        return p
    for mod, names in roots:
        if want in names:
            return _ci(os.path.join(instance, "mods", mod), name)
    if data_dir:
        return _ci(data_dir, name)
    return None


def arm_closure(instance, profile, disable):
    """READ-ONLY: what set_arm would unstar, and why — the requested plugins
    plus every enabled plugin that masters one of them, transitively, read
    from the TES4 headers. Returns {disable: {name: reason}, plugins_file,
    rows, masters}. Refuses a plugin the profile does not list, and an
    enabled plugin whose file cannot be found (its masters cannot be read,
    and guessing them is the failure this exists to prevent)."""
    prof = _profile_dir(instance, profile)
    ppath = _plugins_path(prof)
    rows = _plugins_rows(ppath)
    names = {n.lower(): n for _on, n in rows}
    missing = [d for d in disable if d.lower() not in names]
    if missing:
        raise HarnessError(f"{ppath}: not in this profile's plugins.txt: {missing} — a plugin "
                           "the profile does not list cannot be an arm's variable")
    disabled = {names[d.lower()]: "requested" for d in disable}
    roots = _mod_roots(instance, _modlist(_modlist_path(prof)))
    game = _mo2_ini_value(instance, "gamePath")
    data_dir = os.path.join(game, "Data") if game else None
    masters, unfound = {}, []
    for on, n in rows:
        if not on or n in disabled:
            continue
        path = _plugin_file(instance, n, roots, data_dir)
        if not path:
            unfound.append(n)
            continue
        masters[n] = plugin_masters(path)
    if unfound:
        raise HarnessError(
            f"cannot find the plugin file for enabled plugin(s) {unfound} in overwrite/, any "
            f"enabled mod folder, or {data_dir} — their masters cannot be read, so the closure "
            "cannot be taken. Fix the modlist (or MO2's gamePath) and re-run.")
    changed = True
    while changed:
        changed = False
        low = {d.lower() for d in disabled}
        for on, n in rows:
            if not on or n in disabled:
                continue
            hit = [m for m in masters[n] if m.lower() in low]
            if hit:
                disabled[n] = f"masters {names.get(hit[0].lower(), hit[0])}"
                changed = True
    return {"disable": disabled, "plugins_file": ppath, "rows": rows, "masters": masters}


@_profile_write
def set_arm(instance, profile, disable, consent=None, reference_profile=None):
    """Take plugins OUT of an arm in one MO2 profile: unstar `disable` in its
    plugins.txt together with the closure of every enabled plugin that
    masters one of them (arm_closure), so MO2 has nothing to re-enable on
    launch. Returns what it unstarred and why ({plugin: "requested" |
    "masters X"}), the enabled counts before and after, and — with
    reference_profile — the enabled-set difference against that profile.

    `consent` is REQUIRED ("<who>, <date>"): this edits the user's profile,
    so it is for a testing instance or one the user has said may be changed.
    Refuses while MO2 or the game runs, backs the file up once to
    plugins.txt.pre-setarm-bak, keeps every other line verbatim, and reads
    back: the closure is unstarred and nothing else changed.

    Postcondition, and what it does NOT prove: the FILE says what the arm
    should be. Whether the running game agrees is assert_arm() after the
    load — never the file. (Closure verified against the lab profile whose
    six sibling patches re-enabled the JK's–OCW patch, 2026-09-03.)"""
    if not (isinstance(consent, str) and consent.strip()):
        raise HarnessError("set_arm edits the user's MO2 profile and needs consent='<who>, "
                           "<date>' — ask first, and only on a dev/testing instance. "
                           "arm_closure() reports what it would do without writing.")
    _refuse_if_running(instance)
    c = arm_closure(instance, profile, disable)
    disabled, ppath = c["disable"], c["plugins_file"]
    before = [n for on, n in c["rows"] if on]
    low = {d.lower() for d in disabled}
    lines, nl, bom = _read_lines(ppath)
    for i, line in enumerate(lines):
        t = line.strip()
        if t.startswith("*") and t[1:].strip().lower() in low:
            lines[i] = t[1:].strip()
    bak = _backup_as(ppath, ARM_BAK_SUFFIX)
    _write_keeping_bom(ppath, lines, nl, bom)
    after = [n for on, n in _plugins_rows(ppath) if on]
    still = [n for n in after if n.lower() in low]
    if still:
        raise HarnessError(f"{ppath}: still enabled after the write: {still}")
    if set(after) != set(before) - set(disabled):
        raise HarnessError(f"{ppath}: lines other than the closure changed: "
                           f"before {len(before)} enabled, after {len(after)}, "
                           f"closure {len(disabled)}")
    out = {"instance": instance, "profile": profile, "consent": consent,
           "requested": list(disable), "disabled": disabled,
           "enabled_before": len(before), "enabled_after": len(after),
           "plugins_file": ppath, "backup": bak, "backup_sha256": _backup_hashes[bak],
           "note": "the file is this helper's postcondition; the arm's is the running game — "
                   "assert_arm(present=[...], absent=[...]) after the load"}
    if reference_profile:
        ref = enabled_plugins(instance, reference_profile)
        out["reference"] = {"profile": reference_profile,
                            "only_in_reference": sorted(set(ref) - set(after)),
                            "only_here": sorted(set(after) - set(ref))}
    return out


@_profile_write
def restore_plugins(instance, profile, *, backup_sha256=None):
    """Put plugins.txt.pre-setarm-bak back, byte-identical, and drop the
    backup. Refuses while MO2 or the game runs."""
    _refuse_if_running(instance)
    ppath = _plugins_path(_profile_dir(instance, profile))
    _restore_backup(ppath, ARM_BAK_SUFFIX, backup_sha256)
    return {"restored": ppath, "enabled": len(enabled_plugins(instance, profile))}


def loaded_plugins():
    """Every plugin the RUNNING game lists (regular then light), or [] — which
    at the main menu means "nothing is loaded", not "no plugins"."""
    plugins, lights = _load_index()
    return [e["name"] for e in plugins] + [e["name"] for e in lights]


def assert_arm(present, absent=()):
    """THE arm's postcondition, in the running game: every plugin in `present`
    is loaded and none in `absent` is. `present` may not be empty — an
    absence proves nothing without a presence through the same code path
    (the positive control that caught the re-enabled patch, 2026-09-03).
    Call it after the load; `inspect kind=mods` answers nothing at the main
    menu, and that is refused here rather than read as an empty arm."""
    if not present:
        raise HarnessError("assert_arm needs at least one plugin in present= — an absence "
                           "proves nothing without a presence through the same code path")
    rows = loaded_plugins()
    if not rows:
        raise HarnessError("inspect kind=mods lists no plugins: nothing is loaded (it answers "
                           "nothing at the main menu). Assert the arm after the coc.")
    have = {r.lower() for r in rows}
    missing = [p for p in present if p.lower() not in have]
    leaked = [a for a in absent if a.lower() in have]
    if missing or leaked:
        _fail(f"arm is wrong in the running game ({len(rows)} plugins): missing {missing}, "
              f"present but must be absent {leaked}", "arm")
    return {"plugins": len(rows), "present": list(present), "absent": list(absent)}


def selected_profile(instance):
    """What ModOrganizer.ini says the SKSE shortcut will launch."""
    return _mo2_ini_value(instance, "selected_profile")


@_profile_write
def select_profile(instance, profile=None, restore=False, *, backup_sha256=None):
    """Set ModOrganizer.ini's selected_profile — the profile MO2 launches
    from its shortcut — with MO2 and the game CLOSED (MO2 rewrites the file
    from memory on exit). Backs the ini up once to
    ModOrganizer.ini.pre-selectprofile-bak, edits that one line, and reads
    back. restore=True puts the backup back byte-identical and removes it,
    so the next call starts a fresh backup. (Both directions verified on
    the lab instance, 2026-09-03.)"""
    ini = _mo2_ini_path(instance)
    bak = ini + PROFILE_BAK_SUFFIX
    ignored_mo2 = _refuse_if_running(instance)
    if restore:
        _restore_backup(ini, PROFILE_BAK_SUFFIX, backup_sha256)
        return {"restored": True, "selected_profile": selected_profile(instance),
                "byte_identical": True, "ignored_mo2": ignored_mo2}
    if not profile:
        raise HarnessError("select_profile needs profile= (or restore=True)")
    _profile_dir(instance, profile)
    was = selected_profile(instance)
    with open(ini, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    new, n = re.subn(r"^(selected_profile=@ByteArray\()[^)]*(\))",
                     lambda m: m.group(1) + profile + m.group(2), text, count=1, flags=re.M)
    if n != 1:
        raise HarnessError(f"{ini}: no selected_profile=@ByteArray(...) line to edit")
    _backup_as(ini, PROFILE_BAK_SUFFIX)
    _replace_bytes(ini, new.encode("utf-8"))
    got = selected_profile(instance)
    if got != profile:
        raise HarnessError(f"{ini}: selected_profile reads {got!r}, not {profile!r}")
    return {"selected_profile": got, "was": was, "backup": bak,
            "backup_sha256": _backup_hashes[bak], "ignored_mo2": ignored_mo2}


@_profile_write
def restore_loadorder(instance, profile, reference_profile):
    """Copy the reference profile's loadorder.txt over this profile's and
    return the diff it undid. MO2 rewrites loadorder.txt on exit — it
    appended 21 disabled patches and moved a plugin above USSEP on one exit
    (2026-09-01), and reordered disabled patches on every exit since — so an
    arm's second launch inherits a file its pre-flight never saw. Refuses
    while MO2 or the game runs; backs the file up once to
    loadorder.txt.pre-restoreloadorder-bak; reads back byte-identical to
    the reference. (Verified on the lab's Test4 pair, 2026-09-03.)"""
    _refuse_if_running(instance)
    a = _ci(_profile_dir(instance, profile), "loadorder.txt")
    b = _ci(_profile_dir(instance, reference_profile), "loadorder.txt")
    if not a or not b:
        raise HarnessError(f"loadorder.txt missing: {profile}={a}, {reference_profile}={b}")
    ra, rb = Path(a).read_bytes(), Path(b).read_bytes()
    if ra == rb:
        return {"changed": False, "path": a, "diff": []}
    diff = list(difflib.unified_diff(
        ra.decode("utf-8-sig").splitlines(), rb.decode("utf-8-sig").splitlines(),
        fromfile=f"{profile}/loadorder.txt (as MO2 left it)",
        tofile=f"{reference_profile}/loadorder.txt (restored)", lineterm=""))
    bak = _backup_as(a, LOADORDER_BAK_SUFFIX)
    shutil.copy2(b, a)
    if Path(a).read_bytes() != rb:
        raise HarnessError(f"{a} does not read back identical to {b}")
    return {"changed": True, "path": a, "backup": bak, "backup_sha256": _backup_hashes[bak], "diff": diff}


# --------------------------------------------------------------- game state --

def _reply_ok(r):
    return (isinstance(r, dict) and not failed(r) and "_httpError" not in r
            and "_transport" not in r and not r.get("error") and r.get("ok") is not False
            and r.get("rejected") is not True)


def scene(timeout=12):
    return post("inspect", {"kind": "scene"}, timeout=timeout)


def _main_menu(r):
    return any(isinstance(m, dict) and m.get("name") == "Main Menu"
               for m in (r.get("blockedBy") or []))


def _read_cell(timeout=12):
    """Return a loaded cell or a confirmed menu. Unknown readings cannot authorize travel."""
    r = scene(timeout=timeout)
    if not _reply_ok(r):
        raise HarnessError(f"scene unreadable: {r}")
    cell = r.get("cell")
    if cell is None:
        if r.get("playerLoaded") is True:
            raise HarnessError("scene claims a loaded player without a cell")
        if _main_menu(r):
            return None
        menus = post("menu", {"action": "list"}, timeout=timeout)
        if _reply_ok(menus) and (_main_menu(menus) or (
                isinstance(menus.get("openMenus"), list) and "Main Menu" in menus["openMenus"])):
            return None
        raise HarnessError(f"neither a loaded cell nor the main menu was confirmed: {menus}")
    if (not isinstance(cell, dict) or not isinstance(cell.get("formId"), str)
            or not re.fullmatch(r"(?:0x)?[0-9a-f]{1,8}", cell["formId"], re.I)
            or not int(cell["formId"], 16) or _main_menu(r)):
        raise HarnessError(f"unknown or contradictory cell identity: {cell}")
    return cell


def _cell_name(cell):
    name = cell.get("editorId")
    if not isinstance(name, str) or not name.strip():
        raise HarnessError(f"loaded cell has no EditorID: {cell}")
    return name


def require_main_menu():
    cell = _read_cell()
    if cell is not None:
        raise HarnessError(f"a game is ALREADY loaded (cell {cell}), refusing a fresh start")
    return True


def loaded():
    """The cell's EditorID or None at the main menu. Unreadable or unnamed raises."""
    cell = _read_cell()
    return _cell_name(cell) if cell is not None else None


def _wait_cell(limit, poll, target=None):
    with _op("wait_loaded") as op:
        op.run.stage("cell-load", "waiting for a cell to finish loading")
        deadline = time.monotonic() + limit
        last = None
        while (left := deadline - time.monotonic()) > 0:
            _check_game_alive()
            try:
                cell = _read_cell(timeout=min(12, left / 2))
                last = _cell_name(cell) if cell else None
            except HarnessError as e:
                last = str(e)
            else:
                if cell and (target is None or last.casefold() == target.casefold()):
                    op.run.note(f"loaded {last}").tally(ok=1)
                    return cell
            op.alive(f"waiting for {target or 'a cell'}, last read: {last}")
            time.sleep(max(0, min(poll, deadline - time.monotonic())))
        op.run.tally(inconclusive=1).note(f"no match within {limit}s: {last}")
        return None


def wait_loaded(limit=420, poll=5):
    cell = _wait_cell(limit, poll)
    return _cell_name(cell) if cell else None


def clear_modals(n=6):
    """Answer message boxes with `accept`; CLOSE every other open menu.
    `messageBoxOpen: false` is NOT "the game is running" — a fresh game's
    Tutorial Menu kept the clock frozen for three probes after `accept` had
    cleared the message box, and each probe read as a clean negative
    (measured 2026-09-01). The clock is the only proof — see unpause()."""
    for _ in range(n):
        m = post("menu", {"action": "list"}, timeout=12)
        if (not _reply_ok(m) or not isinstance(m.get("openMenus"), list)
                or _main_menu(m) or "Main Menu" in m["openMenus"]):
            raise HarnessError(f"cannot confirm in-game menus: {m}")
        if m.get("messageBoxOpen"):
            if not _reply_ok(post("menu", {"action": "accept", "index": 0}, timeout=12)):
                raise HarnessError("message box acceptance failed")
            time.sleep(1.5)
            continue
        stuck = [x for x in (m.get("openMenus") or []) if x not in BENIGN_MENUS]
        if not stuck:
            return True
        for name in stuck:
            if not _reply_ok(post("menu", {"action": "close", "name": name}, timeout=12)):
                raise HarnessError(f"menu close failed: {name}")
        time.sleep(1.5)
    return False


def running(samples=3, gap=2.0):
    """Is the game RUNNING, not merely answering? The tell is a gameHour that
    does not advance. Returns (ok, hours)."""
    hours = []
    for i in range(samples):
        hours.append(scene().get("gameHour"))
        if i < samples - 1:
            time.sleep(gap)
    ok = (len([h for h in hours if isinstance(h, (int, float))]) == samples
          and len(set(hours)) > 1)
    return ok, hours


def unpause(tries=3, strict=True):
    """clear_modals, then PROVE it by watching the clock. With strict (the
    default) a clock that will not move is a hard stop, not a warning —
    everything measured against a frozen world is a plausible wrong number.
    (Verified 2026-09-01.)"""
    hours = []
    for _ in range(tries):
        clear_modals()
        ok, hours = running(samples=3, gap=1.5)
        if ok:
            return True, hours
    if strict:
        _fail(f"game will not unpause: gameHour stuck at {hours}", "unpause")
    return False, hours


def assert_running():
    """Raise unless gameHour advances across samples."""
    ok, hours = running()
    if not ok:
        _fail(f"game answers but is not running: gameHour {hours}", "not-running")
    return hours


def player_dead():
    """True/False, or None when the call itself failed."""
    v = ret("Actor", "IsDead", PLAYER)
    return v if isinstance(v, bool) else None


def assert_alive(where=""):
    """Death is not just a lost trial: it AUTO-LOADS A SAVE, silently
    converting a fresh-game arm into a save-load arm — the one confound the
    fresh-game rule exists to avoid. Abort the run instead of measuring on.
    (Verified 2026-09-01.)"""
    dead = player_dead()
    if dead is None:
        raise HarnessError(f"could not verify survival at {where or 'checkpoint'}")
    if dead:
        _fail(f"player is DEAD at {where or 'checkpoint'}: the game will "
              "auto-load a save; every arm after this would be a save-load arm "
              "reported as fresh-game. Re-run from a fresh launch.", "player-dead")


def player_falling(samples=3, gap=1.2, drop=60.0):
    """(falling, zs). Two consecutive z drops beyond `drop` say yes; None
    means the player could not be read. A falling player also UNLOADS the
    cell the actors are in, so downstream symptoms ("actor not loaded")
    appear far from this cause. (Verified 2026-09-01.)"""
    zs = []
    for i in range(samples):
        p = pos(PLAYER)
        zs.append(None if not p else p[2])
        if i < samples - 1:
            time.sleep(gap)
    if any(z is None for z in zs):
        return None, zs
    return all(zs[i] - zs[i - 1] < -drop for i in range(1, len(zs))), zs


def in_combat(form=PLAYER):
    """True/False, or None when the call failed. A commanded walk interrupted
    by combat looks exactly like a pathing failure — sample this alongside
    position on anything unattended."""
    v = ret("Actor", "IsInCombat", form)
    return None if failed(v) else bool(v)


def protect_body(log=None, note="", god=True, combat_ai=False, detection=False):
    """The player body is almost never the subject of a DevBench measurement,
    and a fresh-game prisoner dropped at a coc marker is prey: on 2026-09-06 a
    guard in an overhaul's rebuilt shop killed one inside 30 s, the game
    auto-loaded an old save from another cell, and every later "frame" of
    that launch was black. Call this ONCE right after new_game_at_cell /
    new_game_at_ref, before the first measurement: god mode ON (`tgm`,
    a toggle — from a fresh game one call means on), combat AI OFF (`tcai`,
    a toggle — nobody attacks anybody), detection OFF (`tdetect` — nobody
    notices the body). Each is a toggle and each changes actor behaviour a
    test may care about, so every call is recorded in the run log with the
    console's own reply where the capture returns one (it is not universal).
    Pass god=False / combat_ai=True / detection=True to keep a layer off when
    the test IS about damage, combat or detection. Read the flags as "leave
    this system as it is": combat_ai=True means combat AI STAYS ON, it does
    not mean "protect me from combat AI" — two drivers passed
    combat_ai=True, detection=True under a "combat not under test" note and
    ran every launch with both systems live. Returns {layer: reply}; the
    reply is the harness's CALL-FAILED marker whenever the console capture
    returns no markers, which is what every such call has returned so far,
    so a caller cannot verify the toggle state from this return value."""
    out = {}
    if god:
        out["tgm"] = god_mode(log, note=note or "protect_body")
    if not combat_ai:
        out["tcai"] = exec_read("tcai")
    if not detection:
        out["tdetect"] = exec_read("tdetect")
    if log:
        log.rec(step="protect_body", note=note, layers=out)
    return out


def god_mode(log=None, note=""):
    """Toggle god mode (`tgm` is a TOGGLE, not a setter — from a fresh game it
    starts OFF, so one call after new_game_* means ON). Records the toggle in
    the run log, because god mode changes actor behaviour in ways a future
    test may care about. Returns whatever the console printed, which may be
    empty (capture is not universal). Layering: prevent (coc), detect
    (player_falling), survive (tgm), abort (assert_alive)."""
    lines = exec_read("tgm")
    if log:
        log.rec(step="god_mode_toggle", note=note, console=lines)
    return lines


# -------------------------------------------------------- new game & travel --

def _travel_command(command):
    if _session:
        _bind_endpoint(health())
    r = post("console", {"action": "exec", "command": command}, timeout=15)
    if (not _reply_ok(r) or r.get("completed") is False
            or not (r.get("queued") is True or r.get("completed") is True)):
        raise HarnessError(f"no acknowledgement for {command!r}: {r}")


def _require_cell(expected=None):
    cell = _read_cell()
    if not cell or (expected and (cell["formId"] != expected["formId"]
                                  or _cell_name(cell).casefold() != _cell_name(expected).casefold())):
        raise HarnessError(f"cell changed: expected {expected or 'a loaded cell'}, got {cell}")
    return cell


def _settled_destination(command, target, settle, limit, poll):
    _travel_command(command)
    cell = _wait_cell(limit, poll, target)
    if not cell:
        raise HarnessError(f"{command} never produced the intended cell")
    time.sleep(settle)
    _require_cell(cell)
    if not clear_modals(6):
        raise HarnessError("menus still blocking the destination")
    assert_alive(command)
    return _require_cell(cell)


def new_game_at_cell(cell_editor_id, settle=12, *, limit=420):
    """Start from a confirmed menu and recheck the requested cell after settling."""
    require_main_menu()
    return _cell_name(_settled_destination(f"coc {cell_editor_id}", cell_editor_id, settle, limit, 5))


def new_game_at_ref(form_id, settle=12):
    """A fresh game must land in the requested persistent reference's parent cell."""
    require_main_menu()
    cell = _settled_destination(f"player.moveto {form_id}", None, settle, 420, 5)
    ref = ret("ObjectReference", "GetParentCell", form_id)
    parent = ref if isinstance(ref, str) else _formid_of(ref)
    if not parent or str(parent).casefold() != str(cell["formId"]).casefold():
        raise HarnessError(f"cannot confirm destination of {form_id}: parent={parent}, landed={cell}")
    return _cell_name(_require_cell(cell))


def move_within_cell(x, y, z, tol_xy=120.0, tol_z=300.0, storey_tol=200.0, *, expected_cell=None):
    """Teleport the player to (x,y,z) in the CURRENT cell, atomically, with the
    postcondition asserted: position within tolerance, SAME cell, not falling,
    not dead. For any other cell use goto_cell — a real transition.

    The spot must be ON the storey, not merely at its height — a multi-storey
    interior's floor can be a ring round a void. Take spots from a worklist
    shot's `feet` (the planner's placement-tested point; see shot_spot) rather
    than typing them. A landing more than `storey_tol` from the requested z is
    reported as "fell to another storey"; `tol_xy` may be widened by a caller
    that knows the furniture is dense (the contact runner used 260 u), never
    by default. (Both failure messages measured 2026-09-03.)

    Mechanism: an XMarker placed at the target (its own landing asserted by
    marker()), then `player.moveto` — one engine-mediated move. The previous
    per-axis `player.setpos` staging is gone because both of its failure modes
    were measured 2026-09-02: x and y apply first at the OLD z, which over a
    drop is a fall (it killed a god-modeless player on ravine ledges before
    the z line ran), and the engine can reject the staged result outright,
    leaving the player at the start while every call returns clean. The
    marker+moveto form was verified the same session — it landed the player
    exactly on the asserted marker on the ground the staged form died over.

    One inert persistent XMarker is left behind per call; a fresh game per arm
    bounds the litter. A cached reusable marker was rejected: SetPosition on a
    reference whose cell has unloaded silently does nothing, so reuse would
    reintroduce a silent no-op path."""
    before = _require_cell(expected_cell)["formId"]
    if _session:
        _bind_endpoint(health())
    m = marker(x, y, z)
    _travel_command(f"player.moveto {m}")
    time.sleep(2.5)
    if not clear_modals(4):
        raise HarnessError("menus still blocking the landing")
    time.sleep(1.5)
    p = pos(PLAYER)
    falling, zs = player_falling()
    assert_alive("move_within_cell")
    after = _require_cell(expected_cell)["formId"]
    if (not p or falling is not False or after != before
            or dist2(p, (x, y, z)) > tol_xy or abs(p[2] - z) > tol_z):
        # Name the failure the caller can act on. A landing a storey or more
        # from the requested z is not a tolerance miss: the coordinate was AT
        # the storey's height but not ON the storey (a tower interior's floor
        # is a ring round a void — (430, -230, 0) in one put the player 765 u
        # down, 2026-09-03). The fix is a spot the planner's placement test
        # passed — a worklist shot's `feet` — not a wider tolerance.
        why = ""
        if p and abs(p[2] - z) > storey_tol:
            why = (f" — FELL TO ANOTHER STOREY: landed {p[2] - z:+.0f} u from the requested z. "
                   "The spot was at the storey's height, not on the storey; take one from a "
                   "worklist shot's `feet` (shot_spot), never a coordinate typed at the floor's z")
        elif p and dist2(p, (x, y, z)) > tol_xy and abs(p[2] - z) <= tol_z:
            why = (f" — pushed {dist2(p, (x, y, z)):.0f} u sideways on landing (dense furniture "
                   "does this; the caller may pass tol_xy= where it knows why)")
        _fail(f"move_within_cell postcondition failed: pos={p} falling={falling} "
              f"zs={zs} cell {before}->{after} target={(x, y, z)}{why}", "move-within-cell")
    return p


def goto_cell(cell_editor_id, x, y, z, tol_xy=120.0, tol_z=300.0, tries=3):
    """Put the player at (x,y,z) in `cell`, crossing cells with `coc`, NEVER
    setpos. `player.setpos` across a cell boundary does not trigger a cell
    transition: the player arrives before collision has streamed in, falls
    through the world, and can die — which auto-loads a save and silently
    converts a fresh-game arm into a save-load arm. Nothing in-band reports
    it; a human watching the screen caught it. This function is the fix.
    (Measured 2026-09-01.)"""
    # Keep the tries argument for existing drivers. Never replay a mutation
    # whose result is unknown, or coc into the cell already loaded.
    if tries < 1:
        raise HarnessError("travel needs at least one attempt")
    cell = _require_cell()
    if _cell_name(cell).casefold() != cell_editor_id.casefold():
        cell = _settled_destination(f"coc {cell_editor_id}", cell_editor_id, 6, 120, 3)
    return move_within_cell(x, y, z, tol_xy, tol_z, expected_cell=cell)


def read_at_load(cell, refs, schedule=(0, 1, 2, 4, 8), limit=180):
    """`coc` into `cell` (a NEW GAME when nothing is loaded, a transition
    otherwise) and read plugin-defined refs in the FIRST SECONDS after the
    cell loads — before any menu poll or unpause(). Returns {cell,
    fresh_game, t_loaded, fids, rows}: one row per scheduled second,
    {t, player, <name>: {pos, loaded}}.

    Why: movable items are settled by the time the cell reports loaded —
    three soul gems and a chitin whose host had been taken away were at rest
    0.4 s after `coc` reported the cell, with the player 600 u away at the
    coc marker; a series that starts after the player walks over measures
    nothing (2026-09-03). The runtime FormIDs come from ONE load-index read
    so the first sample lands inside the first second; `t` counts from the
    first poll (every 0.5 s) that saw the cell.

    `refs` is {name: (local_id, plugin)}. Refuses to coc into the cell that
    is already loaded (that hangs the main thread, 2026-09-02) and stops the
    run when the cell never loads or a plugin is not in the running order.
    Whatever menus opened on their own are the caller's to read and clear
    AFTER this — clear_modals() / unpause() as usual."""
    if not isinstance(refs, dict):
        refs = {f"{lid}:{pl}": (lid, pl) for lid, pl in refs}
    cur = loaded()
    if cur is not None and cur.casefold() == cell.casefold():
        raise HarnessError(f"{cell} is already loaded — a coc into the loaded cell hangs the "
                           "main thread on its loading screen (2026-09-02); tear down and relaunch")
    fresh = cur is None
    _travel_command(f"coc {cell}")
    if not _wait_cell(limit, 0.5, cell):
        raise HarnessError(f"coc {cell} never produced that cell")
    t_loaded = time.time()
    fids = runtime_formids(refs)
    rows = []
    for T in schedule:
        while time.time() - t_loaded < T:
            time.sleep(0.05)
        row = {"t": round(time.time() - t_loaded, 2), "player": pos(PLAYER)}
        for n, f in fids.items():
            row[n] = {"pos": pos(f), "loaded": is_3d_loaded(f)}
        rows.append(row)
    return {"cell": cell, "fresh_game": fresh, "t_loaded": t_loaded, "fids": fids,
            "rows": rows}


def close_doors(doors, settle=3.0):
    """Close doors before a shot. A leaf standing OPEN at runtime hid a
    subject the planner had a clear ray to, because the records say closed
    (2026-09-03). `doors`: FormKeys "XXXXXX:Plugin.esp" (a worklist shot's
    `doors`, resolved through the load index) or runtime "0x........" ids.
    SetOpen(false) on each, wait `settle`, then ASSERT by GetOpenState —
    3 closed, or 0 for a door with no open state (a load door) — and stop
    the run on 1/2/4 (open, opening, closing). A door that is not 3D-loaded
    is reported and skipped, not failed. Returns {fid: {key, loaded, state,
    closed}}. (Verified on the Hall of Countenance's three doors, 2026-09-03.)"""
    keys = [d for d in doors if isinstance(d, str) and ":" in d]
    resolved = {}
    if keys:
        plugins, lights = _load_index()
        for k in keys:
            lid, pl = k.split(":", 1)
            resolved[k] = _formid_from_index(plugins, lights, lid, pl)
    out = {}
    for d in doors:
        fid = resolved.get(d, d)
        row = {"key": d, "loaded": is_3d_loaded(fid)}
        if row["loaded"] is True:
            row["set"] = ret("ObjectReference", "SetOpen", fid, [False])
        out[fid] = row
    time.sleep(settle)
    bad = []
    for fid, row in out.items():
        if row["loaded"] is not True:
            row["closed"] = None
            continue
        st = ret("ObjectReference", "GetOpenState", fid)
        row["state"] = st
        row["closed"] = None if failed(st) else st in (0, 3)
        if row["closed"] is not True:
            bad.append((fid, st))
    if bad:
        _fail(f"doors not closed {settle}s after SetOpen(false): {bad} "
              "(GetOpenState 1 open, 2 opening, 4 closing)", "close-doors")
    return out


# The worklist names worklist_shots reads, in its spelling. a renderer's worklist reader matches property
# names case-insensitively, so a PascalCase worklist is a worklist and is read the same way.
_WORKLIST_KEYS = {k.lower(): k for k in ("label", "cells", "cell", "shots", "eye", "yaw", "pitch", "look", "floorZ",
                                         "feet", "doors", "eyeHeight", "fov", "note")}


def _worklist_keys(obj, where):
    """obj with the names above respelled, matched case-insensitively; one name spelled two ways is refused."""
    out, seen = {}, {}
    for k, v in obj.items():
        c = _WORKLIST_KEYS.get(k.lower(), k) if isinstance(k, str) else k
        if c in seen:
            raise HarnessError(f"{where} spells {c!r} two ways ({seen[c]!r}, {k!r}): ambiguous, refused")
        seen[c] = k
        out[c] = v
    return out


def _worklist_cells(wl, where):
    """Refuses by name: no cells list, a cell with no shots list, a name spelled two ways, 0 shots."""
    if not isinstance(wl, dict):
        raise HarnessError(f"{where} is not a JSON object — not a worklist")
    wl = _worklist_keys(wl, where)
    if not isinstance(wl.get("cells"), list):
        raise HarnessError(f"{where} has no 'cells' list (in any letter case) — not a worklist")
    cells, n = [], 0
    for ci, cell in enumerate(wl["cells"]):
        cell = _worklist_keys(cell, f"{where} cell {ci + 1}")
        name = f"cell {ci + 1} ({cell.get('cell')})"
        if not isinstance(cell.get("shots"), list):
            raise HarnessError(f"{where}: {name} has no 'shots' list (in any letter case)")
        cell["shots"] = [_worklist_keys(s, f"{where} {name} shot {si + 1}") for si, s in enumerate(cell["shots"])]
        n += len(cell["shots"])
        cells.append(cell)
    if n == 0:
        why = f" (status {wl['status']!r})" if wl.get("status") else ""
        raise HarnessError(f"{where} has 0 shots{why} — nothing to drive")
    wl["cells"] = cells
    return wl


def worklist_shots(path):
    """The shots of a camera worklist, each as the game needs it: cell,
    label, eye, yaw/pitch in DEGREES and RADIANS (DevBench drives in
    radians), floorZ (measured or derived — `floor_measured` says which),
    `feet` (the planner's placement-tested spot for the player; derived from
    the eye and the floor when the file carries none), `doors` (FormKeys to
    close first), fov, note. One file, every consumer: the render, the
    player's spot, the doors and the camera come from the same numbers."""
    with open(path, encoding="utf-8-sig") as f:
        wl = _worklist_cells(json.load(f), path)
    eh = float(wl.get("eyeHeight", 120.0) or 120.0)
    out = []
    for cell in wl["cells"]:
        for s in cell["shots"]:
            eye = [float(v) for v in s["eye"]]
            yaw, pitch = s.get("yaw"), s.get("pitch", 0.0) or 0.0
            if yaw is None and s.get("look"):
                lk = s["look"]
                yaw = math.degrees(math.atan2(lk[0] - eye[0], lk[1] - eye[1])) % 360.0
                dxy = math.hypot(lk[0] - eye[0], lk[1] - eye[1])
                pitch = math.degrees(math.atan2(eye[2] - lk[2], dxy)) if dxy > 1 else 0.0
            if yaw is None:
                raise HarnessError(f"{path}: shot {s.get('label')!r} has neither yaw nor look")
            measured = s.get("floorZ") is not None
            floor = float(s["floorZ"]) if measured else eye[2] - eh
            feet = s.get("feet")
            out.append({"cell": cell["cell"], "label": s.get("label", ""), "eye": eye,
                        "yaw_deg": float(yaw), "pitch_deg": float(pitch),
                        "yaw": math.radians(float(yaw)), "pitch": math.radians(float(pitch)),
                        "floorZ": floor, "floor_measured": measured,
                        "feet": [float(v) for v in feet] if feet else [eye[0], eye[1], floor],
                        "feet_from_file": bool(feet),
                        "doors": list(s.get("doors") or []), "fov": s.get("fov"),
                        "note": s.get("note"), "src": path})
    return out


def shot_spot(shot):
    """Where the PLAYER stands for a worklist shot: its `feet`, the point the
    planner's placement test passed, at the floor. Hand this to
    move_within_cell instead of a typed coordinate."""
    return tuple(shot["feet"])


# ------------------------------------------------------------------ console --

def exec_console(cmd, settle=1.6):
    """`console exec` is QUEUED — it runs on a later frame, and an immediate
    read races it and returns the PREVIOUS command's output. Settle before
    reading. (Measured 2026-08-31.)"""
    r = post("console", {"action": "exec", "command": cmd})
    time.sleep(settle)
    return r


def exec_read(cmd, settle=1.8, multiline=False):
    """Captured console read. `markersFound: false` is MISSING DATA, never an
    empty answer — returned as an explicit marker, not [].

    DevBench 1.19+ exec with capture waits for the output and answers
    `{queued: false, completed}`; it answers 504 when the begin marker never
    appeared (the command was NOT run) and 409 while another capture runs. A
    refused exec is never followed by a read, which would return the PREVIOUS
    capture's lines. Its reads name a `source`: `buffer` is complete,
    `sampler` keeps one line per frame (`lossPossible`), exact for getav,
    getgs and getpos. A caller expecting several lines passes multiline=True
    and gets CALL-FAILED rather than a possibly truncated list. 1.16.1 answers
    `{queued: true}` and keeps the settle-then-read path. 1.28+ returns the
    captured `lines` and `lossPossible` in the exec reply itself, so no read."""
    e = post("console", {"action": "exec", "capture": True, "command": cmd})
    if e.get("_httpError") is not None or "_transport" in e:
        why = e.get("error") or e.get("_transport") or e
        if e.get("_httpError") == 504:
            why = f"504, the command was not run: {why}"
        elif e.get("_httpError") == 409:
            why = f"409, another capture is running: {why}"
        return {CALL_FAILED: f"console exec refused ({why})"}
    if "completed" in e:
        if not e["completed"]:
            return {CALL_FAILED: "capture incomplete: the end marker never arrived"}
        if isinstance(e.get("lines"), list):
            if multiline and e.get("lossPossible"):
                return {CALL_FAILED: "exec reported lossPossible: lines printed in one frame may be missing"}
            return e["lines"]
    else:
        time.sleep(settle)
    r = post("console", {"action": "read"})
    if not r.get("markersFound"):
        return {CALL_FAILED: "markersFound=false — MISSING DATA, not an empty answer"}
    if multiline and r.get("lossPossible"):
        return {CALL_FAILED: f"source={r.get('source')!r} with lossPossible: lines printed "
                             "in one frame may be missing"}
    return r.get("lines") or []


# ------------------------------------------------------- references, actors --

def pos(form):
    """(x, y, z) of a reference, or None. `inspect kind=refs` returns position
    as a JSON ARRAY. (Verified 2026-08-31.)

    None means the reference did not resolve — but the CONVERSE does not hold:
    a position can come back for a reference that is NOT actually in the world
    (measured 2026-09-02: a persistent Solitude NPC read back its stored
    placement from a Whiterun interior, and a persist=False clone whose cell
    was left behind read back a DIFFERENT position on every call). A readable
    position is not proof of presence — is_3d_loaded() is; check it before
    commanding or measuring an actor."""
    r = post("inspect", {"kind": "refs", "formId": form})
    rf = r.get("refs") or []
    if not rf:
        return None
    p = rf[0].get("position")
    return tuple(float(v) for v in p) if p else None


def is_3d_loaded(form):
    """THE loadedness predicate: True/False, or None when the call itself
    failed. Measured 2026-09-02: player True; a far persistent NPC False while
    pos() still returned its stored placement; a left-behind persist=False
    clone False while pos() returned changing garbage — and PathToReference on
    the far NPC returned a CLEAN False with zero movement, which scored as a
    false UNREACHABLE until this check gated it."""
    v = ret("ObjectReference", "Is3DLoaded", form)
    return None if failed(v) else bool(v)


def nearby(form_type, radius=2000, limit=60):
    """Loaded refs of a formType near the player. The list is CAPPED — a ref
    outside it is invisible here, not absent from the world; identify distant
    refs with runtime_formid instead. (Cap measured 2026-09-01.)"""
    r = post("inspect", {"kind": "refs", "formType": form_type,
                         "radius": radius, "limit": limit})
    return {x["formId"]: x for x in (r.get("refs") or []) if x.get("formId")}


def actor_census(own=(), limit=500, form_type="ACHR"):
    """Every actor in the loaded grid with its position, and whether that list
    can be trusted. radius 0 scans the whole loaded grid (DevBench Tools.cpp:
    a radius > 0 is measured from the player, who can stand thousands of units
    from the place under test). `own` names the run's own stand-ins so a
    scorer can skip them. complete is True only when the answer carries count
    and truncated, is not truncated, and lists the player; otherwise `why`
    says which. Lifted from the g1-0040 follow-ups driver (2026-11-12, known
    answers on a fake; C2190-C2192 here). Not yet seen live: that the lab's
    DevBench matches formType ACHR and returns count/truncated is to confirm
    at a smoke, and either failing reads as incomplete, not as a clear grid."""
    t = time.time()
    r = post("inspect", {"kind": "refs", "formType": form_type, "radius": 0, "limit": limit})
    rr = r if isinstance(r, dict) else {}
    refs = rr.get("refs")
    acts = [{"formId": x.get("formId"), "name": x.get("name"), "position": x.get("position"), "actor": x.get("actor")}
            for x in (refs or []) if x.get("formId")]
    why = None
    if refs is None:
        why = f"no refs in the answer: {json.dumps(r, default=str)[:200]}"
    elif "count" not in rr or "truncated" not in rr:
        why = "the answer carries no count/truncated (DevBench too old?)"
    elif rr.get("truncated"):
        why = f"truncated: {rr.get('returned')} of {rr.get('count')}"
    elif not any((a["formId"] or "").lower() == PLAYER.lower() for a in acts):
        why = "the player is not listed (filter or grid read wrong)"
    out = {"t": t, "count": rr.get("count"), "returned": rr.get("returned"), "truncated": rr.get("truncated"),
           "complete": why is None, "actors": acts, "own": sorted({f for f in own if f}), "player": PLAYER}
    if why:
        out["why"] = why
    return out


def _formid_of(v):
    return v.get("formId") if isinstance(v, dict) else None


def marker(x, y, z):
    """Place an XMarker and ASSERT it reads back at the requested position."""
    fid = _place(XMARKER, x, y, z)
    p = pos(fid)
    if not p or dist3(p, (x, y, z)) > 25.0:
        _fail(f"marker did not land: asked {(x, y, z)}, reads back {p}", "marker")
    return fid


def _place(base_form, x, y, z, persist=True):
    v = ret("ObjectReference", "PlaceAtMe", PLAYER,
            [{"form": base_form}, 1, persist, False], timeout_ms=20000)
    fid = _formid_of(v)
    if not fid:
        _fail(f"PlaceAtMe({base_form}) returned {v}", "place")
    time.sleep(0.4)
    ret("ObjectReference", "SetPosition", fid,
        [float(x), float(y), float(z)], timeout_ms=20000)
    time.sleep(0.6)
    return fid


def spawn(base_form, x, y, z, settle=3.0, persist=True):
    """Spawn an NPC clone at (x,y,z) and return its reference formId, ASSERTED
    to exist and be loaded.

    PlaceAtMe's return carries NO formId when the created reference has a
    script attached — DevBench resolves the form to its script binding instead
    (measured: a clone came back as {"scriptType": "..."} with no formId while
    an XMarker returned one normally). The clone exists regardless; find it by
    diffing loaded ACHRs. Reading the absent formId as "the spawn failed" is a
    false negative. (Verified 2026-09-01.)

    PlaceAtMe puts the reference AT THE PLAYER, so it is loaded by
    construction — the reliable way to get an actor into a far cell is to move
    the player there first and spawn, not to SetPosition one across cells.

    Do NOT rely on "the player left the cell" to unload one of these: a
    persist=True clone kept reading back a position after the player changed
    interiors — at coordinates far from where it was left, so its AI had kept
    processing it too (measured 2026-09-02). Whether a spawned clone unloads
    on cell change is not predictable from here; test pos(), don't assume."""
    before = set(nearby("ACHR"))
    v = ret("ObjectReference", "PlaceAtMe", PLAYER,
            [{"form": base_form}, 1, bool(persist), False], timeout_ms=20000)
    time.sleep(settle)
    fid = _formid_of(v)
    if not fid:
        after = nearby("ACHR")
        new = [f for f in after if f not in before]
        if not new:
            _fail(f"no new ACHR appeared; PlaceAtMe returned {v}", "spawn")
        same = [f for f in new
                if (after[f].get("base") or {}).get("formId", "").lower()
                == base_form.lower()]
        fid = (same or new)[0]
    ret("ObjectReference", "SetPosition", fid,
        [float(x), float(y), float(z)], timeout_ms=20000)
    time.sleep(1.0)
    if is_3d_loaded(fid) is not True:
        _fail(f"spawned {fid} but Is3DLoaded is not True", "spawn")
    return fid


def prove_static(form, seconds=60, gap=5.0, max_drift=None):
    """Measure how far an actor moves ON ITS OWN before using it as a walker.
    An actor's AI package can fast-travel it tens of thousands of units
    mid-measurement (measured: two mage NPCs drifted ~160,000 u in 90 s while
    a guard moved 18 u), and SetPlayerTeammate/SetDoingFavor does NOT stop it.
    Returns {"drift": u, "path": [...]}; raises if max_drift is given and
    exceeded — that means WRONG ACTOR, pick another. (Verified 2026-09-01.)"""
    p0 = pos(form)
    if p0 is None or is_3d_loaded(form) is not True:
        _fail(f"prove_static: {form} is not 3D-loaded — positions read off it "
              "would be stored/stale values, not the world", "prove-static")
    path = [p0]
    t0 = time.time()
    while time.time() - t0 < seconds:
        time.sleep(gap)
        p = pos(form)
        if p:
            path.append(p)
    drift = max(dist3(p0, p) for p in path)
    out = {"drift": round(drift, 1), "samples": len(path), "seconds": seconds}
    if max_drift is not None and drift > max_drift:
        _fail(f"actor {form} drifted {drift:.0f} u in {seconds}s (limit "
              f"{max_drift}) — its AI package owns it; use a different actor. "
              "Teammate-flagging is not a fix.", "prove-static")
    return out


def _load_index():
    """(plugins, lightPlugins) as [{name, index}] from ONE `inspect kind=mods`.
    NOT m["mods"] — that key is absent. Entries are {index, name} objects,
    each list indexed independently (verified 2026-09-02); plain strings are
    tolerated in case another DevBench version returns those. Both lists are
    EMPTY at the main menu — nothing loaded, not an empty order."""
    m = post("inspect", {"kind": "mods"}, timeout=15)
    if not _reply_ok(m):
        raise HarnessError(f"could not read loaded plugins: {m}")

    def _rows(v):
        return [{"name": e, "index": i} if isinstance(e, str)
                else {"name": e.get("name", ""), "index": e.get("index", i)}
                for i, e in enumerate(v or [])]
    return _rows(m.get("plugins")), _rows(m.get("lightPlugins"))


def _formid_from_index(plugins, lights, local_id, plugin):
    lid = int(local_id, 16) if isinstance(local_id, str) else int(local_id)
    pl = plugin.lower()
    for e in plugins:
        if e["name"].lower() == pl:
            return f"0x{((e['index'] << 24) | (lid & 0xFFFFFF)):08X}"
    for e in lights:
        if e["name"].lower() == pl:
            return f"0x{(0xFE000000 | (e['index'] << 12) | (lid & 0xFFF)):08X}"
    _fail(f"plugin {plugin!r} not in the running load order "
          f"({len(plugins)} plugins, {len(lights)} light)", "runtime-formid")


def runtime_formids(pairs):
    """{name: "0x........"} for many (local_id, plugin) pairs from ONE
    load-index read — what a read-at-load needs, where one `inspect` per
    ref would eat the first second after the cell loads. `pairs` is
    {name: (local_id, plugin)} or a list of (local_id, plugin). Raises on a
    plugin the running order lacks: that is a wrong arm, not a missing ref."""
    if not isinstance(pairs, dict):
        pairs = {f"{lid}:{pl}": (lid, pl) for lid, pl in pairs}
    plugins, lights = _load_index()
    return {n: _formid_from_index(plugins, lights, lid, pl) for n, (lid, pl) in pairs.items()}


def runtime_formid(local_id, plugin, expect_pos=None, tol=25.0):
    """Runtime FormID of a plugin-defined ref, computed from the LOAD INDEX —
    then verified by position when the record's position is supplied. Needed
    because `inspect kind=refs` enumeration is capped: a ref outside the cap
    is invisible to proximity search, not absent (measured 2026-09-01: both
    target doors sat beyond the nearest-refs list).

    local_id: the record's id without its master byte(s), e.g. 0x000D2306's
    local part for a regular plugin is 0x0D2306. plugin: filename as loaded.
    (Verified 2026-09-01 for regular plugins; light-plugin arithmetic follows
    the ESL spec and is asserted by the position check, not assumed.)"""
    plugins, lights = _load_index()
    fid_s = _formid_from_index(plugins, lights, local_id, plugin)
    if expect_pos is not None:
        p = pos(fid_s)
        if p is None:
            return {CALL_FAILED: f"{fid_s} computed but not loaded — cannot "
                                 "verify by position"}
        if dist3(p, expect_pos) > tol:
            _fail(f"{fid_s} is loaded but at {p}, not within {tol} u of the "
                  f"record's {expect_pos} — wrong index arithmetic or wrong "
                  "record", "runtime-formid")
    return fid_s


# ------------------------------------------------------------------ pathing --

_PATH_RUNS = {}    # actor -> runId of its last path_async


def path_async(actor, target, pct=1.0, timeout_ms=180000, allow_zero=False,
               prev_wait_s=10.0, replace=False):
    """Start Actor.PathToReference as an ASYNC scenario step; returns
    (runId, response). It is a LATENT native — driven synchronously it either
    504s or holds the connection for the whole walk, unsampled.

    pct is afWalkRunPercent, a 0-1 FRACTION: 1.0 is a package-free clone's
    ordinary walk (about 80 u/s at SpeedMult 100); SpeedMult is the pace knob.
    0.0 is NO MOVEMENT: the actor stands exactly where it is and the latent call
    has not returned 30-60 s later (DevBench 1.16.1, 2026-09-05; 1.32.0,
    2026-11-11: 0.0 u in all 8 pct-0 trials, in a vanilla cave and on a city
    overhaul order, while every pct-1.0 trial walked). It is refused
    unless allow_zero=True says standing still is the test. 50 or 100 is out of
    range and refused with an instant False, actor unmoved — which reads
    exactly like "cannot path". (Measured 2026-09-01; it burned a whole first
    pass.)

    A new call on an actor whose previous path_async has not returned waits up
    to prev_wait_s for it and then refuses, unless replace=True: item 38 stacked
    ten never-returning calls on one walker. A walker's start position is a
    separate check: see place_walker."""
    if float(pct) <= 0.0 and not allow_zero:
        raise HarnessError("PathToReference with afWalkRunPercent 0.0 leaves the actor standing and does not return; "
                           "pass pct=1.0 to walk, or allow_zero=True if standing still is the test.")
    prev = _PATH_RUNS.get(actor)
    if prev is not None and not replace:
        t0 = time.time()
        st = None
        while True:
            try:
                st = path_status(prev)
            except Exception as e:
                st = {CALL_FAILED: repr(e)}
            if isinstance(st, dict) and st.get("done"):
                break
            if time.time() - t0 >= prev_wait_s:
                raise HarnessError(f"{actor}'s previous PathToReference (run {prev}) has not returned after "
                                   f"{prev_wait_s:.0f} s; wait for it, or pass replace=True to issue another anyway.")
            time.sleep(0.5)
    r = post("scenario", {
        "action": "run", "async": True, "continueOnError": True,
        "steps": [{"tool": "papyrus", "args": {
            "action": "call", "script": "Actor", "function": "PathToReference",
            "self": {"form": actor},
            "args": [{"form": target}, float(pct)],
            "timeoutMs": timeout_ms,
        }}],
    }, timeout=60)
    if r.get("runId") is not None:
        _PATH_RUNS[actor] = r.get("runId")
    return r.get("runId"), r


def place_walker(actor, marker, at, wait=0.3, tol=32.0, reissues=3,
                 read_at=None):
    """MoveTo an actor onto a marker and VERIFY where it landed: after `wait`
    seconds it must be within `tol` (plan) of `at` and 3D-loaded, else MoveTo
    is re-issued, up to `reissues` more times. Returns {"pos", "tries"}, each
    try with the positions read at `read_at` seconds (default: just `wait`).
    Raises HarnessError when every try misses.

    A MoveTo issued right after a walk can land the actor elsewhere: on
    2026-11-11 the first MoveTo after a 370 u walk read 53 u off at 0.3 s and
    91 u off from 1 s (it dropped in from above and settled east of the
    marker), every time; the re-issued MoveTo landed on the marker exactly.
    An unverified start then walks from the wrong place, or (with a 3 s
    settle) fails a later start check."""
    marks = sorted(set(read_at or ()) | {float(wait)})
    tries = []
    for i in range(1 + int(reissues)):
        t0 = time.time()
        ret("ObjectReference", "MoveTo", actor,
            [{"form": marker}, 0.0, 0.0, 0.0, True], timeout_ms=20000)
        seen = []
        for mk in marks:
            time.sleep(max(0.0, t0 + mk - time.time()))
            seen.append({"t": mk, "p": pos(actor)})
        p = seen[-1]["p"]
        loaded = is_3d_loaded(actor)
        ok = bool(p) and dist2(p, at) <= tol and loaded is True
        tries.append({"try": i + 1, "seen": seen, "loaded": loaded, "ok": ok})
        if ok:
            return {"pos": p, "tries": tries}
    _fail(f"{actor} did not land within {tol} u of {at} after {len(tries)} "
          f"MoveTo: last {tries[-1]['seen'][-1]['p']}", "place-walker")


def path_status(run_id):
    """The async run's status WITH its step transcript: since DevBench 1.35 `status` omits the steps unless asked
    (`verbose`), so without it the PathToReference Bool cannot be read (measured on 1.36.0, 2026-11-17)."""
    return post("scenario", {"action": "status", "runId": run_id, "verbose": True}, timeout=60)


def bool_from_status(st):
    """The PathToReference Bool out of a finished async run, or why not."""
    steps = unwrap(st) if isinstance(st, dict) else []
    if not steps:
        return {CALL_FAILED: f"no steps in status: {json.dumps(st)[:400]}"}
    res = steps[0].get("result") or {}
    if "returned" in res:
        return res["returned"]
    return {CALL_FAILED: {"step_ok": steps[0].get("ok"),
                          "error": steps[0].get("error"),
                          "result": str(res)[:300]}}


def walk(actor, target, pct=1.0, poll=1.0, limit=240, timeout_ms=180000,
         log=None, tag="", extra_refs=None, replace=False):
    """One commanded walk, SAMPLED. Returns the Bool, the samples, both 2-D
    and 3-D final distances, and whether the clock advanced.

    A modal PAUSES the game mid-walk and the latent call never returns — which
    reads exactly like "the actor could not path" — so modals are cleared
    before starting and message boxes at every sample. (Verified 2026-09-01.)"""
    clear_modals(6)
    t_target = pos(target)
    t0_actor = pos(actor)
    run_id, launch_r = path_async(actor, target, pct, timeout_ms, replace=replace)
    started = time.time()
    samples, bridge_ok, bridge_fail, hours = [], 0, 0, []

    if not run_id:
        return {"tag": tag, "runId": None, "launch": launch_r,
                "bool": {CALL_FAILED: "no runId"}, "samples": [],
                "target": t_target, "start": t0_actor, "end": t0_actor,
                "elapsed": 0.0, "bridge_ok": 0, "bridge_fail": 0,
                "modals_cleared": 0, "clock_advanced": None,
                "final_dist": None, "final_dist_2d": None,
                "straight": None, "straight_2d": None}

    done_st, modals_cleared = None, 0
    while time.time() - started < limit:
        if post("menu", {"action": "list"}).get("messageBoxOpen"):
            post("menu", {"action": "accept", "index": 0})
            modals_cleared += 1
        p = pos(actor)
        h = scene().get("gameHour")
        if isinstance(h, (int, float)):
            hours.append(round(h, 5))
        bridge_ok, bridge_fail = bridge_ok + (1 if p else 0), bridge_fail + (0 if p else 1)
        row = {"t": round(time.time() - started, 2), "p": p, "h": h}
        if extra_refs:
            row["x"] = {k: pos(v) for k, v in extra_refs.items()}
        samples.append(row)
        if log:
            log.rec(step="sample", tag=tag, **row)
        st = path_status(run_id)
        if st.get("done"):
            done_st = st
            break
        time.sleep(poll)

    elapsed = time.time() - started
    if done_st is None:
        done_st = path_status(run_id)
    b = (bool_from_status(done_st) if done_st.get("done")
         else {CALL_FAILED: f"still running after {limit}s"})
    end = pos(actor)
    out = {
        "tag": tag, "runId": run_id, "bool": b, "elapsed": round(elapsed, 2),
        "samples": samples, "target": t_target, "start": t0_actor, "end": end,
        "bridge_ok": bridge_ok, "bridge_fail": bridge_fail,
        "modals_cleared": modals_cleared,
        "clock_advanced": len(set(hours)) > 1 if len(hours) >= 3 else None,
        # BOTH distances, and arrival uses the 3-D one: a horizontal-only
        # measure scores a target parked 3,000 u straight overhead — chosen as
        # a negative control BECAUSE it has no route — as "arrived".
        "final_dist": (round(dist3(end, t_target), 1) if end and t_target else None),
        "final_dist_2d": (round(dist2(end, t_target), 1) if end and t_target else None),
        "straight": (round(dist3(t0_actor, t_target), 1) if t0_actor and t_target else None),
        "straight_2d": (round(dist2(t0_actor, t_target), 1) if t0_actor and t_target else None),
    }
    if log:
        log.rec(step="walk", **{k: v for k, v in out.items() if k != "samples"})
    return out


def walk_until(actor, target, attempts=6, pct=1.0, poll=1.0, limit=120,
               timeout_ms=300000, log=None, tag="", arrived=ARRIVED):
    """Command a walk, re-issuing while the request keeps being released early.
    Arrival is decided by POSITION, never by the Bool: PathToReference returns
    True on arrival, True on an early release a few hundred units in, True
    during a package-driven teleport — and False on a real partial walk
    (all measured 2026-09-01). The Bool is not an arrival test and a single
    call is not a reachability test.

    REFUSES TO SCORE an unloaded actor: PathToReference on one fails with
    "no such member function 'PathToReference' on script 'Actor'" — an error
    that blames the function when the problem is the target — and scoring it
    False would put a false UNREACHABLE into a differential. arrived=None with
    actor_unloaded=True instead; a gap is better than a wrong answer."""
    l3 = is_3d_loaded(actor)
    if pos(actor) is None or l3 is not True:
        # Not loaded, or reads back but is not actually in the world — a far
        # persistent actor gives PathToReference a CLEAN False with zero
        # movement (measured 2026-09-02), which is a false UNREACHABLE if
        # scored. Refuse instead; a gap beats a wrong answer.
        return {"tag": tag, "arrived": None, "actor_unloaded": True,
                "why": f"Is3DLoaded={l3}", "calls_failed": False,
                "attempts": 0, "legs": [], "total_path": 0.0,
                "closest": None, "last": None}
    legs, total, best, w = [], 0.0, None, None
    for i in range(attempts):
        # a re-issue is deliberate: it may follow a call that outlived `limit`
        w = walk(actor, target, pct=pct, poll=poll, limit=limit,
                 timeout_ms=timeout_ms, log=log, tag=f"{tag}#{i}", replace=i > 0)
        st = steps_of(w)
        leg = sum(s["d"] for s in st)
        total += leg
        legs.append({"i": i, "bool": w["bool"], "t": w["elapsed"],
                     "leg": round(leg, 1), "final": w["final_dist"],
                     "start": w["start"], "end": w["end"],
                     "max_rate": round(max((s["rate"] for s in st), default=0), 1),
                     "n": len(w["samples"])})
        if best is None or (w["final_dist"] is not None and w["final_dist"] < best):
            best = w["final_dist"]
        if w["final_dist"] is not None and w["final_dist"] <= arrived:
            return {"tag": tag, "arrived": True, "actor_unloaded": False,
                    "calls_failed": False, "attempts": i + 1, "legs": legs,
                    "total_path": round(total, 1), "closest": best, "last": w}
        if i and leg < 5.0 and legs[-2]["leg"] < 5.0:
            break               # no progress two legs running — stop, don't spin
    unloaded = all(l["final"] is None for l in legs)
    # A PERSISTENT actor far from the player can still read back a position
    # (measured 2026-09-02: a Solitude NPC resolved from a Whiterun interior),
    # so pos()!=None does not prove it is commandable. If every call failed
    # and the actor never moved, that is the instrument failing, not the
    # route — refuse to score it as unreachable.
    calls_failed = bool(legs) and all(failed(l["bool"]) for l in legs)
    if calls_failed and total < 5.0 and not unloaded:
        return {"tag": tag, "arrived": None, "actor_unloaded": False,
                "calls_failed": True, "attempts": len(legs),
                "total_path": round(total, 1), "closest": best,
                "legs": legs, "last": w}
    return {"tag": tag, "arrived": None if unloaded else False,
            "actor_unloaded": unloaded, "calls_failed": calls_failed,
            "attempts": len(legs), "total_path": round(total, 1),
            "closest": best, "legs": legs, "last": w}


# ------------------------------------------------------------------ metrics --

def dist2(a, b):
    """HORIZONTAL distance. The name is the point: an ambiguous default let a
    negative control 3,000 u straight overhead score as ~0 u away."""
    if not a or not b:
        return None
    return math.hypot(a[0] - b[0], a[1] - b[1])


def dist3(a, b):
    """Full 3-D distance. Use this for arrival."""
    if not a or not b:
        return None
    return math.dist(a, b)


def steps_of(w):
    """Per-sample displacement in u per second of wall clock, consecutive
    read-pairs only. Never sort legs by the per-leg clock — it restarts at
    zero each leg, and interleaving legs by it manufactures teleport-speed
    discontinuities in clean walks (measured 2026-09-01)."""
    out = []
    s = w["samples"]
    for i in range(1, len(s)):
        a, b = s[i - 1], s[i]
        if a["p"] and b["p"]:
            dt = b["t"] - a["t"]
            if dt > 0:
                d = dist3(a["p"], b["p"])
                out.append({"i": i, "t": b["t"], "d": d, "dt": dt, "rate": d / dt})
    return out


def envelope(walks):
    """Movement ceiling DERIVED from control traverses, never assumed.
    (Verified 2026-09-01.)"""
    rates = [st["rate"] for w in walks for st in steps_of(w)]
    if not rates:
        return None
    rates.sort()
    return {"n": len(rates), "max": round(rates[-1], 1),
            "p99": round(rates[int(0.99 * (len(rates) - 1))], 1),
            "p95": round(rates[int(0.95 * (len(rates) - 1))], 1),
            "median": round(statistics.median(rates), 1),
            "mean": round(statistics.fmean(rates), 1)}


def metrics(w, env_rate, stall_rate=2.0):
    """Path metrics for one walk; anything above env_rate is a DISCONTINUITY
    (a teleport, not a walk). Score from raw samples in a separate analysis
    pass — a scoring rule changed mid-run can then be re-applied uniformly
    without re-running anything."""
    st = steps_of(w)
    moved = [s for s in st if s["rate"] >= stall_rate]
    length = sum(s["d"] for s in st)
    jumps = [s for s in st if s["rate"] > env_rate]
    dev = None
    a, t = w.get("start"), w.get("target")
    if a and t:
        ax, ay, tx, ty = a[0], a[1], t[0], t[1]
        L = math.hypot(tx - ax, ty - ay)
        if L > 1:
            worst = 0.0
            for s in w["samples"]:
                p = s["p"]
                if p:
                    cr = abs((tx - ax) * (ay - p[1]) - (ax - p[0]) * (ty - ay)) / L
                    worst = max(worst, cr)
            dev = round(worst, 1)
    return {"tag": w["tag"], "bool": w["bool"], "elapsed": w["elapsed"],
            "samples": len(w["samples"]), "reads_ok": w["bridge_ok"],
            "reads_fail": w["bridge_fail"], "straight": w["straight"],
            "path_len": round(length, 1),
            "ratio": (round(length / w["straight"], 2) if w.get("straight") else None),
            "final_dist": w["final_dist"], "stalls": len(st) - len(moved),
            "moving_samples": len(moved),
            "max_rate": (round(max(s["rate"] for s in st), 1) if st else None),
            "discontinuities": len(jumps),
            "jump_detail": [{"t": j["t"], "d": round(j["d"], 1),
                             "rate": round(j["rate"], 1)} for j in jumps],
            "max_deviation": dev, "clock_advanced": w["clock_advanced"]}


# ------------------------------------------------------------------ logging --

class Log:
    """Line-buffered JSONL. Every write hits disk as it happens, so a CTD
    costs the remaining trials and nothing already measured — the one habit
    that made three crashes survivable (2026-09-01). Never pipe a run's
    stdout through `tail` instead: the pipe buffers until exit and a crash
    loses everything in it."""

    def __init__(self, path):
        self.f = open(path, "w", buffering=1)

    def rec(self, **kw):
        # setdefault, not assignment: stamping over a caller's key silently
        # destroyed every traverse's elapsed time in one run's JSONL.
        kw.setdefault("wall", time.time())
        self.f.write(json.dumps(kw, default=str) + "\n")


# ------------------------------------------------------------- video (OBS) --
# Continuous session video through OBS Studio, driven over its bundled
# obs-websocket 5 server. Written against obs-websocket 5.7.3's protocol.md
# and OBS 32.1.1's sources (read 2026-09-03, not remembered); what each helper
# was verified against is in its docstring.
#
# Why OBS game capture and not a desktop grab: the hook copies the game's own
# swap chain, so the frame is the game's alone (no other window, no cursor, no
# tray), it re-hooks by executable on its own, and it is independent of the
# desktop's DPI scaling; measured 2026-09-01, its mark timing jittered one
# frame where the desktop fallback jittered four. The fallback is kept.
#
# What makes the video evidence rather than a screensaver: video_mark()
# stamps the frame (a label and a coloured square) AND logs (wall time, OBS
# output duration) read in the same breath, so a telemetry sample's wall time
# maps to a video time through the marks log and any frame is self-describing.
# video_verify_marks() proves that mapping against the recorded file.

_video = {
    "obs_exe": None, "ws_config": None, "host": "127.0.0.1", "port": None,
    "password": None, "profile": "devbench", "collection": "devbench",
    "scene": "devbench", "exe_match": "SkyrimSE.exe", "ffmpeg": None,
    "window_match": None, "anti_cheat_hook": True,
    "canvas": None, "output": None, "rec_encoder": None,
    "proc": None, "ws": None, "recording_ws": None, "orig": None, "marks": [], "mark_log": None,
    "mark_n": 0, "out_dir": None, "started": None, "capture": None,
    "orig_override": None, "launched_at": None, "crashes_before": None,
    "policy": None, "config_loaded": False, "obs_found": None,
}
_USER_INI_KEYS = ("Profile", "ProfileDir", "SceneCollection", "SceneCollectionFile")
OBS_DOWNLOAD = "https://obsproject.com/download"
FFMPEG_DOWNLOAD = "https://ffmpeg.org/download.html"
# The helper's defaults, which are ONE project's preferences: video_start()
# refuses to record until a user has confirmed or replaced them (see
# video_configure(policy=...) and the harness config's `video.policy`).
DEFAULT_POLICY = {
    "record_by_default": True,
    "retention": "keep a session's recordings in its run directory until the session log is "
                 "written and its findings are confirmed; then delete them unless a note cites one",
    "escalation": "when a reading disagrees with expectation, read the frames around it first; "
                  "if the video does not settle it, cut the clip and ask the user for remote eyes",
    "confirmed_by": None,
}
MARK_PALETTE = [("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)),
                ("yellow", (255, 255, 0)), ("magenta", (255, 0, 255)),
                ("cyan", (0, 255, 255))]
CANVAS = (3840, 2160)               # default OBS base canvas; set it to the game's frame
OUTPUT = (1920, 1080)               # default encode size for that canvas
REC_ENCODER = "nvenc_hevc"          # default; NVIDIA only - OBS swaps in x264 elsewhere
# OBS 32.1.1 simple-output encoder ids (frontend/widgets/OBSBasic.hpp)
SIMPLE_ENCODERS = ("x264", "x264_lowcpu", "qsv", "qsv_av1", "nvenc", "nvenc_av1", "nvenc_hevc",
                   "amd", "amd_hevc", "amd_av1", "apple_h264", "apple_hevc")
_ALIGN_TOP_LEFT, _ALIGN_TOP_RIGHT = 5, 6    # libobs OBS_ALIGN_TOP|LEFT / |RIGHT
_OBS_PROFILE_PARAMS = [             # basic.ini keys, as OBS 32.1.1 writes them
    ("Output", "Mode", "Simple"),
    ("SimpleOutput", "RecFormat2", "hybrid_mp4"),   # crash-tolerant; chapters
    ("SimpleOutput", "RecQuality", "Small"),        # NVENC CQP 23 at 1080p
    ("SimpleOutput", "RecEncoder", REC_ENCODER),
    ("SimpleOutput", "RecAudioEncoder", "aac"),
    ("SimpleOutput", "RecTracks", "1"),
    ("SimpleOutput", "RecRB", "false"),
]


def _canvas():
    """OBS base canvas (w, h): video_configure(canvas=) or the default."""
    _load_config_once()
    return tuple(_video["canvas"] or CANVAS)


def _output():
    """Encode size: video_configure(output=), else the canvas scaled to at
    most 1080 lines with its aspect kept (3840x2160 -> 1920x1080)."""
    _load_config_once()
    if _video["output"]:
        return tuple(_video["output"])
    cw, ch = _canvas()
    h = min(1080, ch)
    return (int(round(cw * h / ch / 2)) * 2, h)


def _mark_box():
    """x, y, w, h of the mark square in canvas px, 20 px in from the top right."""
    return (_canvas()[0] - 180, 20, 160, 160)


def _label_pos():
    """The label's top-RIGHT corner in canvas px, left of the mark square."""
    return (_canvas()[0] - 210, 20)


def _rec_encoder():
    _load_config_once()
    return _video["rec_encoder"] or REC_ENCODER


def _profile_params():
    """_OBS_PROFILE_PARAMS with the configured recording encoder."""
    return [(c, n, _rec_encoder() if (c, n) == ("SimpleOutput", "RecEncoder") else v)
            for c, n, v in _OBS_PROFILE_PARAMS]


class ObsError(RuntimeError):
    """obs-websocket refused a request. .request, .code, .comment."""

    def __init__(self, request, code, comment):
        super().__init__(f"{request} -> {code}: {comment}")
        self.request, self.code, self.comment = request, code, comment


class _ObsWs:
    """Minimal RFC 6455 client — text frames, client-side masking, ping/pong,
    close — speaking obs-websocket's `obswebsocket.json` subprotocol. Stdlib
    only because this module is. Events are unsubscribed (eventSubscriptions
    0), so the socket carries request/response pairs and nothing else."""
    GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, host, port, password=None, timeout=10.0):
        self.host, self.port = host, int(port)
        self.password, self.timeout = password, timeout
        self.sock, self.buf, self.hello, self._n = None, b"", None, 0

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock.settimeout(self.timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET / HTTP/1.1\r\nHost: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError("connection closed during the websocket handshake")
            head += chunk
        head, _, self.buf = head.partition(b"\r\n\r\n")
        lines = head.decode(errors="replace").split("\r\n")
        if " 101 " not in lines[0]:
            raise OSError(f"websocket handshake refused: {lines[0]}")
        want = base64.b64encode(hashlib.sha1((key + self.GUID).encode()).digest()).decode()
        accept = [ln.split(":", 1)[1].strip() for ln in lines[1:]
                  if ln.lower().startswith("sec-websocket-accept:")]
        if accept != [want]:
            raise OSError(f"websocket accept mismatch: {accept}")
        msg = self._recv_json()
        if msg.get("op") != 0:
            raise OSError(f"expected Hello (op 0), got {msg}")
        d = msg["d"]
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = d.get("authentication")
        if auth:
            if not self.password:
                raise OSError("obs-websocket requires a password and none is configured")
            secret = base64.b64encode(hashlib.sha256(
                (self.password + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(hashlib.sha256(
                (secret + auth["challenge"]).encode()).digest()).decode()
        self._send_json({"op": 1, "d": ident})
        msg = self._recv_json()
        if msg.get("op") != 2:
            raise OSError(f"expected Identified (op 2), got {msg}")
        self.hello = d
        return d

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv_frame(self):
        b0, b1 = self._read(2)
        fin, op, masked, ln = b0 & 0x80, b0 & 0x0F, b1 & 0x80, b1 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", self._read(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", self._read(8))[0]
        mask = self._read(4) if masked else None
        payload = self._read(ln)
        if mask:
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        return fin, op, payload

    def _send_frame(self, op, payload):
        ln = len(payload)
        head = bytes([0x80 | op])
        if ln < 126:
            head += bytes([0x80 | ln])
        elif ln < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", ln)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", ln)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(payload)))

    def _recv_msg(self):
        data, kind = b"", None
        while True:
            fin, op, payload = self._recv_frame()
            if op == 0x9:                       # ping -> pong, same payload
                self._send_frame(0xA, payload)
                continue
            if op == 0xA:
                continue
            if op == 0x8:
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else None
                raise OSError(f"OBS closed the websocket (code {code}: "
                              f"{payload[2:].decode(errors='replace')})")
            if op in (0x1, 0x2):
                kind, data = op, payload
            elif op == 0x0:
                data += payload
            if fin:
                return kind, data

    def _recv_json(self):
        return json.loads(self._recv_msg()[1].decode())

    def _send_json(self, obj):
        self._send_frame(0x1, json.dumps(obj).encode())

    # Requests the protocol documents as blocking "until the change has
    # finished": switching to a heavy scene collection took >10 s (measured
    # 2026-09-03), so these get their own timeout.
    SLOW = {"SetCurrentSceneCollection", "CreateSceneCollection", "RemoveSceneCollection",
            "SetCurrentProfile", "CreateProfile", "RemoveProfile"}

    def request(self, request_type, data=None, timeout=None):
        """One obs-websocket request; returns responseData ({} when none) or
        raises ObsError with the server's code and comment. `timeout`
        overrides the socket timeout for this request (SLOW ones get 180 s)."""
        if timeout is None and request_type in self.SLOW:
            timeout = 180.0
        self._n += 1
        rid = f"dbh-{self._n}"
        if timeout is not None:
            self.sock.settimeout(timeout)
        try:
            self._send_json({"op": 6, "d": {"requestType": request_type, "requestId": rid,
                                            "requestData": data or {}}})
            while True:
                msg = self._recv_json()
                if msg.get("op") == 7 and msg["d"].get("requestId") == rid:
                    st = msg["d"]["requestStatus"]
                    if not st.get("result"):
                        raise ObsError(request_type, st.get("code"), st.get("comment"))
                    return msg["d"].get("responseData") or {}
        finally:
            if timeout is not None:
                self.sock.settimeout(self.timeout)

    def close(self):
        try:
            self._send_frame(0x8, struct.pack(">H", 1000))
            # Let OBS finish the close handshake and close its end of TCP.
            # An immediate local close logged abnormal EOF on 32.1.1.
            deadline = time.monotonic() + 1
            while (left := deadline - time.monotonic()) > 0:
                self.sock.settimeout(left)
                if not self.sock.recv(4096):
                    break
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# Settings this harness read under another name before it became a project of
# its own. The old names are NOT read: a value set only under an old name is
# reported by renamed_settings(), so a machine that still sets it gets a
# sentence instead of a silently different configuration.
RENAMED_SETTINGS = {
    "DBH_CONFIG": "HOUSECARL_HARNESS_CONFIG",
    "DBH_RUNLOG_PY": "HOUSECARL_RUNLOG_PY",
    "DBH_OBS_VERBOSE": "HOUSECARL_OBS_VERBOSE",
}


def renamed_settings(environment=None):
    """One sentence per setting that is set only under its old name, else []."""
    env = os.environ if environment is None else environment
    return [f"{old} is set but this harness reads {new}; set {new} to use that value here."
            for new, old in RENAMED_SETTINGS.items()
            if (env.get(old) or "").strip() and not (env.get(new) or "").strip()]


def _harness_config():
    """The `video` block of the JSON file DBH_CONFIG names, or {}.
    Instance facts (where OBS and ffmpeg are, which profile to give back to
    the user, the confirmed policy) belong there, not in a run script."""
    p = os.environ.get("DBH_CONFIG")
    if not p or not os.path.exists(p):
        return {}
    try:
        return (json.loads(Path(p).read_text(encoding="utf-8-sig")) or {}).get("video") or {}
    except (OSError, ValueError):
        return {}


def video_configure(obs_exe=None, ws_config=None, port=None, password=None,
                    profile=None, collection=None, exe_match=None, ffmpeg=None,
                    user_profile=None, user_collection=None, policy=None,
                    window_match=None, anti_cheat_hook=None, canvas=None,
                    output=None, rec_encoder=None):
    """Point the video helpers at an OBS install. Anything not given here is
    read from the `video` block of the file DBH_CONFIG names
    (keys of the same names), then from the environment (DBH_OBS_EXE,
    DBH_FFMPEG), then found (obs_find / ffmpeg_find). The websocket port and
    password are READ FROM OBS'S OWN CONFIG
    (%APPDATA%/obs-studio/plugin_config/obs-websocket/config.json) unless
    given, so no password lives in a run script.

    user_profile / user_collection: what OBS should open for the USER after
    the harness is done. Normally read from user.ini at first contact; pass
    them when a crashed earlier run left user.ini pointing at the harness's
    own profile, which the module cannot tell from a real preference.

    policy: the recording policy the USER confirmed — a dict with at least
    `confirmed_by` ("<who>, <date>"); the other keys default to
    DEFAULT_POLICY. video_start() refuses to record without one, because
    "record everything" and "when to delete" are the user's preferences,
    not the tool's.

    window_match: an exact OBS window-list itemValue, only needed when more
    than one eligible game window exists. It must still be present and enabled
    at each start. anti_cheat_hook: OBS's compatibility hook (default True).
    Neither setting certifies game content; inspect a smoke recording before
    measurements. See references/obs-acquisition.md for the protocol.

    canvas: [w, h] of OBS's base canvas - set it to the game's resolution
    (default 3840x2160; a different game size is scaled to fit, aspect kept).
    output: [w, h] encoded; default is the canvas at most 1080 lines high.
    rec_encoder: OBS's simple-output encoder id (default nvenc_hevc, which
    needs an NVIDIA GPU; x264 works anywhere, amd_hevc / qsv on AMD / Intel).
    Run video_setup() with OBS closed after changing any of the three."""
    cfg = _harness_config()
    for k, v in (("obs_exe", obs_exe), ("ws_config", ws_config), ("port", port),
                 ("password", password), ("profile", profile),
                 ("collection", collection), ("exe_match", exe_match),
                 ("ffmpeg", ffmpeg), ("window_match", window_match),
                 ("anti_cheat_hook", anti_cheat_hook), ("canvas", canvas),
                 ("output", output), ("rec_encoder", rec_encoder)):
        if v is None:
            v = cfg.get(k)
        if v is not None:
            if k == "anti_cheat_hook" and not isinstance(v, bool):
                raise HarnessError("video.anti_cheat_hook must be a Boolean")
            if k == "window_match" and not isinstance(v, str):
                raise HarnessError("video.window_match must be an OBS itemValue string")
            if k in ("canvas", "output"):
                if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(
                        isinstance(x, int) and not isinstance(x, bool) and x > 0 and x % 2 == 0
                        for x in v)):
                    raise HarnessError(f"video.{k} must be [width, height], positive even integers")
                v = tuple(v)
            if k == "rec_encoder" and v not in SIMPLE_ENCODERS:
                raise HarnessError(f"video.rec_encoder {v!r} is not an OBS simple-output encoder; "
                                   f"use one of {', '.join(SIMPLE_ENCODERS)}")
            _video[k] = v
    up = user_profile or cfg.get("user_profile")
    uc = user_collection or cfg.get("user_collection")
    if up or uc:
        _video["orig_override"] = {"profile": up, "collection": uc}
    pol = policy if policy is not None else cfg.get("policy")
    if isinstance(pol, dict):
        _video["policy"] = {**DEFAULT_POLICY, **pol}
    _video["config_loaded"] = True


def _load_config_once():
    if not _video["config_loaded"]:
        video_configure()


def obs_find():
    r"""Locate obs64.exe, in order: video_configure(obs_exe=) / DBH_OBS_EXE /
    the harness config; a running obs64.exe; the registry (the installer's
    HKLM\SOFTWARE\OBS Studio default value, then the Uninstall entry's
    DisplayIcon / UninstallString, 64- and 32-bit views, HKLM and HKCU);
    Start Menu shortcuts (all users, then the user); the default install
    folder; PATH. Returns {"exe", "how"}; raises HarnessError naming every
    source tried and where to download OBS.

    A check that stops at the default folder reports "not installed" for any
    custom install location — that is how a session on 2026-09-01 concluded
    OBS was absent from a machine whose registry, Start Menu and winget all
    knew where it was. Verified against that machine the same day."""
    _load_config_once()
    tried = []

    def ok(path, how):
        if path and os.path.isfile(path):
            return {"exe": os.path.abspath(path), "how": how}
        return None

    explicit = _video["obs_exe"] or os.environ.get("DBH_OBS_EXE")
    if explicit:
        r = ok(explicit, "configured")
        if r:
            return r
        tried.append(f"configured path {explicit} (no such file)")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-Process obs64 -ErrorAction SilentlyContinue | "
                              "Select-Object -First 1).Path"],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        r = ok(out, "running obs64.exe")
        if r:
            return r
    except (OSError, subprocess.SubprocessError):
        pass
    tried.append("a running obs64.exe")
    try:
        import winreg
        hives = (("HKLM", winreg.HKEY_LOCAL_MACHINE), ("HKCU", winreg.HKEY_CURRENT_USER))
        views = (0, winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY)
        uninst = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OBS Studio"
        probes = ((r"SOFTWARE\OBS Studio", "", "dir"), (uninst, "DisplayIcon", "exe"),
                  (uninst, "UninstallString", "uninstaller"))
        for hive_name, hive in hives:
            for view in views:
                for sub, val, kind in probes:
                    try:
                        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | view) as k:
                            v = str(winreg.QueryValueEx(k, val)[0]).strip().strip('"')
                    except OSError:
                        continue
                    if kind == "dir":
                        cand = os.path.join(v, "bin", "64bit", "obs64.exe")
                    elif kind == "exe":
                        cand = v
                    else:
                        cand = os.path.join(os.path.dirname(v), "bin", "64bit", "obs64.exe")
                    r = ok(cand, f"registry {hive_name}\\{sub}" + (f" {val}" if val else ""))
                    if r:
                        return r
    except ImportError:
        pass
    tried.append("the registry (SOFTWARE\\OBS Studio; Uninstall\\OBS Studio)")
    for base in (os.environ.get("ProgramData", ""), os.environ.get("APPDATA", "")):
        d = os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs")
        if not os.path.isdir(d):
            continue
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "$sh = New-Object -ComObject WScript.Shell; "
                 f"Get-ChildItem -LiteralPath '{d}' -Recurse -Filter '*obs*.lnk' "
                 "-ErrorAction SilentlyContinue | ForEach-Object "
                 "{ $sh.CreateShortcut($_.FullName).TargetPath }"],
                capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for line in out.splitlines():
            r = ok(line.strip(), f"Start Menu shortcut under {d}")
            if r and r["exe"].lower().endswith("obs64.exe"):
                return r
    tried.append("Start Menu shortcuts (all users, this user)")
    default = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                           "obs-studio", "bin", "64bit", "obs64.exe")
    r = ok(default, "default install folder")
    if r:
        return r
    tried.append(f"the default folder {default}")
    r = ok(shutil.which("obs64"), "PATH")
    if r:
        return r
    tried.append("PATH")
    raise HarnessError(
        "OBS Studio was not found; tried " + "; ".join(tried) + ". It is free and open "
        f"source: {OBS_DOWNLOAD}. Tell the user rather than installing it for them; after "
        "installing, enable its WebSocket server (Tools -> WebSocket Server Settings). If "
        "it lives somewhere unusual, pass video_configure(obs_exe=...) or set DBH_OBS_EXE.")


def ffmpeg_find():
    """Locate an ffmpeg binary for frame reads and the decode check:
    video_configure(ffmpeg=) / DBH_FFMPEG / the harness config, PATH, then
    the copies some installed apps bundle (ShareX; winget's Gyan.FFmpeg
    package folder; a plain Program Files\ffmpeg). Returns {"exe", "how"}
    or None — recording itself works without ffmpeg; only video_frame /
    video_region_* / video_verify_marks need it."""
    import glob
    _load_config_once()
    explicit = _video["ffmpeg"] or os.environ.get("DBH_FFMPEG")
    if explicit and os.path.isfile(explicit):
        return {"exe": os.path.abspath(explicit), "how": "configured"}
    w = shutil.which("ffmpeg")
    if w:
        return {"exe": w, "how": "PATH"}
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    la = os.environ.get("LOCALAPPDATA", "")
    for pattern, how in (
            (os.path.join(pf, "ShareX", "ffmpeg.exe"), "bundled with ShareX"),
            (os.path.join(la, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin",
                          "ffmpeg.exe"), "winget Gyan.FFmpeg"),
            (os.path.join(pf, "ffmpeg", "bin", "ffmpeg.exe"), "Program Files\\ffmpeg")):
        for cand in glob.glob(pattern):
            if os.path.isfile(cand):
                return {"exe": cand, "how": how}
    return None


def video_policy():
    """The confirmed recording policy, or None. See video_configure(policy=)."""
    _load_config_once()
    return _video.get("policy")


def _obs_exe():
    found = obs_find()
    _video["obs_found"] = found
    return found["exe"]


def _ffmpeg():
    f = ffmpeg_find()
    return f["exe"] if f else None


_NO_FFMPEG = ("no ffmpeg found (configured path, DBH_FFMPEG, PATH, the usual bundled copies): "
              f"frame reads need one — {FFMPEG_DOWNLOAD}; recording itself does not")


def _obs_appdata(*parts):
    return os.path.join(os.environ.get("APPDATA", ""), "obs-studio", *parts)


def _ws_settings():
    """(port, password, enabled, path) from obs-websocket's config.json —
    the keys are the plugin's own (Config.cpp 5.7.3)."""
    p = _video["ws_config"] or _obs_appdata("plugin_config", "obs-websocket", "config.json")
    try:
        c = json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise HarnessError(f"cannot read obs-websocket config {p}: {e}")
    port = _video["port"] or c.get("server_port") or 4455
    pw = _video["password"]
    if pw is None and c.get("auth_required", True):
        pw = c.get("server_password")
    return port, pw, bool(c.get("server_enabled")), p


def _ini_read(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return None


def _ini_get(text, section, key):
    sec = None
    for line in (text or "").splitlines():
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            sec = t[1:-1]
        elif sec == section and "=" in t:
            k, v = t.split("=", 1)
            if k.strip() == key:
                return v.strip()
    return None


def _ini_set(path, section, key, value):
    """Set one key of an OBS-style ini ON DISK — only with OBS closed —
    keeping the BOM OBS writes and every other line as it was; asserts the
    re-read. This is how the harness configures its own profile and puts
    the user's last-used entries back: OBS reads these files at launch."""
    raw = Path(path).read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    out, sec, done = [], None, False
    for line in lines:
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            if sec == section and not done:
                j = len(out)
                while j > 0 and out[j - 1].strip() == "":
                    j -= 1
                out.insert(j, f"{key}={value}")
                done = True
            sec = t[1:-1]
        elif (sec == section and not done and "=" in t
              and t.split("=", 1)[0].strip() == key):
            line = f"{key}={value}"
            done = True
        out.append(line)
    if not done:
        if sec == section:
            out.append(f"{key}={value}")
        else:
            out += ["", f"[{section}]", f"{key}={value}"]
    Path(path).write_bytes((b"\xef\xbb\xbf" if bom else b"") + nl.join(out).encode("utf-8"))
    got = _ini_get(_ini_read(path), section, key)
    if got != str(value):
        raise HarnessError(f"{path}: [{section}] {key} did not take (reads {got!r})")
    return got


def _obs_user_state():
    """What OBS will open next time: {profile, collection, raw} from
    user.ini [Basic] — `raw` holds the four keys verbatim for a restore."""
    txt = _ini_read(_obs_appdata("user.ini"))
    if txt is None:
        return None
    raw = {k: _ini_get(txt, "Basic", k) for k in _USER_INI_KEYS}
    return {"profile": raw.get("Profile"), "collection": raw.get("SceneCollection"),
            "raw": raw}


def _first_contact_state():
    """The restore target: the configured override if any, else user.ini now.
    If user.ini already names the harness's OWN profile (a crashed earlier
    run), there is nothing to restore to and the caller is told so."""
    ov = _video.get("orig_override")
    st = _obs_user_state() or {}
    if ov:
        p = ov.get("profile") or st.get("profile")
        c = ov.get("collection") or st.get("collection")
        return {"profile": p, "collection": c,
                "raw": {"Profile": p, "ProfileDir": p, "SceneCollection": c,
                        "SceneCollectionFile": f"{c}.json"}}
    if st.get("profile") == _video["profile"] or st.get("collection") == _video["collection"]:
        _video.setdefault("notes", []).append(
            f"user.ini already names the harness profile/collection ({st.get('profile')}/"
            f"{st.get('collection')}): no restore target; pass video_configure("
            "user_profile=..., user_collection=...)")
        return None
    return st


_OBS_STATE = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(),
                          "dbharness", "obs-session.json")


def _obs_state_read():
    try:
        return json.loads(Path(_OBS_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _obs_state_write(state):
    """Keep the crash baseline and restoration details for manual recovery.
    This file is never authority to control an existing OBS process."""
    os.makedirs(os.path.dirname(_OBS_STATE), exist_ok=True)
    tmp = _OBS_STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1, default=list)
    os.replace(tmp, _OBS_STATE)


def _obs_state_clear():
    try:
        os.remove(_OBS_STATE)
    except OSError:
        pass


def _process_start(exe_name):
    """Epoch seconds when the oldest running process of this image started
    (PowerShell), or None."""
    stem = exe_name.rsplit(".", 1)[0]
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"$p = Get-Process {stem} -ErrorAction SilentlyContinue | Sort-Object StartTime | "
             "Select-Object -First 1; if ($p) { [DateTimeOffset]::new($p.StartTime).ToUnixTimeSeconds() }"],
            capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out) if out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _obs_session_begin(launched_at, orig, before=None):
    """Record the session's baseline in memory AND on disk."""
    if before is None:
        try:
            before = set(os.listdir(_obs_appdata("crashes")))
        except OSError:
            before = set()
    _video["crashes_before"] = set(before)
    _video["launched_at"] = launched_at
    _obs_state_write({"launched_at": launched_at, "crashes_before": sorted(before),
                      "orig": orig, "by_pid": os.getpid(), "written": time.time()})


def _obs_session_adopt():
    """Take the baseline a previous process wrote, for anything this one
    does not hold. Returns the state read, or None."""
    st = _obs_state_read()
    if not st:
        return None
    if _video.get("crashes_before") is None and st.get("crashes_before") is not None:
        _video["crashes_before"] = set(st["crashes_before"])
    if _video.get("launched_at") is None:
        _video["launched_at"] = st.get("launched_at")
    if _video.get("orig") is None and st.get("orig"):
        _video["orig"] = st["orig"]
    return st


def _new_crash_logs():
    """(new, ignored): the crash logs that appeared since the baseline AND
    are newer than this session's OBS launch, and the ones set aside with
    the reason. A log older than the launch is not this session's crash
    whatever the baseline says — and the baseline can be missing when the
    closing process is not the launching one. (Verified against the stale
    2026-09-01 log with OBS launched and closed by different processes,
    2026-09-03.)"""
    d = _obs_appdata("crashes")
    try:
        now = set(os.listdir(d))
    except OSError:
        now = set()
    before = _video.get("crashes_before")
    launched = _video.get("launched_at")
    new, ignored = [], []
    for name in sorted(now):
        if before is not None and name in before:
            ignored.append((name, "present before this session's OBS launch"))
            continue
        try:
            mtime = os.path.getmtime(os.path.join(d, name))
        except OSError:
            mtime = None
        if launched is not None and mtime is not None and mtime < launched - 5.0:
            ignored.append((name, f"older than this session's OBS launch by "
                                  f"{launched - mtime:.0f} s"))
            continue
        if before is None and launched is None:
            ignored.append((name, "no baseline and no launch time: cannot be attributed "
                                  "to this session"))
            continue
        new.append(name)
    return new, ignored


def _pids_of(exe_name):
    r = _bounded_run(["tasklist", "/FO", "CSV", "/FI", f"IMAGENAME eq {exe_name}"], timeout=10)
    if r.returncode or not r.stdout.strip():
        raise HarnessError(f"cannot list processes named {exe_name}")
    out = r.stdout
    return [int(ln.split('","')[1]) for ln in out.splitlines()
            if ln.startswith('"') and exe_name.lower() in ln.lower()]


def _windows_of(pid):
    """[(hwnd, visible, title)] for a process's top-level windows. Windows."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid:
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found.append((hwnd, bool(user32.IsWindowVisible(hwnd)), buf.value))
        return True
    user32.EnumWindows(cb, 0)
    return found


def _wm_close(hwnd):
    import ctypes
    ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE


def _post_close(pid):
    """WM_CLOSE to every top-level window of a process — the graceful exit,
    so OBS saves its config on the way out (a kill loses it). Works on a
    window hidden to the tray, which CloseMainWindow() does not. Windows."""
    found = _windows_of(pid)
    targets = ([h for h, _v, t in found if t.startswith("OBS ")]
               or [h for h, _v, t in found if t])
    for h in targets:
        _wm_close(h)
    return [t for _h, _v, t in found if t]


def _dismiss_crash_dialog(pid):
    """OBS asks 'Launch in Safe Mode?' after an unclean shutdown, before it
    starts anything (OBSApp.cpp handleUncleanShutdown). Its close/escape
    action is the RejectRole button = 'Run Normally' — verified 2026-09-03:
    WM_CLOSE logged '[Safe Mode] Normal launch selected'. Safe mode would
    disable the websocket, so never let that dialog default. Returns the
    titles dismissed."""
    hit = [(h, t) for h, v, t in _windows_of(pid) if v and t.startswith("OBS Studio Crash")]
    for h, _t in hit:
        _wm_close(h)
    return [t for _h, t in hit]


# ShowWindow SW_MINIMIZE: "Minimizes the specified window and activates the next top-level window in the Z order".
# Not SW_SHOWMINNOACTIVE (7): measured 2026-10-29 on a Tk window, it minimized but left that window the foreground
# one, so the user's keystrokes would still go to the game; SW_MINIMIZE handed the foreground back to the window below.
SW_MINIMIZE = 6


def _user32():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsIconic.restype = wintypes.BOOL
    u.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    u.ShowWindowAsync.restype = wintypes.BOOL
    u.GetForegroundWindow.restype = wintypes.HWND
    return u


def game_window(exe_name=None):
    """(pid, hwnd, title) of the game's visible top-level window, or None. Windows.
    `exe_name` defaults to the selected runtime's game here and in the two helpers below."""
    exe_name = exe_name or game_exe()
    for pid in _pids_of(exe_name):
        if _session:
            game = _process_identity(pid)
            if not game or game["exe"].casefold() != game_exe().casefold():
                continue
            if _session.get("game"):
                if game != _session["game"]:
                    continue
            elif _session.get("launcher") and _descendant(game, _session["launcher"]):
                _session["game"] = game
            else:
                continue
        vis = [(h, t) for h, v, t in _windows_of(pid) if v]
        if vis:
            return pid, vis[0][0], vis[0][1]
    return None


def window_state(exe_name=None):
    """{found, iconic, foreground} for the game window: read-back, never inferred from what was asked."""
    w = game_window(exe_name)
    if not w:
        return {"found": False}
    u = _user32()
    return {"found": True, "pid": w[0], "hwnd": w[1], "title": w[2],
            "iconic": bool(u.IsIconic(w[1])), "foreground": (u.GetForegroundWindow() or 0) == w[1]}


def minimize_game(exe_name=None, limit=180, poll=0.5):
    """Minimize the game window and give the foreground back to the window below it: ShowWindowAsync(SW_MINIMIZE),
    posted to the window's queue so a busy game thread cannot hang the caller. Waits up to `limit` s for
    the window to exist, then up to 10 s for IsIconic to read back True. Never restores: SW_RESTORE on
    the game window changed its viewport (skyrim-autopilot protocol findings). Needs bAlwaysActive=1,
    or the engine pauses in the background. Returns the read-back state with `seconds` to the window."""
    exe_name = exe_name or game_exe()
    t0 = time.monotonic()
    w = None
    while time.monotonic() - t0 < limit:
        _check_game_alive()
        w = game_window(exe_name)
        if w:
            break
        time.sleep(poll)
    if not w:
        raise HarnessError(f"no visible {exe_name} window after {limit}s: nothing to minimize")
    seen = round(time.monotonic() - t0, 1)
    _check_game_alive()
    posted = bool(_user32().ShowWindowAsync(w[1], SW_MINIMIZE))
    t1 = time.monotonic()
    st = window_state(exe_name)
    while time.monotonic() - t1 < 10 and not st.get("iconic"):
        time.sleep(poll)
        st = window_state(exe_name)
    st.update(seconds=seen, posted=posted)
    if not st.get("iconic"):
        raise HarnessError(f"game window did not minimize: {st}")
    return st


def obs_connect(timeout=5.0):
    port, pw, _enabled, _p = _ws_settings()
    ws = _ObsWs(_video["host"], port, pw, timeout)
    ws.connect()
    return ws


def _ws_or_fail():
    ws = _video["ws"]
    if ws is None:
        raise HarnessError("no OBS session: call video_start()/obs_launch() first")
    return ws


def _owned_obs(ws=None):
    """The original Popen handle must still be live and own the local websocket."""
    proc = _video.get("proc")
    if not proc or proc.poll() is not None or _pids_of("obs64.exe") != [proc.pid]:
        raise HarnessError("cannot establish exclusive ownership of OBS, leaving it alone")
    if ws is not None:
        try:
            peer, local = ws.sock.getpeername(), ws.sock.getsockname()
            if len(peer) != 2 or len(local) != 2:
                raise HarnessError("the OBS ownership check requires a local IPv4 websocket")
            rows = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True,
                                  text=True, timeout=10, check=True).stdout.splitlines()
        except (OSError, subprocess.SubprocessError, AttributeError) as e:
            raise HarnessError(f"cannot identify the OBS websocket: {e}") from e
        addresses = [f"{ip}:{port}" for ip, port in (peer, local)]
        if (not any(len(parts) == 5 and parts[1:3] == addresses and parts[-1] == str(proc.pid)
                    for parts in map(str.split, rows)) or proc.poll() is not None):
            raise HarnessError("websocket does not belong to the launched OBS process")
    return proc


def _obs_active(ws):
    if ws.request("GetStreamStatus").get("outputActive") is not False:
        raise HarnessError("OBS stream active or unknown, leaving OBS alone")
    active = ws.request("GetRecordStatus").get("outputActive")
    if not isinstance(active, bool):
        raise HarnessError("unknown OBS recording state")
    return active


def obs_launch(profile=None, collection=None, minimize=True, limit=60):
    """Start OBS (or reuse our own process) and return an identified
    websocket. With profile/collection given, ASSERTS OBS is on them.
    Refuses to touch an OBS that is already recording or streaming. Records
    the user's own last-used profile/collection so obs_close() can put them
    back. The working directory must be the exe's own folder (OBS's launch-
    parameter KB says so). Tell the user before launching — it is one more
    window. Windows-only."""
    _load_config_once()
    port, pw, enabled, cfg = _ws_settings()
    if not enabled:
        raise HarnessError(
            f"obs-websocket's server is disabled in {cfg} (server_enabled=false). "
            "That is the user's application config: ask, then enable it in OBS (Tools -> "
            "WebSocket Server Settings) or set the key with OBS closed, and retry. This "
            "module does not edit another program's config on its own.")
    ws = _video["ws"]
    deadline = time.monotonic() + limit
    if _video.get("proc") is not None:
        proc = _owned_obs()
        if ws is None:
            ws = obs_connect()
    else:
        if _pids_of("obs64.exe") or ws is not None:
            raise HarnessError("OBS is already running outside this driver, close it before launching")
        if os.path.exists(_OBS_STATE):
            raise HarnessError(f"unresolved OBS recovery file: {_OBS_STATE}, check it before starting OBS")
        exe = _obs_exe()                  # raises, naming the download, when absent
        if _video["orig"] is None:
            _video["orig"] = _first_contact_state()
        _obs_session_begin(time.time(), _video["orig"])
        args = [exe, "--disable-updater"]
        if os.environ.get("DBH_OBS_VERBOSE") == "1":
            args.append("--verbose")
        if profile:
            args += ["--profile", profile]
        if collection:
            args += ["--collection", collection]
        if minimize:
            args.append("--minimize-to-tray")
        try:
            proc = subprocess.Popen(args, cwd=os.path.dirname(exe))
        except OSError:
            _obs_state_clear()
            raise
        _video["proc"] = proc
        last = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise HarnessError(f"OBS exited at once (code {proc.returncode}); "
                                   "another instance, or a dialog?")
            try:
                ws = obs_connect()
                break
            except OSError as e:
                last = e
                for t in _dismiss_crash_dialog(proc.pid):
                    _video.setdefault("notes", []).append(f"dismissed '{t}' -> normal launch")
                time.sleep(1.0)
        else:
            raise HarnessError(f"OBS did not answer on ws://{_video['host']}:{port} "
                               f"within {limit}s ({last!r}); is it showing a dialog "
                               "(missing files, an update)? Look at the screen.")
    _owned_obs(ws)
    _video["ws"] = ws
    v, last = None, None
    while time.monotonic() < deadline:
        try:
            v = ws.request("GetVersion")
            break
        except ObsError as e:
            if e.code != 207:                 # NotReady: loading, or a dialog
                raise
            last = e
            for t in _dismiss_crash_dialog(_owned_obs().pid):
                _video.setdefault("notes", []).append(f"dismissed '{t}' -> normal launch")
            time.sleep(1.0)
    if v is None:
        raise HarnessError(f"OBS answered but stayed 'not ready' for {limit}s ({last}); "
                           "a dialog on screen, or a stuck collection load")
    if _obs_active(ws):
        raise HarnessError("OBS already recording, leaving it alone")
    if profile:
        cur = ws.request("GetProfileList")["currentProfileName"]
        if cur != profile:
            raise HarnessError(f"OBS is on profile {cur!r}, not {profile!r} — "
                               "run video_setup() first")
    if collection:
        cur = ws.request("GetSceneCollectionList")["currentSceneCollectionName"]
        if cur != collection:
            raise HarnessError(f"OBS is on scene collection {cur!r}, not "
                               f"{collection!r} — run video_setup() first")
    _video["version"] = {"obs": v.get("obsVersion"), "ws": v.get("obsWebSocketVersion"),
                         "rpc": v.get("rpcVersion")}
    return ws


def obs_close(limit=45):
    """Close only this driver's OBS and restore user.ini after verified exit."""
    proc = _video.get("proc")
    if proc is None:
        raise HarnessError("no OBS process owned by this driver")
    ws = _video["ws"]
    stop_error = None
    if proc.poll() is None:
        _owned_obs()
        if ws is None:
            ws = obs_connect()
        _owned_obs(ws)
        if _obs_active(ws):
            if ws is not _video.get("recording_ws"):
                raise HarnessError("the active recording does not belong to this driver")
            try:
                video_stop()
            except Exception as e:
                if _obs_active(ws):
                    raise
                stop_error = e  # recording finished but file verification failed
        _owned_obs(ws)
        if _obs_active(ws):
            raise HarnessError("OBS recording still active, leaving it alone")
        # On OBS 32.1.1 (2026-12-14), plugin unload stalled until the
        # driver exited with its websocket still open. Disconnect while
        # the server can answer, before asking the application to exit.
        ws.close()
        _video["ws"] = ws = None
        if proc.poll() is None:
            _post_close(proc.pid)
        try:
            proc.wait(timeout=limit)
        except subprocess.TimeoutExpired as e:
            raise HarnessError(f"owned OBS still running {limit}s after WM_CLOSE, check for a dialog") from e
    if ws:
        ws.close()
    _video["ws"] = None
    if _video.get("mark_log"):
        _video["mark_log"].f.close()
        _video["mark_log"] = None
    time.sleep(1.0)
    if _pids_of("obs64.exe"):
        raise HarnessError("another OBS process is running, user.ini was left alone")
    orig = _video["orig"]
    restored = {}
    if orig and orig.get("raw"):
        ui = _obs_appdata("user.ini")
        for k, v in orig["raw"].items():
            if v is not None and _ini_get(_ini_read(ui), "Basic", k) != v:
                restored[k] = _ini_set(ui, "Basic", k, v)
    crashes, ignored = _new_crash_logs()
    now = _obs_user_state()
    out = {"user_ini": now, "restored": restored, "crash_logs": crashes,
           "crash_logs_ignored": ignored, "notes": _video.get("notes") or []}
    _video["orig"] = None
    _video["crashes_before"] = None
    _video["launched_at"] = None
    _video.update(proc=None, recording_ws=None, started=None)
    _obs_state_clear()
    if stop_error:
        raise HarnessError(f"OBS closed, recording verification failed: {stop_error}, state: {out}") from stop_error
    if crashes:
        raise HarnessError(f"OBS crashed during this session: {crashes} "
                           f"(in {_obs_appdata('crashes')}); state after restore: {out}")
    return out


def _obs_color(r, g, b, a=255):
    """libobs colour ints are 0xAABBGGRR."""
    return (a << 24) | (b << 16) | (g << 8) | r


def _apply_layout(ws, scene, ids):
    """Put the four items where the harness expects them and ASSERT the
    positions read back. Run at EVERY start, not just at setup: on reload
    OBS 32.1.1 rescaled every item of the collection by exactly 2 (positions
    and bounds doubled), pushing the mark and label off the canvas and
    encoding an empty frame (measured 2026-09-03)."""
    fill = {"positionX": 0, "positionY": 0, "alignment": _ALIGN_TOP_LEFT,
            "boundsType": "OBS_BOUNDS_SCALE_INNER", "boundsAlignment": 0,
            "boundsWidth": _canvas()[0], "boundsHeight": _canvas()[1],
            "scaleX": 1.0, "scaleY": 1.0}
    mark_box, label_pos = _mark_box(), _label_pos()
    want = {
        "game": fill, "display": fill,
        "mark": {"positionX": mark_box[0], "positionY": mark_box[1],
                 "alignment": _ALIGN_TOP_LEFT, "boundsType": "OBS_BOUNDS_NONE",
                 "scaleX": 1.0, "scaleY": 1.0},
        "label": {"positionX": label_pos[0], "positionY": label_pos[1],
                  "alignment": _ALIGN_TOP_RIGHT, "boundsType": "OBS_BOUNDS_NONE",
                  "scaleX": 1.0, "scaleY": 1.0},
    }
    for name, tr in want.items():
        ws.request("SetSceneItemTransform", {"sceneName": scene, "sceneItemId": ids[name],
                                             "sceneItemTransform": tr})
    bad = {}
    for name, tr in want.items():
        got = ws.request("GetSceneItemTransform", {"sceneName": scene, "sceneItemId": ids[name]}
                         )["sceneItemTransform"]
        if (round(got.get("positionX", -1)), round(got.get("positionY", -1)),
                round(got.get("scaleX", 0), 3)) != (tr["positionX"], tr["positionY"], 1.0):
            bad[name] = {k: got.get(k) for k in ("positionX", "positionY", "scaleX", "boundsWidth")}
    if bad:
        raise HarnessError(f"scene layout did not take: {bad}")
    return {n: (tr["positionX"], tr["positionY"]) for n, tr in want.items()}


def video_setup(out_dir=None, fps=30, source="game"):
    """ONE-TIME, idempotent. Ensures the OBS profile + scene collection the
    harness records with exist and say what they must, then leaves OBS
    CLOSED. Two halves:

    1. If either file is missing, OBS creates both over the websocket (its
       file formats stay its own), verified by reading back; OBS is then
       closed WITH the harness collection loaded — switching collections
       live crashed OBS 32.1.1 in a text-source destructor (2026-09-03).
    2. With OBS closed, the profile's basic.ini is set ON DISK to the
       recording settings and re-read. Two keys (RecQuality, RecEncoder)
       set over the websocket did NOT persist through a profile switch
       (measured 2026-09-03); on disk they do, and video_start() asserts
       the live values.

    Profile: Simple output, NVENC HEVC at OBS's 'Small' quality (CQP 23 at
    1080p), Hybrid MP4 (survives a crash; carries chapter markers), one AAC
    track; canvas and encode size from _canvas() / _output() (default
    3840x2160 encoded at 1920x1080), encoder from video_configure(rec_encoder=),
    `fps` fps.
    Scene: a game_capture on the game's exe (window mode — 'any fullscreen'
    follows the FOREGROUND window and drops when the terminal is in front),
    a disabled monitor_capture fallback, the mark square and the label."""
    prof, coll, scene = _video["profile"], _video["collection"], _video["scene"]
    prof_ini = _obs_appdata("basic", "profiles", prof, "basic.ini")
    coll_json = _obs_appdata("basic", "scenes", coll + ".json")
    created, used, muted = False, None, []
    if not (os.path.exists(prof_ini) and os.path.exists(coll_json)):
        ws = obs_launch()
        if prof in ws.request("GetProfileList")["profiles"]:
            ws.request("SetCurrentProfile", {"profileName": prof})
        else:
            ws.request("CreateProfile", {"profileName": prof})
        if coll in ws.request("GetSceneCollectionList")["sceneCollections"]:
            if ws.request("GetSceneCollectionList")["currentSceneCollectionName"] != coll:
                raise HarnessError(f"scene collection {coll!r} exists but is not loaded; "
                                   "close OBS and rerun video_setup()")
        else:
            ws.request("CreateSceneCollection", {"sceneCollectionName": coll})
        scenes = [x["sceneName"] for x in ws.request("GetSceneList")["scenes"]]
        if scene not in scenes:
            ws.request("CreateScene", {"sceneName": scene})
        ws.request("SetCurrentProgramScene", {"sceneName": scene})
        kinds = ws.request("GetInputKindList")["inputKinds"]

        def kind(prefix):
            c = [k for k in kinds if k == prefix or k.startswith(prefix + "_v")]
            if not c:
                raise HarnessError(f"OBS has no input kind {prefix!r}; kinds: {kinds}")
            return sorted(c)[-1]          # x_v3 > x_v2 > x

        items = {it["sourceName"]: it for it in
                 ws.request("GetSceneItemList", {"sceneName": scene})["sceneItems"]}

        def ensure(name, k, settings, enabled=True):
            if name in items:
                ws.request("SetInputSettings", {"inputName": name, "inputSettings": settings,
                                                "overlay": True})
                return items[name]["sceneItemId"]
            r = ws.request("CreateInput", {"sceneName": scene, "inputName": name,
                                           "inputKind": k, "inputSettings": settings,
                                           "sceneItemEnabled": enabled})
            return r["sceneItemId"]

        used = {"game_capture": kind("game_capture"),
                "monitor_capture": kind("monitor_capture"),
                "color_source": kind("color_source"), "text_gdiplus": kind("text_gdiplus")}
        # Resolve the live title/class from OBS at video_start(), never invent it here.
        game_id = ensure("game", used["game_capture"],
                         {"capture_mode": "window", "window": "",
                          "priority": 2, "capture_cursor": False}, enabled=False)
        disp_id = ensure("display", used["monitor_capture"], {"capture_cursor": False},
                         enabled=(source == "display"))
        mark_id = ensure("mark", used["color_source"],
                         {"color": _obs_color(0, 0, 0), "width": _mark_box()[2],
                          "height": _mark_box()[3]})
        label_id = ensure("label", used["text_gdiplus"],
                          {"text": "devbench", "font": {"face": "Consolas", "size": 72,
                                                        "flags": 0},
                           "color": 0xFFFFFF, "opacity": 100, "outline": True,
                           "outline_size": 6, "outline_color": 0x000000,
                           "outline_opacity": 100, "align": "left", "valign": "top"})
        ws.request("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": game_id,
                                           "sceneItemEnabled": False})
        ws.request("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": disp_id,
                                           "sceneItemEnabled": source == "display"})
        _apply_layout(ws, scene, {"game": game_id, "display": disp_id,
                                  "mark": mark_id, "label": label_id})
        # never record the microphone: mute every input-capture device
        for inp in ws.request("GetInputList")["inputs"]:
            if str(inp.get("inputKind", "")).startswith("wasapi_input"):
                ws.request("SetInputMute", {"inputName": inp["inputName"], "inputMuted": True})
                muted.append(inp["inputName"])
        items2 = {it["sourceName"]: it for it in
                  ws.request("GetSceneItemList", {"sceneName": scene})["sceneItems"]}
        if not {"game", "display", "mark", "label"} <= set(items2):
            raise HarnessError(f"scene items did not read back: {sorted(items2)}")
        time.sleep(2.0)                  # OBS saves the collection on a short timer
        created = True
        obs_close()                      # graceful, on OUR collection; raises on a crash
    if not os.path.exists(prof_ini) or not os.path.exists(coll_json):
        raise HarnessError(f"OBS did not write {prof_ini} / {coll_json}")
    # ---- the profile, ON DISK, verified by re-reading ----
    (cw, ch), (ow, oh) = _canvas(), _output()
    want = _profile_params() + [
        ("Video", "BaseCX", str(cw)), ("Video", "BaseCY", str(ch)),
        ("Video", "OutputCX", str(ow)), ("Video", "OutputCY", str(oh)),
        ("Video", "FPSType", "2"), ("Video", "FPSNum", str(int(fps))), ("Video", "FPSDen", "1"),
    ]
    if out_dir:
        want.append(("SimpleOutput", "FilePath",
                     os.path.abspath(out_dir).replace("\\", "\\\\")))
    fixed = []
    for cat, name, val in want:
        if _ini_get(_ini_read(prof_ini), cat, name) != val:
            if _pids_of("obs64.exe"):
                raise HarnessError(f"{prof_ini} needs [{cat}] {name}={val!r} but OBS is "
                                   "running and would overwrite the edit; close it first")
            _ini_set(prof_ini, cat, name, val)
            fixed.append(f"{cat}.{name}")
    cj = json.loads(Path(coll_json).read_text(encoding="utf-8-sig"))
    names = {x.get("name") for x in cj.get("sources", [])}
    missing = {"game", "display", "mark", "label"} - names
    if missing:
        raise HarnessError(f"{coll_json} lacks sources {sorted(missing)}; delete the file "
                           "and rerun video_setup()")
    return {"profile": prof, "collection": coll, "scene": scene, "created": created,
            "kinds": used, "muted": muted, "fixed_on_disk": fixed,
            "profile_ini": prof_ini, "collection_json": coll_json,
            "sources": sorted(n for n in names if n)}


def _select_game_window(ws, evidence):
    """Choose from OBS's live list; executable matching alone is not unique.

    OBS window-helpers.c encodes title:class:exe with #3A / #22 escaping.
    Preserve the original value when writing it back. D3DProxyWindow is a
    helper window, not the game's rendering window. Other ambiguity refuses
    selection unless video_configure(window_match=...) identifies one item.
    Evidence is populated before each operation so refusals retain the list.
    """
    before = ws.request("GetInputSettings", {"inputName": "game"})
    evidence["before"] = before
    if before.get("inputKind") != "game_capture":
        raise HarnessError("OBS 'game' input is not game_capture")
    rows = ws.request("GetInputPropertiesListPropertyItems",
                      {"inputName": "game", "propertyName": "window"})["propertyItems"]
    evidence["windows"] = rows
    candidates = []
    for row in rows:
        value = row.get("itemValue")
        if row.get("itemEnabled") is not True or not isinstance(value, str):
            continue
        parts = value.split(":")
        if len(parts) != 3:
            continue
        title, cls, exe = (p.replace("#3A", ":").replace("#22", "#") for p in parts)
        if (exe.casefold() == _video["exe_match"].casefold()
                and cls.casefold() != "d3dproxywindow" and title and cls):
            candidates.append(value)
    evidence["candidates"] = candidates
    requested = _video.get("window_match")
    matches = [v for v in candidates if v == requested] if requested else candidates
    if len(matches) != 1:
        raise HarnessError(f"OBS game-window selection needs exactly one enabled window for "
                           f"{_video['exe_match']!r}; candidates={candidates!r}, "
                           f"window_match={requested!r}. Inspect video-acquisition.json; "
                           "set video_configure(window_match=<live itemValue>) if ambiguous.")
    want = {"capture_mode": "window", "window": matches[0], "priority": 2,
            "capture_cursor": False, "anti_cheat_hook": _video["anti_cheat_hook"]}
    evidence["requested"] = want
    ws.request("SetInputSettings", {"inputName": "game", "inputSettings": want,
                                    "overlay": True})
    after = ws.request("GetInputSettings", {"inputName": "game"})
    evidence["after"] = after
    got = after.get("inputSettings") or {}
    bad = {k: got.get(k) for k, v in want.items() if got.get(k) != v}
    if bad:
        raise HarnessError(f"OBS game-window settings did not take: {bad!r}")
    evidence["selected"] = matches[0]


def video_start(out_dir, label="session", hook_limit=25, allow_display=False,
                require_capture=True):
    """Start recording into out_dir. ASSERTS: OBS is on the harness profile
    and collection with the profile's recording keys live, the record
    directory reads back, a unique enabled game window is selected from OBS's
    live inventory with verified settings, and the source has a frame (else, with
    allow_display, the desktop fallback is switched in and REPORTED as
    `mode: display` — never silently; with require_capture=False a scene with
    no capture at all is allowed and reported as `mode: none`), the output
    is active, and the file is growing after 3 s. Opens the marks log and
    writes mark 0. Game capture is strict by default; display fallback requires
    explicit allow_display=True. Selection failures always refuse, including
    when fallback is permitted: another window is not evidence of this game.
    require_capture=False with allow_display=True retains the OBS-only test lane.
    Returns the start record; content still requires an inspected smoke recording.
    Selection/readback and hook failures survive in video-acquisition.json."""
    _load_config_once()
    pol = _video.get("policy")
    if not isinstance(pol, dict) or not pol.get("confirmed_by"):
        raise HarnessError(
            "no confirmed recording policy: recording every session and deleting recordings "
            "on a schedule are the USER's preferences, not the tool's. Ask the user to confirm "
            f"or change the defaults ({json.dumps({k: v for k, v in DEFAULT_POLICY.items() if k != 'confirmed_by'})}), "
            "then record the answer as `video.policy` in the file DBH_CONFIG "
            "names, or pass video_configure(policy={..., 'confirmed_by': '<who>, <date>'})."
            + "".join(" " + s for s in renamed_settings()))
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    ws = obs_launch(_video["profile"], _video["collection"])
    scene = _video["scene"]
    if ws.request("GetRecordStatus").get("outputActive"):
        raise HarnessError("OBS is already recording — video_stop() first")
    live = {}
    for cat, name, val in _profile_params():
        got = ws.request("GetProfileParameter", {"parameterCategory": cat,
                                                 "parameterName": name})["parameterValue"]
        if got != val:
            live[f"{cat}.{name}"] = got
    if live.get("SimpleOutput.RecEncoder") == "x264":
        # OBS rewrites an encoder this machine lacks to x264 at profile load
        raise HarnessError(f"OBS replaced the recording encoder {_rec_encoder()!r} with x264, so "
                           "this machine's OBS does not offer it; set video.rec_encoder to one it "
                           "does (x264 works anywhere; amd_hevc on AMD, qsv on Intel) and run "
                           "video_setup() with OBS closed")
    if live:
        raise HarnessError(f"OBS loaded the profile with other values than its basic.ini "
                           f"says: {live} — run video_setup() with OBS closed")
    ws.request("SetRecordDirectory", {"recordDirectory": out_dir})
    got = ws.request("GetRecordDirectory").get("recordDirectory") or ""
    if os.path.normcase(os.path.abspath(got)) != os.path.normcase(out_dir):
        raise HarnessError(f"record directory did not take: asked {out_dir}, reads {got!r}")
    ws.request("SetCurrentProgramScene", {"sceneName": scene})
    items = {it["sourceName"]: it for it in
             ws.request("GetSceneItemList", {"sceneName": scene})["sceneItems"]}
    for n in ("game", "display", "mark", "label"):
        if n not in items:
            raise HarnessError(f"scene {scene!r} has no {n!r} item — run video_setup()")

    def src_size(name):
        tr = ws.request("GetSceneItemTransform", {"sceneName": scene,
                                                  "sceneItemId": items[name]["sceneItemId"]}
                        )["sceneItemTransform"]
        return int(tr.get("sourceWidth") or 0), int(tr.get("sourceHeight") or 0)

    def enable(name, on):
        ws.request("SetSceneItemEnabled", {"sceneName": scene,
                                           "sceneItemId": items[name]["sceneItemId"],
                                           "sceneItemEnabled": bool(on)})

    layout = _apply_layout(ws, scene, {n: items[n]["sceneItemId"]
                                       for n in ("game", "display", "mark", "label")})
    enable("display", False)
    enable("game", False)
    acquisition = {"exe_match": _video["exe_match"], "wall": time.time()}
    acquisition_path = os.path.join(out_dir, "video-acquisition.json")
    if os.path.exists(acquisition_path):
        n = 1
        while os.path.exists(os.path.join(out_dir, f"video-acquisition.{n}.json")):
            n += 1
        os.replace(acquisition_path, os.path.join(out_dir, f"video-acquisition.{n}.json"))
    try:
        # The explicit OBS-only test lane has no game to select. Never use it
        # for required game evidence. A normal call must resolve the live window.
        if require_capture or not allow_display:
            # Scene visibility changes are processed by OBS's video thread. A
            # settings write followed immediately by enable can race the old
            # capture's shutdown. Require the stopped state before selecting.
            stopped_at = time.monotonic()
            acquisition["shutdown_samples"] = []
            while True:
                dimensions = src_size("game")
                acquisition["shutdown_samples"].append(list(dimensions))
                if dimensions == (0, 0):
                    break
                if time.monotonic() - stopped_at >= min(5.0, hook_limit):
                    raise HarnessError("disabled game source did not stop before selection")
                time.sleep(0.1)
            _select_game_window(ws, acquisition)
            enable("game", True)
        else:
            acquisition["skipped"] = "explicit OBS-only / optional-capture lane"
    except Exception as exc:
        acquisition["error"] = str(exc)
        raise
    finally:
        with open(acquisition_path, "w", encoding="utf-8") as f:
            json.dump(acquisition, f, indent=2)
    mode, size, t0 = "game", None, time.monotonic()
    stable_since, stable_size = None, None
    acquisition["hook_samples"] = []
    while "selected" in acquisition and time.monotonic() - t0 < hook_limit:
        w, h = src_size("game")
        now = time.monotonic()
        acquisition["hook_samples"].append({"elapsed_s": round(now - t0, 3), "size": [w, h]})
        if w > 0 and h > 0:
            if stable_size != (w, h):
                stable_size, stable_since = (w, h), now
            if now - stable_since >= 3.0:
                size = (w, h)
                break
        else:
            stable_since, stable_size = None, None
        time.sleep(0.25)
    with open(acquisition_path, "w", encoding="utf-8") as f:
        json.dump(acquisition, f, indent=2)
    if size is None:
        if not allow_display and require_capture:
            acquisition["error"] = f"no game frame within {hook_limit}s"
            with open(acquisition_path, "w", encoding="utf-8") as f:
                json.dump(acquisition, f, indent=2)
            raise HarnessError(f"game capture produced no frame of {_video['exe_match']} "
                               f"in {hook_limit}s (is the game up?)")
        mode, size = "none", (0, 0)
        if allow_display:
            enable("game", False)
            enable("display", True)
            time.sleep(2.0)
            size = src_size("display")
            if size[0] <= 0:
                # a fresh monitor_capture selects NO display ("DUMMY"): pick the
                # first real one from OBS's own list (monitor-capture.c)
                items_m = ws.request("GetInputPropertiesListPropertyItems",
                                     {"inputName": "display", "propertyName": "monitor_id"}
                                     )["propertyItems"]
                real = [m for m in items_m if m.get("itemValue") not in (None, "", "DUMMY")]
                if real:
                    ws.request("SetInputSettings", {"inputName": "display", "overlay": True,
                                                    "inputSettings": {"monitor_id": real[0]["itemValue"]}})
                    time.sleep(2.5)
                    size = src_size("display")
            if size[0] > 0:
                mode = "display"
            else:
                enable("display", False)
                enable("game", "selected" in acquisition)
        if mode == "none" and require_capture:
            raise HarnessError("neither game capture nor display capture has a frame")
    _video["capture"] = {"mode": mode, "size": size}
    _video.update(out_dir=out_dir, marks=[], mark_n=0)
    # Log truncates, and the marks path is shared by starts in the same directory.
    # Rotate the previous table so a later recording preserves its time-to-frame
    # evidence while keeping the path callers pass to video_verify_marks unchanged.
    _marks = os.path.join(out_dir, "video-marks.jsonl")
    if os.path.exists(_marks) and os.path.getsize(_marks) > 0:
        _n = 1
        while os.path.exists(os.path.join(out_dir, "video-marks.%d.jsonl" % _n)):
            _n += 1
        _kept = os.path.join(out_dir, "video-marks.%d.jsonl" % _n)
        os.replace(_marks, _kept)
        print("video_start: kept the previous mark table as %s" % os.path.basename(_kept))
    _video["mark_log"] = Log(_marks)
    ws.request("SetInputSettings", {"inputName": "label", "overlay": True,
                                    "inputSettings": {"text": f"{label}  starting"}})
    # black square before the first frame, so mark 0 is a real colour change
    # (a square left red by the previous recording's stop mark made mark 0
    # uncalibratable, 2026-09-01)
    ws.request("SetInputSettings", {"inputName": "mark", "overlay": True,
                                    "inputSettings": {"color": _obs_color(0, 0, 0)}})
    ws.request("StartRecord")
    _video["recording_ws"] = ws
    t_start = time.time()
    while time.time() - t_start < 10:
        st = ws.request("GetRecordStatus")
        if st.get("outputActive"):
            break
        time.sleep(0.25)
    else:
        raise HarnessError("StartRecord was accepted but the output never went active")
    time.sleep(3.0)
    st = ws.request("GetRecordStatus")
    if not (st.get("outputBytes", 0) > 0 and st.get("outputDuration", 0) > 0):
        raise HarnessError(f"recording is active but not growing after 3 s: {st}")
    _video["started"] = {"wall": t_start, "label": label, "mode": mode, "size": list(size),
                         "out_dir": out_dir, "status": st, "version": _video.get("version"),
                         "layout": layout, "policy": pol, "obs": _video.get("obs_found"),
                         "ffmpeg": ffmpeg_find(), "acquisition": acquisition}
    _video["mark_log"].rec(step="video_start", **_video["started"])
    video_mark(f"{label} start")
    return dict(_video["started"])


def video_mark(label):
    """Stamp the frame and log where in the video it is. Sets the mark square
    to the next palette colour and the label text, then reads OBS's output
    duration in the same breath, so the row is (wall, video_ms, colour) —
    the lookup table between telemetry and video. Also drops a chapter
    marker (Hybrid MP4 only; the row says if OBS refused it). Returns the row."""
    ws = _ws_or_fail()
    if ws is not _video.get("recording_ws"):
        raise HarnessError("video_mark requires this driver's recording")
    i = _video["mark_n"]
    _video["mark_n"] += 1
    cname, rgb = MARK_PALETTE[i % len(MARK_PALETTE)]
    t_before = time.time()
    ws.request("SetInputSettings", {"inputName": "mark", "overlay": True,
                                    "inputSettings": {"color": _obs_color(*rgb)}})
    ws.request("SetInputSettings", {"inputName": "label", "overlay": True,
                                    "inputSettings": {"text": f"#{i:03d} {cname}  {label}  "
                                                              f"{time.strftime('%H:%M:%S')}"}})
    st = ws.request("GetRecordStatus")
    t_after = time.time()
    try:
        ws.request("CreateRecordChapter", {"chapterName": f"{i:03d} {label}"})
        chapter = True
    except ObsError as e:
        chapter = f"{e.code}: {e.comment}"
    row = {"i": i, "label": label, "color": cname, "rgb": list(rgb), "wall": t_after,
           "wall_before": t_before, "video_ms": st.get("outputDuration"),
           "bytes": st.get("outputBytes"), "chapter": chapter}
    _video["marks"].append(row)
    if _video["mark_log"]:
        _video["mark_log"].rec(step="video_mark", **row)
    return row


def video_status():
    """Recording status + OBS's own health counters, or {CALL-FAILED}."""
    try:
        ws = _ws_or_fail()
        rs = ws.request("GetRecordStatus")
        stats = ws.request("GetStats")
    except (HarnessError, OSError, ObsError) as e:
        return {CALL_FAILED: repr(e)}
    return {"active": rs.get("outputActive"), "video_ms": rs.get("outputDuration"),
            "bytes": rs.get("outputBytes"), "obs_fps": stats.get("activeFps"),
            "render_ms": stats.get("averageFrameRenderTime"),
            "render_skipped": stats.get("renderSkippedFrames"),
            "output_skipped": stats.get("outputSkippedFrames"),
            "output_frames": stats.get("outputTotalFrames"), "cpu": stats.get("cpuUsage"),
            "capture": _video.get("capture")}


def _mp4_boxes(path, limit=64):
    """Top-level box types of an ISO-BMFF file (ftyp, moov, mdat, moof...)."""
    out = []
    try:
        with open(path, "rb") as f:
            size_total = os.path.getsize(path)
            pos = 0
            while pos < size_total and len(out) < limit:
                f.seek(pos)
                hdr = f.read(8)
                if len(hdr) < 8:
                    break
                sz, typ = struct.unpack(">I4s", hdr)
                if sz == 1:
                    sz = struct.unpack(">Q", f.read(8))[0]
                elif sz == 0:
                    sz = size_total - pos
                out.append(typ.decode("latin-1"))
                if sz < 8:
                    break
                pos += sz
    except OSError:
        return None
    return out


def _stable_size(path, limit=15.0, gap=1.0):
    last, t0 = -1, time.time()
    while time.time() - t0 < limit:
        try:
            cur = os.path.getsize(path)
        except OSError:
            cur = -1
        if cur == last and cur > 0:
            return cur
        last = cur
        time.sleep(gap)
    return last


def video_stop(limit=30):
    """Stop the recording and ASSERT the file: exists, stops growing, has a
    finished MP4 box structure, and (when ffmpeg is configured) decodes its
    first frame. Writes the final mark first so the tail is stamped too."""
    ws = _ws_or_fail()
    if ws is not _video.get("recording_ws") or not _obs_active(ws):
        raise HarnessError("video_stop: no owned recording")
    _owned_obs(ws)
    last = video_mark("stop")
    r = ws.request("StopRecord")
    path = r.get("outputPath")
    t0 = time.time()
    while time.time() - t0 < limit:
        if ws.request("GetRecordStatus").get("outputActive") is False:
            break
        time.sleep(0.5)
    else:
        raise HarnessError(f"StopRecord accepted but the output is still active after {limit}s")
    _video["recording_ws"] = None
    if not path or not os.path.exists(path):
        raise HarnessError(f"StopRecord returned {r!r} but no such file exists")
    size = _stable_size(path)
    if size <= 0:
        raise HarnessError(f"recording {path} is empty")
    out = {"path": path, "bytes": size, "video_ms": last.get("video_ms"),
           "marks": len(_video["marks"]), "mode": (_video.get("capture") or {}).get("mode"),
           "boxes": _mp4_boxes(path) if path.lower().endswith((".mp4", ".mov")) else None,
           "playable": None}
    ff = _ffmpeg()
    if ff:
        p = subprocess.run([ff, "-v", "error", "-i", path, "-frames:v", "1", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=180)
        out["playable"] = (p.returncode == 0)
        out["ffmpeg_err"] = (p.stderr or "").strip()[:300]
        if p.returncode != 0:
            raise HarnessError(f"recording {path} does not decode: {out['ffmpeg_err']}")
    elif out["boxes"] is not None and not ({"ftyp", "moov"} <= set(out["boxes"])):
        raise HarnessError(f"recording {path} lacks ftyp/moov ({out['boxes']}) — "
                           "not a finished MP4")
    else:
        out["playable"] = None
        out["playable_note"] = _NO_FFMPEG
    if _video["mark_log"]:
        _video["mark_log"].rec(step="video_stop", **out)
        _video["mark_log"].f.close()
        _video["mark_log"] = None
    return out


def video_marks_from_log(path):
    """The mark rows out of a run's video-marks.jsonl (for verifying or
    looking up a recording after the session that made it)."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("step") == "video_mark":
                out.append(row)
    return out


def video_ms_at(wall, marks=None, offset_ms=0.0):
    """Video time (ms) for a telemetry sample's wall time, interpolated from
    the marks log (each mark pairs a wall time with OBS's output duration),
    plus `offset_ms` — the measured gap between OBS's output duration and
    the frame clock (video_calibrate). None when `wall` is before the
    recording started."""
    marks = _video["marks"] if marks is None else marks
    rows = sorted((m for m in marks if m.get("video_ms") is not None), key=lambda m: m["wall"])
    if not rows or wall < rows[0]["wall"] - 1.0:
        return None
    for a, b in zip(rows, rows[1:]):
        if a["wall"] <= wall <= b["wall"]:
            f = (wall - a["wall"]) / max(b["wall"] - a["wall"], 1e-6)
            return a["video_ms"] + f * (b["video_ms"] - a["video_ms"]) + offset_ms
    last = rows[-1]
    return last["video_ms"] + (wall - last["wall"]) * 1000.0 + offset_ms


def video_frame(path, video_ms, out_png, width=None):
    """One frame at video_ms as a PNG (ffmpeg, accurate seek). Returns the
    path, or {CALL-FAILED} — never a silent nothing."""
    ff = _ffmpeg()
    if not ff:
        return {CALL_FAILED: _NO_FFMPEG}
    args = [ff, "-y", "-v", "error", "-ss", f"{max(video_ms, 0) / 1000:.3f}", "-i", path,
            "-frames:v", "1"]
    if width:
        args += ["-vf", f"scale={int(width)}:-2"]
    args.append(out_png)
    p = subprocess.run(args, capture_output=True, text=True, timeout=180)
    if p.returncode != 0 or not os.path.exists(out_png):
        return {CALL_FAILED: (p.stderr or "").strip()[:300] or "no frame written"}
    return out_png


def video_region_rgb(path, video_ms, box):
    """Mean (r, g, b) of a rectangle (x, y, w, h in OUTPUT pixels) at video_ms
    — ffmpeg crop + area-scale to one pixel, no image library. {CALL-FAILED}
    when the frame cannot be read (beyond the end, bad file)."""
    ff = _ffmpeg()
    if not ff:
        return {CALL_FAILED: _NO_FFMPEG}
    x, y, w, h = box
    args = [ff, "-v", "error", "-ss", f"{max(video_ms, 0) / 1000:.3f}", "-i", path,
            "-frames:v", "1", "-vf", f"crop={w}:{h}:{x}:{y},scale=1:1:flags=area",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.run(args, capture_output=True, timeout=180)
    if p.returncode != 0 or len(p.stdout) < 3:
        return {CALL_FAILED: (p.stderr.decode(errors="replace") if p.stderr else "").strip()[:300]
                or "no pixel returned"}
    return tuple(p.stdout[:3])


def mark_box_output(inner=0.25):
    """The mark square in OUTPUT pixels, shrunk by `inner` on each side so
    edge blending and the encoder's chroma subsampling stay out of the read."""
    (ow, oh), (cw, ch) = _output(), _canvas()
    sx, sy = ow / cw, oh / ch
    x, y, w, h = _mark_box()
    X, Y, W, H = x * sx, y * sy, w * sx, h * sy
    return (int(X + W * inner), int(Y + H * inner), int(W * (1 - 2 * inner)),
            int(H * (1 - 2 * inner)))


def _rgb_close(got, want, tol):
    return (isinstance(got, tuple) and len(got) == 3
            and max(abs(a - b) for a, b in zip(got, want)) <= tol)


def video_region_series(path, t0_ms, dur_ms, box, fps=30):
    """One mean (r, g, b) per frame of a rectangle (OUTPUT px) over
    [t0_ms, t0_ms + dur_ms): a single ffmpeg pass. [(t_ms, rgb), ...] or
    {CALL-FAILED}."""
    ff = _ffmpeg()
    if not ff:
        return {CALL_FAILED: _NO_FFMPEG}
    x, y, w, h = box
    t0 = max(t0_ms, 0)
    args = [ff, "-v", "error", "-ss", f"{t0 / 1000:.3f}", "-t", f"{dur_ms / 1000:.3f}",
            "-i", path, "-vf", f"crop={w}:{h}:{x}:{y},scale=1:1:flags=area",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.run(args, capture_output=True, timeout=300)
    if p.returncode != 0 or len(p.stdout) < 3:
        return {CALL_FAILED: (p.stderr.decode(errors="replace") if p.stderr else "").strip()[:300]
                or "no pixels returned"}
    raw = p.stdout
    return [(t0 + k * 1000.0 / fps, tuple(raw[3 * k:3 * k + 3]))
            for k in range(len(raw) // 3)]


def video_calibrate(path, marks=None, window_ms=2500, tol=70, fps=30):
    """Measure, per mark, WHEN the square actually changed to that mark's
    colour in the file versus the OBS output duration logged with it. OBS's
    `outputDuration` is not the frame clock (chapters landed ~0.6 s later
    than it on 2026-09-03), so the offset is measured, never assumed.
    Returns {"offset_ms": median, "jitter_ms": max-min, "per_mark": [...]};
    a mark whose colour never appears in its window is reported, not
    guessed."""
    marks = _video["marks"] if marks is None else marks
    box = mark_box_output()
    per = []
    for m in marks:
        t = m.get("video_ms")
        if t is None:
            per.append({"i": m["i"], "found_ms": None, "why": "no video_ms"})
            continue
        series = video_region_series(path, t - window_ms / 2, window_ms, box, fps)
        if failed(series):
            per.append({"i": m["i"], "found_ms": None, "why": series})
            continue
        want = tuple(m["rgb"])
        prev_rgb = tuple(marks[marks.index(m) - 1]["rgb"]) if marks.index(m) > 0 else None
        if prev_rgb == want:
            per.append({"i": m["i"], "found_ms": None, "why": "same colour as previous mark"})
            continue
        # the first frame AFTER the colour was something else: a real transition,
        # not a square that already showed this colour when the window opened
        hit, seen_other = None, False
        for tt, rgb in series:
            if _rgb_close(rgb, want, tol):
                if seen_other:
                    hit = tt
                    break
            else:
                seen_other = True
        per.append({"i": m["i"], "label": m["label"], "video_ms": t, "found_ms": hit,
                    "offset_ms": None if hit is None else round(hit - t, 1),
                    "frames": len(series)})
    offs = [r["offset_ms"] for r in per if r.get("offset_ms") is not None]
    out = {"per_mark": per, "n_found": len(offs), "n_marks": len(marks)}
    if offs:
        offs.sort()
        out["offset_ms"] = offs[len(offs) // 2]
        out["jitter_ms"] = round(offs[-1] - offs[0], 1)
        out["offset_min_ms"], out["offset_max_ms"] = offs[0], offs[-1]
    else:
        out["offset_ms"] = None
    return out


def video_verify_marks(path, marks=None, offset_ms=None, lead_ms=250, tol=70):
    """THE correlation postcondition. For every mark: the frame at
    (video_ms + offset_ms + lead_ms) shows that mark's colour in the square,
    and, when the previous mark is far enough back, the frame at
    (video_ms + offset_ms - lead_ms) still shows the previous colour. So each
    (wall -> video_ms) pair is pinned to within ±lead_ms against the file
    itself. offset_ms defaults to video_calibrate()'s median. The last mark's
    after-frame is skipped (the recording ends there). Returns the rows plus
    the calibration, counts for after-frames verified and skipped, and the
    number of distinguishable transitions verified on both sides. At least
    one transition must pass, even when the caller supplied the offset."""
    marks = _video["marks"] if marks is None else marks
    for m in marks:
        if (not isinstance(m, dict) or "label" not in m or "i" not in m
                or not isinstance(m.get("rgb"), (tuple, list)) or len(m["rgb"]) != 3
                or any(type(c) is not int or not 0 <= c <= 255 for c in m["rgb"])):
            raise HarnessError(f"invalid video mark: {m!r}")
    times = [m.get("video_ms") for m in marks]
    if (not times or any(type(t) not in (int, float) or not math.isfinite(t) or t < 0 for t in times)
            or any(b <= a for a, b in zip(times, times[1:]))):
        raise HarnessError("video marks require strictly increasing, nonnegative timestamps")
    if not math.isfinite(lead_ms) or lead_ms <= 0 or (offset_ms is not None and not math.isfinite(offset_ms)):
        raise HarnessError("invalid mark offset or lead")
    cal = None
    if offset_ms is None:
        cal = video_calibrate(path, marks, tol=tol)
        offset_ms = cal.get("offset_ms")
        if offset_ms is None:
            raise HarnessError(f"video marks: no mark colour was found in the file at all "
                               f"({json.dumps(cal, default=str)[:600]})")
    box = mark_box_output()
    rows, prev = [], None
    for k, m in enumerate(marks):
        want, t = tuple(m["rgb"]), m.get("video_ms")
        row = {"i": m["i"], "label": m["label"], "video_ms": t, "want": want}
        nxt = marks[k + 1].get("video_ms") if k + 1 < len(marks) else None
        if k == len(marks) - 1:
            row["after_ok"], row["after"] = None, "last mark: not checked"
        elif nxt - t <= 2 * lead_ms:
            row["after_ok"], row["after"] = None, f"next mark {nxt - t} ms later: not checked"
        else:
            row["after"] = video_region_rgb(path, t + offset_ms + lead_ms, box)
            row["after_ok"] = _rgb_close(row["after"], want, tol)
        if prev is not None and t - prev["video_ms"] > 2 * lead_ms:
            row["before"] = video_region_rgb(path, t + offset_ms - lead_ms, box)
            row["before_want"] = tuple(prev["rgb"])
            row["before_ok"] = _rgb_close(row["before"], tuple(prev["rgb"]), tol)
        rows.append(row)
        prev = m
    bad = [r for r in rows if r["after_ok"] is False or r.get("before_ok") is False]
    if bad:
        raise HarnessError(f"video marks did not verify ({len(bad)}/{len(rows)} bad, "
                           f"offset {offset_ms} ms): {json.dumps(bad[:4], default=str)}")
    verified = sum(row["after_ok"] is True for row in rows)
    transitions = sum(r["after_ok"] is True and r.get("before_ok") is True
                      and not _rgb_close(r["before"], r["want"], tol)
                      and not _rgb_close(r["after"], r["before_want"], tol) for r in rows)
    if not transitions:
        raise HarnessError("video marks inconclusive: no distinct transition verified on both sides")
    return {"offset_ms": offset_ms, "lead_ms": lead_ms, "rows": rows, "calibration": cal,
            "verified": verified, "skipped": len(rows) - verified, "transitions": transitions}


def game_fps(seconds=5.0):
    """The game's frame rate from /api/health's `frame` counter: Δframe/Δt over
    `seconds`. A MEASUREMENT: {CALL-FAILED} when the counter does not advance
    or the server does not answer — never a bare 0 for a stalled game."""
    try:
        a = health()
        t0 = time.monotonic()
        if _session:
            _bind_endpoint(a)
        time.sleep(seconds)
        b = health()
        t1 = time.monotonic()
        if _session:
            _bind_endpoint(b)
    except (OSError, ValueError, HarnessError) as e:
        return {CALL_FAILED: repr(e)}
    for h in (a, b):
        if (not _reply_ok(h) or h.get("ok") is not True or type(h.get("pid")) is not int or h["pid"] <= 0
                or type(h.get("frame")) is not int or h["frame"] < 0):
            return {CALL_FAILED: "missing or invalid game identity or frame counter"}
    if any(a.get(k) != b.get(k) for k in ("pid", "exe", "vr")) or not math.isfinite(t1 - t0) or t1 <= t0:
        return {CALL_FAILED: "game changed or invalid monotonic interval"}
    df = b["frame"] - a["frame"]
    if df <= 0:
        return {CALL_FAILED: f"frame counter did not advance ({a.get('frame')} -> "
                             f"{b.get('frame')}) — main thread stalled or paused"}
    return round(df / (t1 - t0), 2)


if __name__ == "__main__":
    print(json.dumps(health(), indent=1))
