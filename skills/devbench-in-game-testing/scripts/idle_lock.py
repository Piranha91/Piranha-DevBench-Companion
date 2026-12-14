"""idle_lock — the machine's shared idle check and lock holder: heavy work, game launches and small jobs take turns.

Provenance: written 2026-10-11 to 2026-11-27 as a private tool beside a houseCARL fork, and brought into this
collection on 2026-12-04 with three changes: the heavy programs and the exempt executables are read from the lock's
own `settings.json` (they were a list imported from another project and two paths in the source), the slots and queue
live in one per-user folder (`lock_home()`; they were beside the tool), and a lock file outside that folder is found
through a reference. The command line, the lane rules, the file names and formats and the exit codes are unchanged.
The dated notes below are the measurements the rules came from.

    python idle_lock.py lease  status|take|add|release [--instance DIR] [--purpose TEXT] [--owner-pid PID] [--token T]
    python idle_lock.py status [--text] [--own-lock PATH] [common options]
    python idle_lock.py wait   --timeout-min M [--own-lock PATH] [common options]
    python idle_lock.py hold   --lock PATH --purpose TEXT --max-min N --wait-timeout-min M
                               [--take-first] [--ready-file F] [--release-file F] [--no-wait] [--slot-wait-min 240]
                               [--mem-cap-gb 6] [--preflight CMD ...] [common options] [-- CMD ...]
    common options: [--min-free-gb 16] [--min-disk VOLUME=GIB ...] [--max-cpu PCT] [--exempt EXE_PATH ...]
                    [--runs-root DIR] [--checks 3] [--ok-interval-s 20] [--busy-interval-s 60] [--pause-file F]
                    [--class heavy|game|exclusive|small]
    A small job: --lock .../SMALL-LOCK-<name>, --max-min at most 15, a CMD; --min-free-gb 8 and --checks 1 by default.

Two locks, not one (2026-11-26, the operator's rule: a heavy usage lock and a game launch lock are separate; unless a
session is benchmarking, heavy work must not hold up a game-testing run, nor the reverse). Every use has a class. `heavy` (builds, probes, test runs) takes `HEAVY-SLOT`
and waits for other heavy holders, HEAVY-LOCK files and probe processes. `game` (a game launch: DevBench, MO2, OBS)
takes `GAME-SLOT` and waits for other game holders, GAME-LOCK files, and the game, its loaders, Mod Organizer and OBS.
Neither waits for the other, in the queue, at the slot, or in the idle check. `exclusive` is for performance
benchmarking only (never a build, never a test run): it takes both slots, waits for everything, and what is queued
behind it waits for it, with one exception: while an exclusive waiter is itself kept waiting by heavy work queued before
it, a game launch queued behind it goes past (and the reverse), because the free slot is no use to the exclusive waiter
yet. Work queued after the exclusive waiter never counts for that, so it is not put off for ever. The class is `--class`; without it, a lock whose file name starts with `GAME-LOCK` is `game`, one that starts with `SMALL-LOCK` is
`small` and any other is `heavy`. The memory floor (`--min-free-gb`), disk floors and PAUSE-MACHINE apply to every class:
they are the machine's real limits. A hold started inside another hold's job runs under its parent's admission, whatever
its class. Everything below that says "the slot" means the slot or slots of the holder's class.

The small lane (2026-11-27). Heavy jobs run one at a time (commit memory is tight), and most of them are short, so short
jobs that fit a cap run beside them. A small job stays under the memory and time caps and writes only the caller's own
worktree, its own run folder or temp folders: typically a build, tests, self-tests, guards, a sabotage sweep in the
caller's worktree, or a scan that only READS a mod instance and fits the cap (measured 2026-11-27: 1 to 4.3 GB, 1.5 to
5.5 minutes). Not small: anything that writes a mod instance or its profiles, a game launch, a render (it uses the
GPU, 11 to 15 GB), a route-station or whole-order run (25 GB), a benchmark. `small` is stated by the lock's file name
only (`SMALL-LOCK*`, so a waiter running older code, which globs only GAME-LOCK*/HEAVY-LOCK*, never sees the lock):
`--class small` with another name, or a SMALL-LOCK name with another `--class`, is refused before queueing. A small hold
takes any one free slot of `SMALL-SLOT-1` .. `SMALL-SLOT-<SMALL_SLOTS>` (2) under the runs root, and small waiters are
admitted in queue order among themselves. Small does not wait for heavy or game work (their tickets, slots, lock files,
processes), nor they for it: a heavy or game idle check skips every process below the holder pid recorded in a live
SMALL-LOCK file or small slot (by the process table's parent pids; an unrelated probe still counts). `exclusive` takes
every small slot too and counts small locks and processes; small waits for an exclusive holder, and goes past an
exclusive waiter while that waiter is itself kept by heavy or game work queued before it (the rule above). A small idle
check counts no processes and no other small lock; PAUSE-MACHINE, the disk floors and the memory floor still apply, with
`--min-free-gb` 8 and `--checks` 1 unless given. Caps, refused before queueing: `--max-min` at most 15; a CMD is needed;
`--mem-cap-gb` (small only) above 0 and at most 8, default 6. The hold measures its job through a Windows Job Object it
creates and joins itself just before the launch (runlog's own job for the job then nests inside it): the peak committed
memory of the whole tree (the hold's own python, about 15-25 MB, included) and its total CPU time. When a small job's peak
reaches its cap the tree is stopped (sampled every quarter second; an allocation made between samples can overshoot the
cap before it is seen) and the hold exits 125 with "this job reached the small lane's N GB memory cap (peak X GB); queue
it again as heavy, under a HEAVY-LOCK name"; the release line has `capReached: true`. Every small and heavy job's release
line carries `peakJobMemMB` and `cpuSeconds` (null, with a `peakWhy` sentence, when they could not be read or no command
ran); a heavy job is never stopped for memory; game and exclusive holds are not measured. When the job object cannot be
set up, a heavy job runs as before with nulls, and a small job is refused (exit 3) before it runs.

The queue-time check (2026-11-27), every class, before any ticket, slot or lock exists: when the job runs a script
through bash/sh or python/py (the first argument after the interpreter's options), the script must exist (a bare name
given to bash may be on PATH) and parse (`bash -n`; python's `ast` in a subprocess of the job's own python), within 30 s;
then each `--preflight "CMD"` (repeatable; split like a Windows command line, resolved like the job) must exit 0 within
60 s. A failure refuses the hold (exit 3) with one sentence (with the checker's message, or the command and its exit code)
and a `preflight_refused` line in the lock's log.

`--min-free-gb` is free MEMORY (physical RAM), not disk. A disk floor is `--min-disk VOLUME=GIB` (repeatable, e.g.
`--min-disk X:=22`): a drive or a path on it, and the free GiB it must keep.

One queue for the machine (2026-11-27). The slots, the queue and PAUSE-MACHINE live under the runs root, so `hold`
refuses (exit 3) a `--runs-root` other than the shared default: on another root it would wait for nobody. The default
is `runs` in the lock's home (`lock_home()`: %LOCALAPPDATA%/dbharness/machine-lock on Windows), which is not a setting
for the same reason; it is created on first use. A copy of this tool kept anywhere on the machine therefore shares
one queue with every other copy. The lock file itself may live anywhere. Only a test of this tool sets IDLE_LOCK_PRIVATE_ROOT to use a scratch root.

Queue order (2026-10-16). Every `hold` (and `lane_wait.py`) registers a ticket, `HEAVY-QUEUE-<key>.json`
directly under the runs root, and is admitted to the machine slot in the order the tickets were queued. A waiter is
identified by its anchor: from its parent, climb while the next parent has the identical command line and an earlier
start (Git bash forks a copy of the script for each command); so a wrapper's lane_wait rounds and the hold after them
share one ticket and keep the time the wrapper step first queued. A waiter's turn needs: no PAUSE-MACHINE
(`--pause-file`, default `<runs-root>/../PAUSE-MACHINE`), the slot free, no other lock held by a running process, and
being the first live ticket; `--take-first` skips only the last condition (logged `admitted` with the tickets jumped).
A ticket whose waiter has gone is dropped (logged `dropped` in `HEAVY-QUEUE.log`), after a grace of QUEUE_GRACE_S when
its anchor still runs. Old-code waiters (no ticket) found in the process table get a `legacy-*` ticket at their start;
a new waiter defers to an earlier one for at most LEGACY_YIELD_S of free slot. `status` lists holder and queue.
PAUSE-MACHINE is also a wait reason in every idle check; it never stops a running job.

Idle means, on `--checks` consecutive checks (`--ok-interval-s` apart; `--busy-interval-s` between checks while busy):
  * no competing process, matched by EXECUTABLE only (`blocking()`): a heavy program of this machine (the
    `heavy_programs` patterns in `settings.json`, matched against an executable's name), a `dotnet` host whose
    PROGRAM argument is such a dll, the game and its loaders (SkyrimSE, SkyrimVR, skse64_loader, sksevr_loader),
    Mod Organizer and OBS (GAME_NAMES; build servers are not listed: a build run here holds a lock).
    A process whose command line merely names a heavy program (grep, tail, a shell, python) is listed once as
    `noted`, never counted. `--exempt` names an executable path that never counts (default: the settings' `exempt`).
    A settings file that cannot be used is a wait reason for every check and refuses a hold before it queues.
  * no GAME-LOCK* / HEAVY-LOCK* / SMALL-LOCK* file of a class the caller waits for, other than `--own-lock`: those
    one or two folders below `--runs-root`, and those a hold left a reference to there (`LOCKREF-*`, written when a
    lock is taken and removed with it), wherever they live. Each lock is reported with its holder: running, past its stated maximum,
    or STALE (holder pid not running). A stale lock is never removed by this helper: its holder's child (a viewprobe,
    the game) can outlive the holder, so a person checks and deletes it; until then it is a wait reason.
  * free physical memory at least `--min-free-gb` (default 16 GB; memory, not disk); with `--max-cpu`, CPU below
    that percentage.
  * each `--min-disk VOLUME=GIB` floor met: free space on that volume at least GIB GiB. A volume whose free space
    cannot be read is a wait reason, never enough.
  An unreadable process snapshot is a wait reason, never idle. Wait reasons are printed once per change.

`wait` gives up after `--timeout-min` (exit 2, printing why). `hold` first takes the one machine slot, `HEAVY-SLOT`
directly under `--runs-root`, by exclusive create (O_CREAT|O_EXCL), naming its pid, its lock and its purpose: of any
number of holders released by the same event exactly one gets it (2026-10-16: three waiters each passed the "no other
lock" check and all took locks). A holder waits for its turn, checking every few seconds and
logging `slot_wait` lines, up to `--slot-wait-min` (default 240; its own limit: `--wait-timeout-min` bounds only the
idle wait), then refuses (exit 3); a release file ends the queue (exit 0), as does a signal (exit 130). On its turn
the default mode takes the slot, then waits for idle under it (`--wait-timeout-min`); `--no-wait` skips that wait.
A slot whose holder pid is not running (or that stayed unwritten a minute) is reclaimed under a short OS-level guard
lock (`HEAVY-SLOT.guard`), with a `slot_reclaimed` line; the dead holder's own lock file is still reported by every
check. A hold started inside another hold's job inherits its slot (environment `IDLE_LOCK_SLOT`) and does not release
it. The slot is released with the lock, and only by the holder whose token it names. Then `hold` takes the lock
atomically (O_CREAT|O_EXCL: it refuses, exit 3, and never overwrites when the lock exists; the slot is then given
back), recording pid, start time, purpose and maximum; then
runs CMD (its whole process tree is stopped at the maximum) or, without CMD, holds until `--release-file` appears
or the maximum passes. The lock is released when the job ends, fails, exceeds its maximum, on Ctrl-C/SIGTERM and on
any exception; every take and release is a JSON line in `idle_lock.log` beside the lock (a name no lock glob matches).
A hard kill (taskkill /F) cannot run the release: the lock is then stale and every checker reports it.
The job's stdout and stderr are echoed live and kept beside the lock log as `held-job-<lock stem>-<stamp>.txt` (a name
no lock glob matches); the release line names it (`jobOutput`). A hard kill loses that file; the live echo remains.
The job runs without MSBuild node reuse, the MSBuild server or the shared compiler (BUILD_ENV, unless the caller set
them): a build server started by the job joins its process tree, which holds the slot until the server's idle exit.
A bare CMD name that the Windows system folder would shadow is resolved by PATH first (CreateProcess searches System32
before PATH, so a bare `bash` reached WSL); a `bash` that still resolves to WSL's launcher is refused before queueing.
The job's environment names the slot (`IDLE_LOCK_SLOT` token, `IDLE_LOCK_SLOT_FILE` path), so a tool inside it can
see that a hold admitted it: the slot file exists, names that token and its holder pid is running.
Disk floors (2026-11-14) are also checked by `hold` before it queues (a shortfall refuses at once, exit 3, with no
ticket, slot or lock) and again just before it takes the lock (refusing, exit 3, logged `disk_refused`, the slot given
back), in every mode. While the lock is held they are re-read every DISK_WATCH_S: a fall below a floor is logged
(`disk_below_floor`, naming the volume, its free GiB and the floor; `disk_recovered`, `disk_unreadable`) and the job is
NOT stopped; the release line carries `diskLowSeen`, the lowest reading below a floor.
Exit codes: 0 idle / job exit 0; 1 status not idle; 2 wait timed out; 3 lock refused (a refusal before queueing
included: class, caps, the queue-time check, disk); 125 a small job stopped at its memory cap (or when its memory could
no longer be read); otherwise the job's exit code (124 when the job was stopped at its maximum).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: Set only by a test of this tool: a scratch folder that stands in for the lock's home (settings, runs, leases).
PRIVATE_HOME_ENV = "IDLE_LOCK_PRIVATE_HOME"
sys.path.insert(0, str(HERE))                              # runlog.py, which runs the held job, sits beside this file


def lock_home(environment=None):
    """The one folder every process of this user reads, whatever its environment: %LOCALAPPDATA%/dbharness/machine-lock
    on Windows, else $XDG_STATE_HOME (or ~/.local/state)/dbharness/machine-lock. It holds `runs` (the slots, the queue,
    the lock references), PAUSE-MACHINE, `settings.json` and `instances` (the leases). It is deliberately not a setting:
    two processes that disagreed about it would each queue alone."""
    env = os.environ if environment is None else environment
    if (env.get(PRIVATE_HOME_ENV) or "").strip():           # a test of this tool, and nothing else
        return Path(env[PRIVATE_HOME_ENV].strip())
    local = env.get("LOCALAPPDATA") if os.name == "nt" else None
    if local:
        return Path(local) / "dbharness" / "machine-lock"
    state = (env.get("XDG_STATE_HOME") or "").strip()
    return (Path(state) if state else Path.home() / ".local" / "state") / "dbharness" / "machine-lock"


RUNS_ROOT = lock_home() / "runs"
SETTINGS_NAME = "settings.json"
#: A lock file may live anywhere, so each held lock leaves a reference under the runs root (a name no lock glob
#: matches) and every check finds it there: a lock outside the runs root still counts, stale ones included.
LOCKREF_PREFIX = "LOCKREF-"


class SnapshotUnavailable(RuntimeError):
    """A reading the decision needs could not be taken. Missing data is not zero load."""


#: Stop on the first error: a CIM failure is otherwise non-terminating, and the unread values arrive as 0 and [].
PS_SNAPSHOT = (
    "$ErrorActionPreference='Stop'; "
    "$o=Get-CimInstance Win32_OperatingSystem; "
    "$p=Get-CimInstance Win32_Process | Select-Object Name,ProcessId,ParentProcessId,CommandLine,WorkingSetSize; "
    "[pscustomobject]@{freeKB=[int64]$o.FreePhysicalMemory; processes=@($p)} | ConvertTo-Json -Depth 3 -Compress")
_TOKEN_RE = re.compile(r'"([^"]*)"|(\S+)')
#: dotnet host options that take a value, skipped to find the program argument (`dotnet [exec] [opts] app.dll`).
DOTNET_VALUE_OPTS = {"--runtimeconfig", "--depsfile", "--additionalprobingpath", "--additional-deps",
                     "--fx-version", "--roll-forward"}
#: What a game launch waits for, by process NAME (case-insensitive, with or without `.exe`): the game, its loaders,
#: Mod Organizer and the recorder. This list is the tool's own; the heavy programs are the machine's (settings.json).
GAME_NAMES = {"skyrimse": "the game", "skyrimvr": "the game", "skse64_loader": "the game loader",
              "sksevr_loader": "the game loader", "modorganizer": "Mod Organizer", "obs64": "the recorder"}


def dotnet_program(cmd):
    """The basename of a dotnet host's program argument, lower-cased ('' if none): after `exec` and value options."""
    toks = [a or b for a, b in _TOKEN_RE.findall(cmd or "")][1:]
    i = 0
    if i < len(toks) and toks[i].lower() == "exec":
        i += 1
    while i < len(toks) and toks[i].startswith("-"):
        i += 2 if toks[i].lower() in DOTNET_VALUE_OPTS else 1
    return re.split(r"[\\/]", toks[i])[-1].lower() if i < len(toks) else ""


def _ancestors(procs, pid):
    by_pid = {p["pid"]: p for p in procs}
    out, cur = set(), pid
    while cur in by_pid and cur not in out:
        out.add(cur)
        cur = by_pid[cur].get("ppid")
    return out


def _base(name):
    n = name.lower()
    return n[:-4] if n.endswith(".exe") else n


def read_settings(home=None):
    """(settings, error) from `settings.json` in the lock's home. A missing file is no settings; one that cannot be read
    or is not the expected shape is an error sentence, and then no check passes and no hold queues: a machine whose
    heavy programs are unknown is not known to be idle.

        {"heavy_programs": ["\\\\w+probe", "conflictdiff"],      regular expressions, matched whole and without case
                                                              against an executable's name (no `.exe`) or a dotnet
                                                              host's program (no `.dll`)
         "exempt": ["D:\\\\Tools\\\\MO2\\\\ModOrganizer.exe"]}   executable paths that never count
    """
    p = Path(home or lock_home()) / SETTINGS_NAME
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {"heavy_programs": [], "exempt": []}, None
    except OSError as e:
        return None, "the lock settings %s could not be read (%s: %s)" % (p, type(e).__name__, e)
    try:
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            raise ValueError("it is not a JSON object")
        out = {}
        for key in ("heavy_programs", "exempt"):
            v = doc.get(key, [])
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                raise ValueError("`%s` is not a list of non-empty strings" % key)
            out[key] = list(v)
        for pat in out["heavy_programs"]:
            re.compile(pat)
    except (ValueError, re.error) as e:
        return None, "the lock settings %s are not usable (%s); fix the file, then run again" % (p, e)
    return out, None


class Programs:
    """The heavy programs of this machine, from the settings: which executable is one, and which command line merely
    names one."""

    def __init__(self, patterns=()):
        self.patterns = tuple(patterns)
        alt = "|".join("(?:%s)" % p for p in self.patterns)
        self._whole = re.compile(alt, re.I) if alt else None
        self._word = re.compile(r"(?<![\w-])(?:%s)(?![\w-])" % alt, re.I) if alt else None

    def is_heavy(self, stem):
        """A heavy program's own name: an executable's stem, or a dotnet host's program without `.dll`."""
        return bool(self._whole and self._whole.fullmatch(stem or ""))

    def named_in(self, cmd):
        """A command line that names a heavy program as a whole word (a watcher, a shell, an editor)."""
        return bool(self._word and self._word.search(cmd or ""))


SETTINGS, SETTINGS_ERROR = read_settings()
PROGRAMS = Programs((SETTINGS or {}).get("heavy_programs", ()))
LOCK_GLOBS = ("GAME-LOCK*", "HEAVY-LOCK*", "SMALL-LOCK*")
LOG_NAME = "idle_lock.log"
#: What a slot, a lock and a ticket record as their writer.
HELPER = "idle_lock.py (DevBench Companion)"
#: The one machine-wide slot under the runs root (a name no lock glob matches), its guard and the nesting variable.
SLOT_NAME = "HEAVY-SLOT"
SLOT_ENV = "IDLE_LOCK_SLOT"
#: Two kinds of machine use (2026-11-26, the operator's rule): heavy compute and a game launch do not wait for each
#: other. Each has its own slot; an `exclusive` hold (performance benchmarking) takes both and waits for both.
GAME_SLOT_NAME = "GAME-SLOT"
CLASSES = ("heavy", "game", "exclusive", "small")
SLOTS_OF = {"heavy": (SLOT_NAME,), "game": (GAME_SLOT_NAME,), "exclusive": (SLOT_NAME, GAME_SLOT_NAME)}
SLOT_FILE_ENV = "IDLE_LOCK_SLOT_FILE"
#: The small lane (2026-11-27): a SMALL-LOCK job takes any one of SMALL_SLOTS slots (SMALL-SLOT-1..N, names no lock
#: glob matches) beside heavy work and game launches, under these caps. An exclusive hold takes every small slot too.
SMALL_SLOTS = 2
SMALL_SLOT_PREFIX = "SMALL-SLOT-"
SMALL_PREFIX = "SMALL-LOCK"
SMALL_MAX_MIN = 15.0                # --max-min at most this for a small job
SMALL_MEM_CAP_GB = 6.0              # --mem-cap-gb default for a small job
SMALL_MEM_CAP_MAX_GB = 8.0          # and its largest allowed value
SMALL_MIN_FREE_GB = 8.0             # --min-free-gb default for a small job (16 for the others)
SMALL_CHECKS = 1                    # --checks default for a small job (3 for the others)
EXIT_MEM_CAP = 125                  # hold's exit when a small job reached its memory cap and was stopped
MEM_CAP_STOP = "small-mem-cap"      # the observer's stop reason (and the release reason) for that
SCRIPT_CHECK_S = 30.0               # the queue-time syntax check of a job's script, at most this long
PREFLIGHT_S = 60.0                  # each --preflight command, at most this long
DEFAULT_MIN_FREE_GB, DEFAULT_CHECKS = 16.0, 3
#: Set (to anything) only by a test of this tool: lets `hold` use a runs root other than the machine's shared one.
PRIVATE_ROOT_ENV = "IDLE_LOCK_PRIVATE_ROOT"


def small_slot_names():
    """SMALL-SLOT-1 .. SMALL-SLOT-<SMALL_SLOTS>, read at call time."""
    return tuple("%s%d" % (SMALL_SLOT_PREFIX, i) for i in range(1, SMALL_SLOTS + 1))


def slots_of(klass):
    """The slots a class needs: heavy HEAVY-SLOT, game GAME-SLOT, small ANY ONE of the small slots, exclusive all of
    them (both machine slots and every small slot)."""
    if klass == "small":
        return small_slot_names()
    if klass == "exclusive":
        return SLOTS_OF["exclusive"] + small_slot_names()
    return SLOTS_OF[klass]
#: Build servers stay out of a held job (a lingering one keeps the job's tree, and so the slot, until its idle exit).
BUILD_ENV = {"MSBUILDDISABLENODEREUSE": "1", "UseSharedCompilation": "false", "DOTNET_CLI_USE_MSBUILD_SERVER": "0"}
#: The kept job output beside the lock log: a name no lock glob matches.
OUTPUT_PREFIX = "held-job-"
SLOT_FLAGS = os.O_CREAT | os.O_EXCL | os.O_WRONLY  # the machine-wide take: exactly one creator succeeds
SLOT_RETRY_S = 5.0
SLOT_UNWRITTEN_S = 60.0
#: The queue: one ticket per waiter directly under the runs root (no lock glob matches), its log and guard; timings.
QUEUE_PREFIX = "HEAVY-QUEUE-"
QUEUE_LOG = "HEAVY-QUEUE.log"
QUEUE_GUARD = "HEAVY-QUEUE"
QUEUE_GRACE_S = 300.0       # a gone waiter whose anchor runs keeps its place this long after its last heartbeat
LEGACY_YIELD_S = 900.0      # a new head defers to an earlier old-code waiter for this much free slot at most
LEGACY_SCAN_S = 60.0        # old-code waiters are looked for at most this often (real time)
TURN_POLL_S = 5.0
HEARTBEAT_S = 30.0
PAUSE_NAME = "PAUSE-MACHINE"
#: How often a held lock re-reads its disk floors (logged, never enforced, while the job runs).
DISK_WATCH_S = 60.0
#: Executable paths that never count (the settings' `exempt`): a Mod Organizer that serves no instance under test.
DEFAULT_EXEMPT = tuple((SETTINGS or {}).get("exempt", ()))
#: The executables a game launch waits for, by base name.
NAMES = GAME_NAMES


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S %Z")


def class_of_name(lock):
    """The class a lock's file name states: `GAME-LOCK*` is a game launch, `SMALL-LOCK*` a small job, anything else
    heavy compute."""
    name = Path(str(lock)).name.upper() if lock else ""
    if name.startswith("GAME-LOCK"):
        return "game"
    return "small" if name.startswith(SMALL_PREFIX) else "heavy"


def conflicts(a, b):
    """Whether two classes wait for each other: the same class does, and `exclusive` does with everything."""
    return a == "exclusive" or b == "exclusive" or a == b


def waits_for_lock(klass, other):
    """Whether a `klass` caller waits for a running lock of class `other`: when the classes conflict, except that small
    jobs do not wait for each other's locks (their slots bound how many run at once)."""
    return conflicts(klass, other) and not (klass == other == "small")


def root_refusal(opts):
    """One sentence when a hold names a runs root other than the machine's shared one, else None. The slots, the queue
    and the pause file live under the runs root, so a hold on another root waits for nobody and nobody waits for it
    (2026-11-27: a small job given `--runs-root <its run folder>` took a private slot beside two running small jobs).
    A test of this tool sets IDLE_LOCK_PRIVATE_ROOT."""
    root = getattr(opts, "runs_root", None) or RUNS_ROOT
    if os.environ.get(PRIVATE_ROOT_ENV) or _norm(root) == _norm(RUNS_ROOT):
        return None
    return ("refusing: --runs-root %s is not the machine's shared queue (%s), so this hold would wait for nobody and "
            "nobody would wait for it; drop --runs-root and queue again (the lock file may live anywhere)."
            % (root, RUNS_ROOT))


def class_refusal(opts):
    """One sentence when the lock name and `--class` disagree about the small lane, else None. Small is stated by the
    name only, so a waiter running older code (which reads only the name) never mistakes it."""
    lock, k = getattr(opts, "lock", None), getattr(opts, "klass", None)
    named_small = class_of_name(lock) == "small"
    if k == "small" and not named_small:
        return ("refusing: --class small needs a lock whose file name starts with SMALL-LOCK (got %s); rename the lock "
                "SMALL-LOCK-<name>, or drop --class small." % Path(str(lock)).name)
    if named_small and k and k != "small":
        return ("refusing: the lock %s names the small lane (SMALL-LOCK) but --class is %s; drop --class, or use a "
                "HEAVY-LOCK or GAME-LOCK name for %s work." % (Path(str(lock)).name, k, k))
    return None


def resolve_defaults(opts):
    """Fill the class-dependent defaults the parser left unset: --min-free-gb 8 and --checks 1 for a small job (16 and
    3 for the others), --mem-cap-gb 6 for a small job (none for the others)."""
    small = class_for(opts) == "small"
    if getattr(opts, "min_free_gb", None) is None:
        opts.min_free_gb = SMALL_MIN_FREE_GB if small else DEFAULT_MIN_FREE_GB
    if getattr(opts, "checks", None) is None:
        opts.checks = SMALL_CHECKS if small else DEFAULT_CHECKS
    if small and getattr(opts, "mem_cap_gb", None) is None:
        opts.mem_cap_gb = SMALL_MEM_CAP_GB
    return opts


def small_refusal(opts, cmd):
    """One sentence when a hold breaks the small lane's caps (or asks for a memory cap outside it), else None."""
    small = class_for(opts) == "small"
    cap = getattr(opts, "mem_cap_gb", None)
    if not small:
        if cap is not None:
            return ("refusing: --mem-cap-gb applies to the small lane only; drop it, or use a SMALL-LOCK name for a "
                    "job that fits the small lane.")
        return None
    if opts.max_min > SMALL_MAX_MIN:
        return ("refusing: a small job may hold for at most %g min (--max-min %g); give a shorter --max-min, or queue "
                "it as heavy under a HEAVY-LOCK name." % (SMALL_MAX_MIN, opts.max_min))
    if cap is None or not 0 < cap <= SMALL_MEM_CAP_MAX_GB:
        return ("refusing: a small job's --mem-cap-gb must be above 0 and at most %g GB (got %s); give a smaller cap, "
                "or queue it as heavy under a HEAVY-LOCK name." % (SMALL_MEM_CAP_MAX_GB, cap))
    if not cmd:
        return ("refusing: a small hold needs a command to run after `--` (the lane caps that command's memory); give "
                "the command, or queue the work as heavy under a HEAVY-LOCK name.")
    return None


def lock_class(path):
    """A lock file's class: the one its holder recorded, else the one its name states (a lock written by older code)."""
    try:
        c = json.loads(read_shared(path))
        k = c.get("class") if isinstance(c, dict) else None
    except (ValueError, OSError):
        k = None
    return k if k in CLASSES else class_of_name(path)


def class_for(opts):
    """The class of a command: `--class`, else its lock's name (`hold`) or its own lock's name (`wait`), else
    `exclusive` (a bare `status` or `wait` counts everything, as before the classes existed)."""
    k = getattr(opts, "klass", None)
    if k:
        return k
    lock = getattr(opts, "lock", None) or getattr(opts, "own_lock", None)
    return class_of_name(lock) if lock else "exclusive"


def exe_path(cmd):
    toks = [a or b for a, b in _TOKEN_RE.findall(cmd or "")]
    return toks[0].lower().replace("/", "\\") if toks else ""


def descendants(procs, roots):
    """The pids of `roots` and every process below them, by the table's parent pids. A process whose parent has already
    exited is not found below its grandparent (the table no longer links them), so it is not skipped: the safe side."""
    kids = {}
    for p in procs:
        kids.setdefault(p.get("ppid"), []).append(p.get("pid"))
    out, todo = set(), [r for r in roots if r is not None]
    while todo:
        cur = todo.pop()
        if cur in out:
            continue
        out.add(cur)
        todo += [c for c in kids.get(cur, []) if c != cur]
    return out


def blocking(procs, self_pid=None, exempt=DEFAULT_EXEMPT, klass="exclusive", small_holders=(), programs=None):
    """(counted, noted): counted processes match by executable; noted ones only name a heavy program in their command
    line. A `heavy` caller counts the machine's heavy programs only (`programs`, default the settings' list), a `game`
    caller the game, its loaders, Mod Organizer and OBS only; an `exclusive` caller counts both; a `small` caller
    counts none. A `heavy` or `game` caller skips every process below a running small job's holder (`small_holders`,
    pids); an `exclusive` caller counts them."""
    programs = PROGRAMS if programs is None else programs
    games, probes = klass in ("game", "exclusive"), klass in ("heavy", "exclusive")
    own = _ancestors(procs, self_pid) if self_pid is not None else set()
    if klass in ("heavy", "game") and small_holders:
        own = own | descendants(procs, small_holders)
    ex = {e.lower().replace("/", "\\") for e in exempt}
    counted, noted = [], []
    for p in procs:
        if p.get("pid") in own:
            continue
        name, cmd = p.get("name") or "", p.get("cmd") or ""
        base = _base(name)
        if exe_path(cmd) in ex:
            continue
        prog = dotnet_program(cmd) if base == "dotnet" else ""
        if base in NAMES:
            if games:
                counted.append("%s pid %s" % (name, p.get("pid")))
        elif programs.is_heavy(base):
            if probes:
                counted.append("%s pid %s" % (name, p.get("pid")))
        elif prog.endswith(".dll") and programs.is_heavy(prog[:-4]):
            if probes:
                counted.append("%s pid %s hosting %s" % (name, p.get("pid"), prog))
        elif probes and programs.named_in(cmd):
            noted.append("%s pid %s" % (name, p.get("pid")))
    return counted, noted


def alive(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259          # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_shared(path):
    """A small file's text, opened so that a holder deleting or replacing it meanwhile is never refused (Windows
    FILE_SHARE_DELETE; Python's own open() refuses the delete, which left a lock behind in a test, 2026-10-16).
    FileNotFoundError when it does not exist or is being deleted."""
    if os.name != "nt":
        return Path(path).read_text(encoding="utf-8")
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    h = k.CreateFileW(str(path), 0x80000000, 0x7, None, 3, 0x80, None)   # GENERIC_READ, share all, OPEN_EXISTING
    if h is None or h == wintypes.HANDLE(-1).value:
        err = ctypes.get_last_error()
        if err in (2, 3, 5):                                # missing, or delete pending
            raise FileNotFoundError(2, "not found", str(path))
        raise OSError(err, "cannot open", str(path))
    fd = msvcrt.open_osfhandle(h, os.O_RDONLY)
    with os.fdopen(fd, "r", encoding="utf-8") as fh:
        return fh.read()


def unlink_retry(path, tries=60):
    """Delete a file this process owns, retrying while an old-code reader has it open; True when gone."""
    for _ in range(tries):
        try:
            Path(path).unlink(missing_ok=True)
            return True
        except PermissionError:
            time.sleep(0.05)
    return False


def lockref_path(root, lock):
    """Where the reference to `lock` is kept under the runs root."""
    import hashlib
    return Path(root) / (LOCKREF_PREFIX + hashlib.sha256(_norm(lock).encode("utf-8")).hexdigest()[:16] + ".json")


def write_lockref(root, lock):
    """Leave a reference to a lock just taken, so a check finds it wherever it lives. Best effort: the slot still
    arbitrates when it cannot be written."""
    with contextlib.suppress(OSError):
        Path(root).mkdir(parents=True, exist_ok=True)
        lockref_path(root, lock).write_text(json.dumps({"lock": str(Path(lock).resolve())}), encoding="utf-8")


def referenced_locks(root):
    """The lock files referenced under the runs root that still exist. A reference whose lock is gone is removed."""
    out = []
    for ref in Path(root).glob(LOCKREF_PREFIX + "*.json"):
        try:
            c = json.loads(read_shared(ref))
            lock = Path(c["lock"]) if isinstance(c, dict) and isinstance(c.get("lock"), str) else None
        except (OSError, ValueError):
            continue
        if lock is not None and lock.is_file():
            out.append(lock)
        elif lock is not None:
            unlink_retry(ref, tries=2)
    return out


def find_locks(root):
    """Every lock file a check counts: those one or two folders below the runs root, and those referenced there."""
    root = Path(root)
    out = []
    for depth in ("*", "*/*"):
        for g in LOCK_GLOBS:
            out += [p for p in root.glob(depth + "/" + g) if p.is_file()]
    seen = {_norm(p) for p in out}
    out += [p for p in referenced_locks(root) if _norm(p) not in seen]
    return sorted(set(out))


def drop_lockref(root, lock):
    """Remove the reference to a lock this holder has just released (a lock still there keeps its reference)."""
    if not Path(lock).exists():
        unlink_retry(lockref_path(root, lock), tries=2)


def settings_refusal():
    """One sentence when the lock's settings file is unusable, else None."""
    return ("refusing: %s." % SETTINGS_ERROR) if SETTINGS_ERROR else None


def describe_lock(path, now_s=None):
    """One sentence on a lock file: its holder running, past its maximum, stale, or unknown."""
    now_s = time.time() if now_s is None else now_s
    try:
        c = json.loads(read_shared(path))
        if not isinstance(c, dict):
            c = {}
    except (ValueError, OSError):
        c = {}
    pid, purpose = c.get("pid"), c.get("purpose") or c.get("lane") or "purpose not recorded"
    if not isinstance(pid, int) or isinstance(pid, bool):
        return "lock %s: holder pid not recorded (%s); a person must check it" % (path, purpose)
    if not alive(pid):
        return ("STALE lock %s: holder pid %d is not running (%s, taken %s); not removed - check no job it started is "
                "running, then delete it by hand" % (path, pid, purpose, c.get("started") or c.get("taken") or c.get("at")))
    dl = c.get("deadlineEpoch")
    if isinstance(dl, (int, float)) and now_s > dl + 60:
        return "lock %s: holder pid %d running PAST its stated maximum of %s min (%s)" % (path, pid, c.get("maxMinutes"), purpose)
    return "lock %s: held by running pid %d (%s)" % (path, pid, purpose)


def snapshot():
    """The process table and free physical memory, read once through CIM and parsed leniently: a command line holding
    a control character made a strict json.loads refuse the whole snapshot (seen 2026-10-11)."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command", PS_SNAPSHOT], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0 or not r.stdout.strip():
        raise SnapshotUnavailable("process snapshot failed (exit %s) %s" % (r.returncode, (r.stderr or "").strip()[:200]))
    doc = json.loads(r.stdout, strict=False)
    free_kb, procs = doc.get("freeKB"), doc.get("processes")
    if not isinstance(free_kb, int) or free_kb <= 0 or not isinstance(procs, list) or not procs:
        raise SnapshotUnavailable("free memory or process list missing from the snapshot")
    return {"freeMB": round(free_kb / 1024), "self": os.getpid(),
            "processes": [{"name": p.get("Name") or "", "pid": p.get("ProcessId"), "ppid": p.get("ParentProcessId"),
                           "cmd": p.get("CommandLine") or ""} for p in procs]}


def cpu_percent():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "(Get-Counter '\\Processor(_Total)\\% Processor Time' -SampleInterval 3 -MaxSamples 1)"
                        ".CounterSamples[0].CookedValue"], capture_output=True, text=True, timeout=60)
    return float(r.stdout.strip()) if r.stdout.strip() else None


def pause_file(opts):
    return Path(getattr(opts, "pause_file", None) or Path(getattr(opts, "runs_root", None) or RUNS_ROOT).parent / PAUSE_NAME)


def pause_reason(opts):
    p = pause_file(opts)
    return ("PAUSE-MACHINE present (%s): nothing new starts until it is removed" % p) if p.exists() else None


def disk_floor(text):
    """argparse type for --min-disk: `VOLUME=GIB` -> (volume, GiB)."""
    vol, sep, gib = str(text).rpartition("=")
    try:
        g = float(gib)
    except ValueError:
        g = None
    if not sep or not vol.strip() or g is None or not 0 < g < float("inf"):
        raise argparse.ArgumentTypeError("expected VOLUME=GIB, e.g. X:=22 (a drive or a path on it, then a positive "
                                         "GiB floor), got %r" % text)
    return vol.strip(), g


def disk_free(volume):
    """Free space on the volume holding `volume` (a drive such as `X:`, or a path on it), in GiB; raises when unreadable."""
    v = str(volume)
    if re.fullmatch(r"[A-Za-z]:", v):
        v += "\\"
    return shutil.disk_usage(v).free / 2 ** 30


def disk_floors(opts):
    return [tuple(f) for f in (getattr(opts, "min_disk", None) or [])]


def disk_readings(floors):
    """[{volume, freeGiB, floorGiB, error}] for each floor; an unreadable volume has freeGiB None and its error."""
    out = []
    for vol, floor in floors:
        try:
            free, err = round(float(disk_free(vol)), 2), None
        except Exception as e:                              # unreadable: reported, never counted as enough
            free, err = None, ("%s: %s" % (type(e).__name__, e))[:200]
        out.append({"volume": vol, "freeGiB": free, "floorGiB": floor, "error": err})
    return out


def disk_short(readings):
    """One phrase per floor not met; an unreadable volume never passes."""
    out = []
    for r in readings:
        if r["error"] is not None or r["freeGiB"] is None:
            out.append("disk %s free space unreadable (%s); not counted as enough" % (r["volume"], r["error"]))
        elif r["freeGiB"] < r["floorGiB"]:
            out.append("disk %s has %.1f GiB free, below its %g GiB floor" % (r["volume"], r["freeGiB"], r["floorGiB"]))
    return out


class DiskWatch(threading.Thread):
    """While a lock is held: re-read the disk floors every `interval` s and log each fall below a floor, each recovery
    and each unreadable reading. It never stops the job."""

    def __init__(self, lock, floors, interval):
        super().__init__(daemon=True, name="idle-lock-disk-watch")
        self.lock, self.floors, self.interval = lock, floors, interval
        self.halt, self.state, self.low = threading.Event(), {}, {}

    def run(self):
        while not self.halt.wait(self.interval):
            try:
                self.once()
            except Exception as e:                          # the watch must never take the hold down
                with contextlib.suppress(Exception):
                    log_line(self.lock, step="disk_watch_error", error=str(e)[:200])

    def once(self):
        for r in disk_readings(self.floors):
            vol, free, floor = r["volume"], r["freeGiB"], r["floorGiB"]
            new = "unreadable" if r["error"] is not None or free is None else ("below" if free < floor else "ok")
            if new == "below":
                self.low[vol] = min(free, self.low.get(vol, free))
            old, self.state[vol] = self.state.get(vol, "ok"), new
            if new == old:
                continue
            if new == "below":
                log_line(self.lock, step="disk_below_floor", volume=vol, freeGiB=free, floorGiB=floor, note="disk %s has %.1f GiB free, below its %g GiB floor; logged, the held job is not stopped" % (vol, free, floor))
            elif new == "unreadable":
                log_line(self.lock, step="disk_unreadable", volume=vol, floorGiB=floor, error=r["error"])
            else:
                log_line(self.lock, step="disk_recovered", volume=vol, freeGiB=free, floorGiB=floor)

    def stop(self):
        self.halt.set()
        self.join(timeout=10)


def small_holder_pids(runs_root, locks=None):
    """The running holder pids of small jobs: those recorded in a live SMALL-LOCK file (class small) and in a small
    slot. A heavy or game check skips the processes below them."""
    out = set()
    for lk in (find_locks(runs_root) if locks is None else locks):
        if lock_class(lk) == "small":
            pid = _lock_pid(lk)
            if alive(pid):
                out.add(pid)
    for name in small_slot_names():
        pid = (_read_slot(slot_path(runs_root, name))[1] or {}).get("pid")
        if alive(pid):
            out.add(pid)
    return out


def check(opts, snap=None, cpu=None):
    """One check: {"idle", "reasons", "noted", "freeMB"}. `snap`/`cpu` inject readings (tests)."""
    reasons = []
    paused = pause_reason(opts)
    if paused:
        reasons.append(paused)
    if SETTINGS_ERROR:                                      # unknown heavy programs: not known to be idle
        reasons.append(SETTINGS_ERROR)
    klass = class_for(opts)
    own = os.path.normcase(os.path.abspath(opts.own_lock)) if opts.own_lock else None
    locks = find_locks(opts.runs_root)
    for lk in locks:
        if own and os.path.normcase(os.path.abspath(lk)) == own:
            continue
        if not waits_for_lock(klass, lock_class(lk)):       # a game launch and heavy compute do not wait for each other
            continue
        reasons.append(describe_lock(lk))
    disk = disk_readings(disk_floors(opts))
    reasons += disk_short(disk)
    free, noted = None, []
    try:
        snap = snapshot() if snap is None else snap
        holders = small_holder_pids(opts.runs_root, locks) if klass in ("heavy", "game") else ()
        counted, noted = blocking(snap["processes"], snap.get("self"), opts.exempt, klass, holders)
        reasons += ["running " + c for c in counted]
        free = snap.get("freeMB")
        floor = opts.min_free_gb if opts.min_free_gb is not None else (
            SMALL_MIN_FREE_GB if klass == "small" else DEFAULT_MIN_FREE_GB)
        if free is None or free < floor * 1024:
            reasons.append("free memory %s GB below %g GB" % (None if free is None else free // 1024, floor))
    except Exception as e:                                  # missing data is not an idle machine
        reasons.append("process/memory snapshot unavailable: %s" % e)
    if opts.max_cpu is not None:
        c = cpu_percent() if cpu is None else cpu
        if c is None or c >= opts.max_cpu:
            reasons.append("cpu %s %% not below %g %%" % (None if c is None else round(c), opts.max_cpu))
    return {"idle": not reasons, "reasons": reasons, "noted": noted, "freeMB": free, "disk": disk, "class": klass}


def wait_idle(opts, timeout_min, checker=None, sleep=time.sleep, clock=time.monotonic, out=print):
    """True once idle on `opts.checks` consecutive checks; False (reasons printed) after `timeout_min`."""
    checker = checker or (lambda: check(opts))
    end = clock() + timeout_min * 60
    ok, last, last_noted, r = 0, None, None, {"reasons": []}
    out("waiting for idle (up to %g min, %d consecutive checks) from %s" % (timeout_min, opts.checks, now()), flush=True)
    while True:
        r = checker()
        if r.get("noted") and r["noted"] != last_noted:
            out("noted, not counted (command line names a probe; not a probe executable): %s" % ", ".join(r["noted"]), flush=True)
            last_noted = r["noted"]
        if r["idle"]:
            ok += 1
            if ok >= opts.checks:
                out("idle on %d checks at %s (free %s MB)" % (ok, now(), r.get("freeMB")), flush=True)
                return True
            pause = opts.ok_interval_s
        else:
            ok = 0
            why = "; ".join(r["reasons"])
            if why != last:
                out("waiting since %s: %s" % (now(), why), flush=True)
                last = why
            pause = opts.busy_interval_s
        if clock() + pause > end:
            out("gave up waiting for idle after %g min at %s: %s" % (timeout_min, now(),
                "; ".join(r["reasons"]) or "idle on only %d of %d checks" % (ok, opts.checks)), flush=True)
            return False
        sleep(pause)


def log_line(lock, **rec):
    rec["t"] = now()
    rec["lock"] = str(lock)
    line = json.dumps(rec)
    with open(Path(lock).parent / LOG_NAME, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


def take(lock, purpose, max_min, klass=None, **extra):
    """Create the lock atomically. Returns None when taken, else the one-sentence refusal (the file is untouched)."""
    content = {"pid": os.getpid(), "started": now(), "startedEpoch": time.time(), "purpose": purpose,
               "maxMinutes": max_min, "deadlineEpoch": time.time() + max_min * 60, "host": socket.gethostname(),
               "class": klass or class_of_name(lock), "helper": HELPER}
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return "refusing: " + describe_lock(lock)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(content, fh)
    log_line(lock, step="taken", pid=os.getpid(), purpose=purpose, maxMinutes=max_min, **extra)
    return None


def release(lock, reason, **extra):
    """Remove the lock if this process holds it; always write the release line."""
    try:
        c = json.loads(read_shared(lock))
        mine = c.get("pid") == os.getpid()
    except (ValueError, OSError):
        mine = False
    if mine and not unlink_retry(lock):
        log_line(lock, step="release_failed", reason=reason, why="the lock file stayed open in another process", **extra)
        return
    log_line(lock, step="released" if mine else "release_skipped_not_ours", reason=reason, **extra)


def slot_path(runs_root, name=SLOT_NAME):
    return Path(runs_root) / name


def _read_slot(path):
    """(raw text, parsed dict) of the slot; (None, None) when it does not exist."""
    try:
        raw = read_shared(path)
    except FileNotFoundError:
        return None, None
    except OSError:
        return "", {}
    try:
        c = json.loads(raw)
    except ValueError:
        c = {}
    return raw, (c if isinstance(c, dict) else {})


def describe_slot(path, c):
    pid = c.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return "machine slot %s is being written or unreadable" % path
    return "machine slot %s held by %s pid %d for %s (%s)" % (path, "running" if alive(pid) else "STOPPED", pid,
                                                             c.get("lock"), c.get("purpose"))


def _slot_stale(path, c, now_s=None):
    pid = c.get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool):
        return not alive(pid)
    try:                                                    # unwritten: its creator may be writing it right now
        return (time.time() if now_s is None else now_s) - os.path.getmtime(path) > SLOT_UNWRITTEN_S
    except OSError:
        return False


@contextlib.contextmanager
def _guard(path):
    """A short OS-level lock (released by the OS if this process dies) around reclaiming a stale slot. Yields False
    when another process holds it."""
    fh = open(str(path) + ".guard", "a+b")
    got = False
    try:
        fh.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            got = True
        except OSError:
            got = False
        yield got
    finally:
        if got and os.name == "nt":
            import msvcrt
            fh.seek(0)
            with contextlib.suppress(OSError):
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        fh.close()


def _reclaim_slot(path, raw, c, lock):
    """Remove a stale slot if it is still the one read (same text) and still stale; logged. Under the guard, only
    the holder removes a live slot and a create cannot replace an existing file, so the text read is the text removed."""
    with _guard(path) as got:
        if not got:
            return
        raw2, c2 = _read_slot(path)
        if raw2 is None or raw2 != raw or not _slot_stale(path, c2):
            return
        if not unlink_retry(path):
            return
        log_line(lock, step="slot_reclaimed", slot=str(path), deadPid=c.get("pid"), deadLock=c.get("lock"),
                 deadPurpose=c.get("purpose"), deadTaken=c.get("taken"))


def take_slot(runs_root, lock, purpose, name=SLOT_NAME, token=None, klass=None):
    """The machine-wide take of one slot. Returns ("taken", token), ("nested", token) when a parent hold's slot is
    inherited, or ("busy", sentence) when another holder has it. `token` reuses a token (an exclusive hold names both
    slots with one)."""
    path = slot_path(runs_root, name)
    inherited = os.environ.get(SLOT_ENV)
    c = {}
    for _ in range(3):
        try:
            fd = os.open(str(path), SLOT_FLAGS)
        except FileExistsError:
            raw, c = _read_slot(path)
            if raw is None:
                continue                                    # released between the create and the read
            if inherited and c.get("token") == inherited and alive(c.get("pid")):
                log_line(lock, step="slot_inherited", slot=str(path), holderPid=c.get("pid"), holderLock=c.get("lock"))
                return "nested", inherited
            if not _slot_stale(path, c):
                return "busy", describe_slot(path, c)
            _reclaim_slot(path, raw, c, lock)
            continue
        token = token or uuid.uuid4().hex
        content = {"pid": os.getpid(), "token": token, "lock": str(lock), "purpose": purpose, "taken": now(),
                   "takenEpoch": time.time(), "host": socket.gethostname(), "class": klass or class_of_name(lock),
                   "helper": HELPER}
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(content, fh)
        log_line(lock, step="slot_taken", slot=str(path), pid=os.getpid(), purpose=purpose)
        return "taken", token
    return "busy", describe_slot(path, c or {})


def take_slots(runs_root, lock, purpose, klass):
    """Take every slot the class needs (heavy: HEAVY-SLOT; game: GAME-SLOT; exclusive: both and every small slot, under
    one token), all or none; a small job takes the first free small slot. Returns as `take_slot`."""
    if klass == "small":
        why = []
        for name in small_slot_names():
            mode, tok = take_slot(runs_root, lock, purpose, name=name, klass=klass)
            if mode in ("taken", "nested"):
                return mode, tok
            why.append(tok)
        return "busy", "every small slot is busy: " + "; ".join(why)
    token, got = None, []
    for name in slots_of(klass):
        mode, tok = take_slot(runs_root, lock, purpose, name=name, token=token, klass=klass)
        if mode == "nested":
            return mode, tok
        if mode == "busy":
            for g in got:
                release_slot(runs_root, token, lock, "the other slot was busy", name=g)
            return mode, tok
        token = tok
        got.append(name)
    return "taken", token


def release_slot(runs_root, token, lock, reason, name=SLOT_NAME):
    """Remove the slot only when it names this holder's token; a slot naming anyone else is left and logged."""
    path = slot_path(runs_root, name)
    raw, c = _read_slot(path)
    if raw is not None and c.get("token") == token and c.get("pid") == os.getpid():
        gone = unlink_retry(path)
        log_line(lock, step="slot_released" if gone else "slot_release_failed", slot=str(path), reason=reason)
    else:
        log_line(lock, step="slot_release_skipped_not_ours", slot=str(path), reason=reason,
                 holderPid=(c or {}).get("pid"), holderLock=(c or {}).get("lock"))


def held_slot_names(runs_root, token, klass):
    """The slots this holder's token is on: for a small job the one small slot it took, else the class's slots."""
    if klass != "small":
        return slots_of(klass)
    return tuple(n for n in small_slot_names() if (_read_slot(slot_path(runs_root, n))[1] or {}).get("token") == token)


def release_slots(runs_root, token, lock, reason, klass):
    """Release every slot this holder took (see `release_slot`)."""
    for name in held_slot_names(runs_root, token, klass):
        release_slot(runs_root, token, lock, reason, name=name)


#: Process table with start times (CIM); the anchor rule and the old-waiter scan read it.
PS_PROCS = ("$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process | ForEach-Object { [pscustomobject]@{"
            "pid=$_.ProcessId; ppid=$_.ParentProcessId; name=$_.Name; cmd=$_.CommandLine; "
            "created=$_.CreationDate.ToUniversalTime().ToString('o')} } | ConvertTo-Json -Compress")
_TOKEN = re.compile(r'"([^"]*)"|(\S+)')


def proc_table():
    """{pid: {pid, ppid, name, cmd, start}}; raises SnapshotUnavailable when the table cannot be read."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command", PS_PROCS], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0 or not r.stdout.strip():
        raise SnapshotUnavailable("process table failed (exit %s)" % r.returncode)
    rows = json.loads(r.stdout, strict=False)
    out = {}
    for p in (rows if isinstance(rows, list) else [rows]):
        try:
            st = datetime.fromisoformat(str(p.get("created")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            st = None
        out[p.get("pid")] = {"pid": p.get("pid"), "ppid": p.get("ppid"), "name": p.get("name") or "",
                             "cmd": p.get("cmd") or "", "start": st}
    return out


def start_time(pid):
    """A running process's start (epoch seconds) from GetProcessTimes; None when unreadable."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or os.name != "nt":
        return None
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    t = [ctypes.c_ulonglong() for _ in range(4)]
    ok = k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    k.CloseHandle(h)
    return t[0].value / 1e7 - 11644473600.0 if ok else None


def alive_as(pid, start):
    """The process is running and is the one that started at `start` (pid reuse guard, 2 s)."""
    if not alive(pid):
        return False
    s = start_time(pid) if start is not None else None
    return start is None or s is None or abs(s - start) <= 2.0


def anchor_of(procs, pid):
    """(pid, start) of the waiter's anchor: its parent, climbed while the next parent has the identical command line and
    an earlier start. The waiter itself when it has no parent in the table (or the parent started after it)."""
    me = procs.get(pid) or {"pid": pid, "start": start_time(pid), "ppid": None}
    cur = procs.get(me.get("ppid"))
    if not cur or cur.get("start") is None or (me.get("start") is not None and cur["start"] > me["start"] + 1):
        return pid, me.get("start")
    while True:
        up = procs.get(cur.get("ppid"))
        if not up or up.get("cmd") != cur.get("cmd") or up.get("start") is None or up["start"] > cur["start"]:
            return cur["pid"], cur["start"]
        cur = up


def ticket_key(apid, astart, lock=None):
    k = "a%d-%d" % (apid, int((astart or 0) * 1000))
    return k + ("-" + re.sub(r"[^A-Za-z0-9_.-]", "_", Path(lock).name)[:80] if lock else "")


def _norm(p):
    return os.path.normcase(os.path.abspath(str(p)))


def legacy_kind(p):
    """(kind, runs root, lock, purpose) when process `p` is python running `idle_lock.py hold` or `lane_wait.py`."""
    if not (p.get("name") or "").lower().startswith("python"):
        return None
    t = [a or b for a, b in _TOKEN.findall(p.get("cmd") or "")]
    if "--" in t:
        t = t[:t.index("--")]
    kind = None
    for i, x in enumerate(t):
        base = x.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if base == "idle_lock.py" and t[i + 1:i + 2] == ["hold"]:
            kind = "hold"
            break
        if base == "lane_wait.py":
            kind = "lane_wait"
            break
    if not kind:
        return None

    def opt(name):
        for i, x in enumerate(t):
            if x == name and i + 1 < len(t):
                return t[i + 1]
            if x.startswith(name + "="):
                return x.split("=", 1)[1]
        return None
    return kind, opt("--runs-root") or str(RUNS_ROOT), opt("--lock"), opt("--purpose")


def _lock_pid(lock):
    try:
        c = json.loads(read_shared(lock))
        return c.get("pid") if isinstance(c, dict) else None
    except (OSError, ValueError):
        return None


def live_locks(runs_root, exclude=None, klass="exclusive"):
    """One sentence per GAME-LOCK/HEAVY-LOCK/SMALL-LOCK under the root whose recorded holder is running (other than
    `exclude`) and that a `klass` caller waits for (a game lock does not hold up heavy compute, nor the reverse; small
    jobs wait only for exclusive locks; see `waits_for_lock`)."""
    ex = _norm(exclude) if exclude else None
    return [describe_lock(lk) for lk in find_locks(runs_root)
            if _norm(lk) != ex and alive(_lock_pid(lk)) and waits_for_lock(klass, lock_class(lk))]


def ticket_class(t):
    """A ticket's class: the one recorded, else the one its lock's name states (a waiter running older code)."""
    k = t.get("class")
    return k if k in CLASSES else class_of_name(t.get("lock"))


@contextlib.contextmanager
def _guard_wait(path, tries=60):
    """`_guard`, retried for about three seconds; yields whether it was got (the caller proceeds either way)."""
    for _ in range(tries):
        with _guard(path) as got:
            if got:
                yield True
                return
        time.sleep(0.05)
    yield False


class Queue:
    """The tickets under one runs root."""

    def __init__(self, runs_root):
        self.root = Path(runs_root)
        self.last_scan = None

    def path(self, key):
        return self.root / (QUEUE_PREFIX + key + ".json")

    def read_all(self):
        out = []
        for p in sorted(self.root.glob(QUEUE_PREFIX + "*.json")):
            try:
                raw = read_shared(p)
                t = json.loads(raw)
            except (OSError, ValueError):
                continue
            if isinstance(t, dict) and t.get("key"):
                out.append((p, raw, t))
        return out

    def log(self, **rec):
        rec["t"] = now()
        with open(self.root / QUEUE_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")

    def write(self, t):
        p = self.path(t["key"])
        tmp = p.with_name(p.name + ".%d.tmp" % os.getpid())
        tmp.write_text(json.dumps(t), encoding="utf-8")
        for _ in range(40):
            try:
                os.replace(tmp, p)
                return True
            except PermissionError:                         # a reader has it open for a moment
                time.sleep(0.05)
        tmp.unlink(missing_ok=True)
        return False

    def unlink_if(self, p, raw):
        """Remove ticket `p` only if it still holds `raw` (under the queue guard)."""
        with _guard_wait(self.root / QUEUE_GUARD):
            try:
                if read_shared(p) != raw:
                    return False
                return unlink_retry(p)
            except OSError:
                return False

    def legacy_holding(self, t, slot):
        wp = t.get("waiterPid")
        return wp is not None and (slot.get("pid") == wp or (t.get("lock") and _lock_pid(t["lock"]) == wp))

    def state_of(self, t, now_s, slot):
        """'entry' (counts in the order), 'holder', 'done' or 'dead'."""
        st = t.get("state")
        waiter_alive = alive_as(t.get("waiterPid"), t.get("waiterStart"))
        anchor_alive = alive_as(t.get("anchorPid"), t.get("anchorStart"))
        if st == "done":
            return "done" if anchor_alive else "dead"
        if st == "admitted":
            return "holder" if waiter_alive else "dead"
        if waiter_alive:
            return "holder" if str(t.get("kind", "")).startswith("legacy") and self.legacy_holding(t, slot) else "entry"
        if t.get("kind") == "legacy-hold":
            return "dead"
        if anchor_alive and now_s - (t.get("heartbeatEpoch") or 0) <= QUEUE_GRACE_S:
            return "entry"
        return "dead"

    def survey(self, now_s=None):
        """[(ticket, state)] after dropping the dead ones (each dropped ticket logged)."""
        now_s = time.time() if now_s is None else now_s
        slot = _read_slot(slot_path(self.root))[1] or {}
        out = []
        for p, raw, t in self.read_all():
            s = self.state_of(t, now_s, slot)
            if s == "dead":
                if self.unlink_if(p, raw):                  # a finished holder's record is cleared, a waiter dropped
                    self.log(step="cleared" if t.get("state") == "done" else "dropped", key=t["key"], kind=t.get("kind"), purpose=t.get("purpose"),
                             waiterPid=t.get("waiterPid"), anchorPid=t.get("anchorPid"), queued=t.get("queued"),
                             state=t.get("state"))
                continue
            out.append((t, s))
        return out

    def entries(self, now_s=None):
        e = [t for t, s in self.survey(now_s) if s == "entry"]
        e.sort(key=lambda t: (t.get("queuedEpoch") or 0, t["key"]))
        return e

    def kept_by_other(self, x, klass, rows=None):
        """Whether the waiting exclusive ticket `x` is itself kept waiting by work of a kind `klass` does not wait for
        (heavy or a small job for a game launch; a game launch or a small job for heavy; heavy or a game launch for a
        small job) that was queued before it: a holder or a waiter. Then a `klass` waiter goes past `x`: the slot it
        needs is no use to `x` yet. Only work queued BEFORE `x` counts, so once that has drained nothing new goes past
        and `x` cannot be put off for ever."""
        other = {c for c in CLASSES if c != "exclusive" and not conflicts(klass, c)}
        xq = ((x.get("queuedEpoch") or 0), x["key"])
        for t, s in (rows if rows is not None else self.survey()):
            if s in ("entry", "holder") and t["key"] != x["key"] and ticket_class(t) in other \
                    and ((t.get("queuedEpoch") or 0), t["key"]) < xq:
                return True
        return False

    def scan_legacy(self, force=False, procs=None):
        """Write a `legacy-*` ticket for each old-code waiter under this root that has none (throttled, real time)."""
        if not force and self.last_scan is not None and time.monotonic() - self.last_scan < LEGACY_SCAN_S:
            return
        self.last_scan = time.monotonic()
        try:
            procs = procs if procs is not None else proc_table()
        except Exception:                                   # no table: no new legacy tickets this round
            return
        root = _norm(self.root)
        tickets = {t["key"]: t for _, _, t in self.read_all()}
        known = {t.get("waiterPid") for t in tickets.values()}
        for p in procs.values():
            k = legacy_kind(p)
            if not k or _norm(k[1]) != root or p["pid"] in known or p["pid"] == os.getpid():
                continue
            kind, _, lock, purpose = k
            apid, ast = anchor_of(procs, p["pid"])
            key = ticket_key(apid, ast, lock if kind == "hold" else None)
            old = tickets.get(key)
            if old and old.get("state") == "waiting" and alive_as(old.get("waiterPid"), old.get("waiterStart")):
                continue
            queued = p.get("start") if kind == "hold" else ast
            if old and old.get("state") == "waiting":
                queued = old.get("queuedEpoch") or queued
            t = {"key": key, "kind": "legacy-" + kind, "purpose": purpose or (procs.get(apid) or {}).get("cmd", "")[-160:],
                 "lock": lock, "waiterPid": p["pid"], "waiterStart": p.get("start"), "anchorPid": apid,
                 "anchorStart": ast, "queuedEpoch": queued, "queued": _fmt(queued), "takeFirst": "--take-first" in
                 (p.get("cmd") or ""), "state": "waiting", "heartbeatEpoch": time.time(), "reasons": None,
                 "host": socket.gethostname(), "helper": HELPER + " (old-code waiter found by scan)"}
            with _guard_wait(self.root / QUEUE_GUARD):
                self.write(t)
            self.log(step="legacy_registered", key=key, kind=t["kind"], purpose=t["purpose"], waiterPid=p["pid"],
                     queued=t["queued"])


def _fmt(epoch):
    return time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(epoch)) if epoch else None


class Waiter:
    """This process's place in the queue."""

    def __init__(self, runs_root, kind, purpose, lock=None, take_first=False, klass=None):
        self.q = Queue(runs_root)
        self.kind, self.purpose, self.lock, self.take_first = kind, purpose, (str(lock) if lock else None), take_first
        self.klass = klass if klass in CLASSES else class_of_name(lock)
        self.pid, self.start = os.getpid(), start_time(os.getpid())
        self.key = self.queued = self.anchor = None
        self.state, self.reasons, self.last_hb = "waiting", None, 0.0
        self.free_since, self.skipped, self.jumped = None, set(), []

    def register(self, procs=None):
        try:
            procs = procs if procs is not None else proc_table()
        except Exception:
            procs = {}
        apid, ast = anchor_of(procs, self.pid) if self.pid in procs else (self.pid, self.start)
        self.anchor, self.anchor_cmd = (apid, ast), ((procs.get(apid) or {}).get("cmd") or "")[-160:]
        key = ticket_key(apid, ast, self.lock if self.kind == "hold" else None)
        base = ticket_key(apid, ast)
        tickets = {t["key"]: (p, raw, t) for p, raw, t in self.q.read_all()}
        queued, how, adopt = time.time(), "registered", None

        def free(t):
            return t.get("state") == "waiting" and (t.get("waiterPid") == self.pid or
                                                    not alive_as(t.get("waiterPid"), t.get("waiterStart")))
        if key in tickets and free(tickets[key][2]):
            queued, how = tickets[key][2].get("queuedEpoch") or queued, "adopted"
        elif key in tickets and tickets[key][2].get("state") == "waiting":
            key = "%s-p%d" % (key, self.pid)                  # a parallel waiter from the same anchor
        elif self.kind == "hold" and base in tickets and free(tickets[base][2]):
            queued, how, adopt = tickets[base][2].get("queuedEpoch") or queued, "adopted", tickets[base]
        self.key, self.queued = key, queued
        self.write()
        if adopt:
            self.q.unlink_if(adopt[0], adopt[1])
        self.q.log(step=how, key=key, kind=self.kind, purpose=self.purpose, waiterPid=self.pid, anchorPid=apid,
                   queued=_fmt(queued), takeFirst=self.take_first, **({"from": adopt[2]["key"]} if adopt else {}),
                   **{"class": self.klass})
        return self

    def ticket(self):
        return {"key": self.key, "kind": self.kind, "purpose": self.purpose or self.anchor_cmd, "lock": self.lock,
                "waiterPid": self.pid, "waiterStart": self.start, "anchorPid": self.anchor[0],
                "anchorStart": self.anchor[1], "anchorCmd": self.anchor_cmd, "queuedEpoch": self.queued,
                "queued": _fmt(self.queued), "takeFirst": self.take_first, "state": self.state,
                "heartbeatEpoch": time.time(), "reasons": self.reasons, "host": socket.gethostname(),
                "class": self.klass, "helper": HELPER}

    def write(self):
        with _guard_wait(self.q.root / QUEUE_GUARD):
            self.q.write(self.ticket())
        self.last_hb = time.monotonic()

    def heartbeat(self, reasons=None):
        changed = reasons is not None and reasons != self.reasons
        if reasons is not None:
            self.reasons = reasons
        missing = not self.q.path(self.key).exists()
        if missing:
            self.q.log(step="recreated", key=self.key, waiterPid=self.pid, queued=_fmt(self.queued))
        if changed or missing or time.monotonic() - self.last_hb >= HEARTBEAT_S:
            self.write()

    def turn(self, opts):
        """(ok, reasons): whether this waiter may take the machine slot now."""
        reasons = []
        pause = pause_reason(opts)
        if pause:
            reasons.append(pause)
        taken = []
        names = slots_of(self.klass)
        for name in names:                                  # only the slots this class needs
            sp = slot_path(self.q.root, name)
            raw, c = _read_slot(sp)
            if raw is not None and not _slot_stale(sp, c or {}):
                taken.append(describe_slot(sp, c or {}))
        # a small job needs any one small slot; every other class needs all of its slots
        busy = len(taken) == len(names) if self.klass == "small" else bool(taken)
        if busy:
            reasons += taken
        held = live_locks(self.q.root, exclude=self.lock, klass=self.klass)
        reasons += held
        m = time.monotonic()
        self.free_since = (self.free_since or m) if not (busy or held) else None
        self.q.scan_legacy()
        entries = self.q.entries()
        ahead = [e for e in entries if e["key"] != self.key and ((e.get("queuedEpoch") or 0), e["key"]) < (self.queued, self.key)]
        ahead = [e for e in ahead if conflicts(self.klass, ticket_class(e))]   # order is kept among those that wait for each other
        if self.klass != "exclusive" and any(ticket_class(e) == "exclusive" for e in ahead):
            rows = self.q.survey()
            ahead = [e for e in ahead if not (ticket_class(e) == "exclusive" and self.q.kept_by_other(e, self.klass, rows))]
        if self.take_first:
            self.jumped, ahead = ahead, []
        keep = []
        for e in ahead:
            if str(e.get("kind")).startswith("legacy") and self.free_since is not None \
                    and m - self.free_since > LEGACY_YIELD_S:
                if e["key"] not in self.skipped:
                    self.skipped.add(e["key"])
                    self.q.log(step="skipped_legacy", key=self.key, legacyKey=e["key"], legacyPid=e.get("waiterPid"),
                               legacyPurpose=e.get("purpose"), freeSlotS=round(m - self.free_since))
                continue
            keep.append(e)
        if keep:
            h = keep[0]
            reasons.append("queue: %d ahead; first is %s pid %s (%s), queued %s" % (
                len(keep), h.get("kind"), h.get("waiterPid"), h.get("purpose"), h.get("queued")))
        return not reasons, reasons

    def admit(self, token):
        self.state = "admitted"
        self.write()
        self.q.log(step="admitted", key=self.key, purpose=self.purpose, waiterPid=self.pid, queued=_fmt(self.queued),
                   takeFirst=self.take_first, jumped=[e["key"] for e in self.jumped] if self.take_first else [])

    def done(self, reason):
        self.state = "done"
        self.write()
        self.q.log(step="done", key=self.key, reason=reason, waiterPid=self.pid)

    def withdraw(self, reason):
        p = self.q.path(self.key)
        try:
            raw = read_shared(p)
            if json.loads(raw).get("waiterPid") == self.pid:
                self.q.unlink_if(p, raw)
        except (OSError, ValueError):
            pass
        self.q.log(step="withdrawn", key=self.key, reason=reason, waiterPid=self.pid)


# ------------------------------------------------------------------ instance leases --
#
# A Mod Organizer instance (its profiles, its virtual file system, the game it starts) has one user at a time. The
# game slot only orders game launches; it says nothing about which instance a launch uses, or about a Mod Organizer
# started for another program. A lease is one file per instance in the lock's home, taken by exclusive create like a
# slot. It has OWNERS (process ids with their start times) rather than one holder, because the thing that keeps an
# instance busy is the Mod Organizer and the game it started, which outlive the process that launched them: the
# launcher takes the lease, adds the Mod Organizer it started, and the lease stays live until every owner has gone.
# It is cooperative: it stops only a tool that asks. (Added 2026-12-04; verified against temporary folders and
# short-lived child processes, test_idle_lock.py `Leases`, and around one real Mod Organizer launch.
# Live racing launches and driver failure still need validation. See docs/SUPPORT.md.)
LEASE_DIR = "instances"
LEASE_PREFIX = "INSTANCE-"


def lease_path(instance, home=None):
    """The lease file of the instance folder `instance` (compared without case, as a full path)."""
    import hashlib
    key = hashlib.sha256(_norm(instance).encode("utf-8")).hexdigest()[:16]
    return Path(home or lock_home()) / LEASE_DIR / (LEASE_PREFIX + key + ".json")


def _lease_owner(pid):
    return {"pid": pid, "start": start_time(pid)}


def _live_owners(c):
    return [o for o in (c.get("owners") or []) if isinstance(o, dict) and alive_as(o.get("pid"), o.get("start"))]


def describe_lease(c):
    live = _live_owners(c)
    return "the instance %s is leased for %s (taken %s) by %s" % (
        c.get("instance"), c.get("purpose") or "a purpose not recorded", c.get("taken"),
        ", ".join("running pid %s" % o.get("pid") for o in live) or "no running process")


def _write_lease(path, content):
    tmp = path.with_name(path.name + ".%d.tmp" % os.getpid())
    tmp.write_text(json.dumps(content), encoding="utf-8")
    for _ in range(40):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:                             # a reader has it open for a moment
            time.sleep(0.05)
    tmp.unlink(missing_ok=True)
    return False


def take_lease(instance, purpose, pid=None, home=None):
    """Take the instance for `pid` (default this process). Returns (token, None) when the lease is now this owner's:
    newly taken, or already owned by `pid` (its token is returned, so a second launch by one driver is not refused).
    Returns (None, sentence) when another running process owns it, and then nothing is changed. A lease whose owners
    have all gone is reclaimed under a guard, as a stale slot is."""
    pid = os.getpid() if pid is None else pid
    path = lease_path(instance, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = {}
    for _ in range(3):
        try:
            fd = os.open(str(path), SLOT_FLAGS)
        except FileExistsError:
            raw, c = _read_slot(path)
            if raw is None:
                continue                                    # released between the create and the read
            live = _live_owners(c)
            if any(o.get("pid") == pid for o in live) and c.get("token"):
                return c["token"], None
            if live:
                return None, "refusing: " + describe_lease(c)
            try:
                fresh = not c.get("token") and time.time() - os.path.getmtime(path) <= SLOT_UNWRITTEN_S
            except OSError:
                fresh = False
            if fresh:
                return None, "refusing: the lease %s is being written by another process" % path
            with _guard(path) as got:
                if got:
                    raw2, c2 = _read_slot(path)
                    if raw2 == raw and not _live_owners(c2 or {}):
                        unlink_retry(path)
            continue
        token = uuid.uuid4().hex
        content = {"token": token, "instance": str(instance), "purpose": purpose, "owners": [_lease_owner(pid)],
                   "taken": now(), "takenEpoch": time.time(), "host": socket.gethostname(), "helper": HELPER}
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(content, fh)
        return token, None
    return None, "refusing: " + (describe_lease(c) if c else "the lease %s could not be taken" % path)


def lease_add_owner(instance, token, pid, home=None):
    """Add a running process (the Mod Organizer just started, the game) to a lease this caller holds. True when the
    lease names `token` and now lists `pid`; False when the lease is not this caller's or `pid` is not running."""
    path = lease_path(instance, home)
    if not path.exists():
        return False
    with _guard_wait(path):
        raw, c = _read_slot(path)
        if raw is None or (c or {}).get("token") != token or not alive(pid):
            return False
        owners = [o for o in (c.get("owners") or []) if isinstance(o, dict) and o.get("pid") != pid]
        c["owners"] = owners + [_lease_owner(pid)]
        return _write_lease(path, c)


def release_lease(instance, token, pid=None, home=None):
    """Give up `pid`'s (default this process's) share of a lease. Returns "released" when the file is gone because no
    other owner is running, "kept" when another owner still is (a Mod Organizer that has not exited: the lease ends
    with it), "not-ours" when the lease names another token, "absent" when there is none."""
    pid = os.getpid() if pid is None else pid
    path = lease_path(instance, home)
    if not path.exists():
        return "absent"
    with _guard_wait(path):
        raw, c = _read_slot(path)
        if raw is None:
            return "absent"
        if (c or {}).get("token") != token:
            return "not-ours"
        c["owners"] = [o for o in (c.get("owners") or []) if isinstance(o, dict) and o.get("pid") != pid]
        if _live_owners(c):
            return "kept" if _write_lease(path, c) else "not-ours"
        return "released" if unlink_retry(path) else "kept"


def drop_owner(pid=None, home=None):
    """Give up `pid`'s share of every lease it owns (a driver that tore its game down without knowing which instance
    it launched). Returns the instances whose lease was released or kept, as {"instance", "result"}."""
    pid = os.getpid() if pid is None else pid
    out = []
    for path in sorted((Path(home or lock_home()) / LEASE_DIR).glob(LEASE_PREFIX + "*.json")):
        raw, c = _read_slot(path)
        if raw is None or not any(isinstance(o, dict) and o.get("pid") == pid for o in (c or {}).get("owners") or []):
            continue
        out.append({"instance": c.get("instance"), "result": release_lease(c.get("instance"), c.get("token"), pid, home)})
    return out


def leases(home=None):
    """Every lease file, for `status`: {"instance", "purpose", "taken", "live", "owners": [{"pid", "running"}]}. A lease
    with no running owner is listed with live False; the next take reclaims it."""
    out = []
    for path in sorted((Path(home or lock_home()) / LEASE_DIR).glob(LEASE_PREFIX + "*.json")):
        raw, c = _read_slot(path)
        if raw is None:
            continue
        c = c or {}
        owners = [{"pid": o.get("pid"), "running": alive_as(o.get("pid"), o.get("start"))}
                  for o in (c.get("owners") or []) if isinstance(o, dict)]
        out.append({"instance": c.get("instance"), "purpose": c.get("purpose"), "taken": c.get("taken"),
                    "live": any(o["running"] for o in owners), "owners": owners, "file": str(path)})
    return out


def lease_main(a):
    """`lease status|take|add|release`: the command line a tool that is not Python uses."""
    if a.action == "status":
        rows = leases()
        if a.instance:
            want = _norm(a.instance)
            rows = [r for r in rows if r.get("instance") and _norm(r["instance"]) == want]
        print(json.dumps(rows, indent=1))
        return 0
    if not a.instance:
        print("refusing: lease %s needs --instance DIR (the folder of the Mod Organizer instance)." % a.action, flush=True)
        return 3
    if a.action == "take":
        if a.owner_pid is None or not a.purpose:
            print("refusing: lease take needs --purpose TEXT and --owner-pid PID: this command exits at once, so the "
                  "lease must name a process that lasts (the driver, or the Mod Organizer it started).", flush=True)
            return 3
        if not alive(a.owner_pid):
            print("refusing: --owner-pid %s is not a running process." % a.owner_pid, flush=True)
            return 3
        token, why = take_lease(a.instance, a.purpose, a.owner_pid)
        if why:
            print(why, flush=True)
            return 3
        print(json.dumps({"token": token, "instance": a.instance, "file": str(lease_path(a.instance))}))
        return 0
    if not a.token:
        print("refusing: lease %s needs --token (printed by lease take)." % a.action, flush=True)
        return 3
    if a.action == "add":
        ok = a.owner_pid is not None and lease_add_owner(a.instance, a.token, a.owner_pid)
        print(json.dumps({"added": bool(ok)}))
        return 0 if ok else 3
    result = release_lease(a.instance, a.token, a.owner_pid)
    print(json.dumps({"result": result}))
    return 0 if result in ("released", "kept", "absent") else 3


def _inherited(runs_root):
    """The slot name a parent hold's token is on (either slot), else None."""
    tok = os.environ.get(SLOT_ENV)
    if not tok:
        return None
    for name in (SLOT_NAME, GAME_SLOT_NAME) + small_slot_names():
        c = _read_slot(slot_path(runs_root, name))[1] or {}
        if c.get("token") == tok and alive(c.get("pid")):
            return name
    return None


def queue_status(opts):
    """Holder, queue (in admission order) and the other tickets, for `status`."""
    root = getattr(opts, "runs_root", None) or RUNS_ROOT
    q = Queue(root)
    q.scan_legacy(force=True)
    rows = q.survey()
    def holder_of(name):
        raw, c = _read_slot(slot_path(root, name))
        if raw is None:
            return None
        c = c or {}
        return {"pid": c.get("pid"), "running": alive(c.get("pid")), "lock": c.get("lock"), "purpose": c.get("purpose"),
                "taken": c.get("taken"), "lockExists": bool(c.get("lock")) and Path(c["lock"]).exists(),
                "class": c.get("class") or class_of_name(c.get("lock"))}
    holder, game_holder = holder_of(SLOT_NAME), holder_of(GAME_SLOT_NAME)
    small_holders = [dict(h, slot=n) for n in small_slot_names() for h in [holder_of(n)]
                     if h and h.get("class") != "exclusive"]      # an exclusive hold on every slot is `holder`
    t_now = time.time()

    def row(t, s):
        return {"state": "JUMPING" if s == "entry" and t.get("takeFirst") else s, "kind": t.get("kind"),
                "purpose": t.get("purpose"), "waiterPid": t.get("waiterPid"), "anchorPid": t.get("anchorPid"),
                "queued": t.get("queued"), "takeFirst": bool(t.get("takeFirst")), "lock": t.get("lock"),
                "heartbeatAgeS": round(t_now - (t.get("heartbeatEpoch") or t_now)), "reasons": t.get("reasons"),
                "key": t.get("key"), "class": ticket_class(t)}
    entries = sorted([t for t, s in rows if s == "entry"], key=lambda t: (t.get("queuedEpoch") or 0, t["key"]))
    queue = [dict(row(t, "entry"), position=i) for i, t in enumerate(entries, 1)]
    others = [row(t, s) for t, s in rows if s != "entry"]
    return {"paused": bool(pause_reason(opts)), "holder": holder, "gameHolder": game_holder,
            "smallHolders": small_holders, "smallSlots": SMALL_SLOTS, "queue": queue, "otherTickets": others}


def status_text(r):
    def holder_line(label, h):
        return label + ("none" if not h else "pid %s %s, %s, taken %s, lock %s" % (
            h["pid"], "running" if h["running"] else "NOT RUNNING", h["purpose"], h["taken"],
            "held" if h["lockExists"] else "not yet taken (waiting for idle)"))
    lines = ["idle: %s%s" % (r["idle"], "" if r["idle"] else " (" + "; ".join(r["reasons"]) + ")"),
             "checked as: %s (a game launch, heavy compute and small jobs do not wait for each other)"
             % (r.get("class") or "exclusive"),
             "paused: %s" % r["paused"],
             holder_line("holder: ", r.get("holder")),
             holder_line("game holder: ", r.get("gameHolder"))]
    smalls = r.get("smallHolders") or []
    lines.append("small holders (%d of %d)%s" % (len(smalls), r.get("smallSlots") or SMALL_SLOTS, ":" if smalls else ""))
    for h in smalls:
        lines.append(holder_line("  %s: " % h.get("slot"), h))
    lines.append("queue (%d):" % len(r["queue"]))
    for e in r["queue"]:
        lines.append("  %2d  %-8s queued %s  %-9s %-17s pid %-6s anchor %-6s %s" % (
            e["position"], e["state"] if e["state"] == "JUMPING" else "", e["queued"], e.get("class") or "", e["kind"],
            e["waiterPid"], e["anchorPid"], e["purpose"]))
        if e.get("reasons"):
            lines.append("      waiting: " + "; ".join(e["reasons"]))
    for e in r["otherTickets"]:
        lines.append("  --  %-8s %s pid %s %s" % (e["state"], e["kind"], e["waiterPid"], e["purpose"]))
    held = r.get("instanceLeases") or []
    lines.append("instance leases (%d)%s" % (len(held), ":" if held else ""))
    for e in held:
        lines.append("  %s  %s, %s, taken %s, owners %s" % (
            "live " if e["live"] else "STALE", e["instance"], e["purpose"], e["taken"],
            ", ".join("%s%s" % (o["pid"], "" if o["running"] else " (gone)") for o in e["owners"]) or "none"))
    return "\n".join(lines)


def job_env():
    """BUILD_ENV without the variables the caller already set."""
    return {k: v for k, v in BUILD_ENV.items() if k not in os.environ}


class JobAccounting:
    """The memory and CPU of a held job's whole tree, read exactly from a Job Object (Windows). The hold creates a job
    with no limits (no kill-on-close) and assigns ITSELF to it just before it launches the job; runlog's own
    kill-on-close job for the launched process then nests inside it, so every process of the tree is a member.
    PeakJobMemoryUsed is the peak committed (private) memory of all members together, the hold's own python included
    (about 15-25 MB); the CPU time is the members' user plus kernel time, ended processes included. A process cannot
    leave a job, so the hold stays in it until it exits; the job goes when the hold does."""

    def __init__(self):
        self.job, self.k = None, None

    @staticmethod
    def _api():
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.AssignProcessToJobObject.restype = wintypes.BOOL
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.QueryInformationJobObject.restype = wintypes.BOOL
        k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.c_void_p]
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.CloseHandle.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        return k

    @staticmethod
    def _structs():
        import ctypes

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                        ("SchedulingClass", ctypes.c_uint32)]

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount",
                                                        "OtherOperationCount", "ReadTransferCount",
                                                        "WriteTransferCount", "OtherTransferCount")]

        class EXTENDED(ctypes.Structure):                   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (class 9)
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        class ACCOUNTING(ctypes.Structure):                 # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION (class 1)
            _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                        ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                        ("TotalPageFaultCount", ctypes.c_uint32), ("TotalProcesses", ctypes.c_uint32),
                        ("ActiveProcesses", ctypes.c_uint32), ("TotalTerminatedProcesses", ctypes.c_uint32)]
        expected = (144, 48) if ctypes.sizeof(ctypes.c_void_p) == 8 else (112, 48)
        if (ctypes.sizeof(EXTENDED), ctypes.sizeof(ACCOUNTING)) != expected:
            raise OSError("the job-information structures have an unexpected size")
        return EXTENDED, ACCOUNTING

    @classmethod
    def available(cls):
        """None when a job object can be created and read here (checked before queueing), else why not. It does not
        assign this process: that cannot be undone, so it waits until the job is about to start."""
        if os.name != "nt":
            return "job accounting needs Windows job objects"
        try:
            k = cls._api()
            ext, _ = cls._structs()
            import ctypes
            job = k.CreateJobObjectW(None, None)
            if not job:
                return "CreateJobObject failed (Windows error %d)" % ctypes.get_last_error()
            try:
                info = ext()
                if not k.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), None):
                    return "QueryInformationJobObject failed (Windows error %d)" % ctypes.get_last_error()
            finally:
                k.CloseHandle(job)
        except (OSError, AttributeError) as e:
            return "the Windows job API was unavailable (%s)" % e
        return None

    def setup(self):
        """Create the job and put this process in it; None when done, else why not (nothing is left half set up)."""
        why = self.available()
        if why:
            return why
        import ctypes
        self.k = self._api()
        job = self.k.CreateJobObjectW(None, None)
        if not job:
            return "CreateJobObject failed (Windows error %d)" % ctypes.get_last_error()
        if not self.k.AssignProcessToJobObject(job, self.k.GetCurrentProcess()):
            err = ctypes.get_last_error()
            self.k.CloseHandle(job)
            return "this process could not join its own job object (Windows error %d)" % err
        self.job = job
        return None

    def read(self):
        """(peak job memory in bytes, CPU seconds), or raises OSError when unreadable."""
        import ctypes
        if not self.job:
            raise OSError("no job object")
        ext, acct = self._structs()
        e, a = ext(), acct()
        if not self.k.QueryInformationJobObject(self.job, 9, ctypes.byref(e), ctypes.sizeof(e), None) or \
                not self.k.QueryInformationJobObject(self.job, 1, ctypes.byref(a), ctypes.sizeof(a), None):
            raise OSError("QueryInformationJobObject failed (Windows error %d)" % ctypes.get_last_error())
        return int(e.PeakJobMemoryUsed), (a.TotalUserTime + a.TotalKernelTime) / 1e7

    def close(self):
        if self.job:
            with contextlib.suppress(OSError):
                self.k.CloseHandle(self.job)
            self.job = None


def mem_cap_observer(acct, cap_gb):
    """A runlog observer that stops the job's tree once the job object's peak memory reaches `cap_gb` (or once it can no
    longer be read: the cap would then not hold). Never raises."""
    cap = cap_gb * 2 ** 30

    def observe(event):
        try:
            peak, _ = acct.read()
            if peak >= cap:
                return {"stop": MEM_CAP_STOP, "message": "peak job memory %d MB reached the %g GB cap"
                        % (peak // 2 ** 20, cap_gb), "metrics": {"peakJobMemMB": round(peak / 2 ** 20, 1)}}
        except Exception as e:                              # unreadable: the small lane's cap no longer holds
            return {"stop": MEM_CAP_STOP + "-unreadable", "message": ("the job's memory could not be read: %s" % e)[:300],
                    "metrics": {}}
        return None
    return observe


def run_job(cmd, deadline_s, out_path=None, kept=None, observer=None):
    """Run CMD as a contained process tree stopped at the deadline (runlog Runner's monitored path: live echo, whole-tree
    wait). Returns (exit code, stopped). The job's stdout and stderr are kept at `out_path`; `kept` (a dict) gets "path"
    (where they are) and, when they could not be moved there, "note", and "stopReason" when an observer stopped it."""
    import runlog
    import tempfile
    tmp = tempfile.mkdtemp(prefix="idle-lock-job-")
    try:
        res = runlog.Runner("idle-lock-hold", out_dir=tmp, deadline=time.perf_counter() + deadline_s).run(
            [{"id": "held-job", "argv": list(cmd), "cwd": os.getcwd(), "env": job_env()}], echo=True,
            observer=observer or (lambda event: None))[0]
        if kept is not None and res.get("stopReason"):
            kept["stopReason"] = res.get("stopReason")
    finally:
        src = Path(tmp) / "held-job.txt"
        if src.exists():
            where, note = str(src), None
            if out_path:
                try:
                    shutil.move(str(src), str(out_path))
                    where = str(out_path)
                except OSError as e:
                    note = "could not move the job output beside the lock log: %s" % e
            if kept is not None:
                kept["path"] = where
                if note:
                    kept["note"] = note
        if not src.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return res.get("exitCode"), res.get("stopped")


def output_path(lock):
    lock = Path(lock)
    return lock.parent / ("%s%s-%s.txt" % (OUTPUT_PREFIX, lock.stem, time.strftime("%Y%m%d-%H%M%S")))


def _wsl_launchers():
    """WSL's launchers: a bare `bash` reaching one of these runs Linux bash, which cannot read Windows paths."""
    sysroot = os.environ.get("SystemRoot") or "C:\\Windows"
    out = {os.path.normcase(os.path.join(sysroot, d, "bash.exe")) for d in ("System32", "Sysnative")}
    if os.environ.get("LOCALAPPDATA"):
        out.add(os.path.normcase(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "WindowsApps", "bash.exe")))
    return out


def git_bash():
    """Git Bash's bash.exe: beside `git` on PATH, else in the default install folder; None when neither has it."""
    cands = []
    g = shutil.which("git")
    if g:
        d = Path(g).resolve().parent
        cands += [d.parent / "bin" / "bash.exe", d.parent.parent / "bin" / "bash.exe"]
    cands.append(Path(os.environ.get("ProgramFiles") or "C:\\Program Files") / "Git" / "bin" / "bash.exe")
    return next((str(c) for c in cands if c.is_file()), None)


def resolve_job(cmd):
    """(cmd, None) with a bare argv[0] that the Windows system folder would shadow replaced by its PATH location, or
    (None, refusal) when it is `bash` and still resolves to WSL's launcher. Anything else is returned unchanged."""
    if os.name != "nt" or not cmd or re.search(r"[\\/:]", cmd[0]):
        return cmd, None
    name = cmd[0]
    exe = name if name.lower().endswith(".exe") else name + ".exe"
    shadow = os.path.join(os.environ.get("SystemRoot") or "C:\\Windows", "System32", exe)
    if not os.path.isfile(shadow):
        return cmd, None
    found = shutil.which(name) or shadow                     # PATH has none: CreateProcess starts the shadow
    if Path(exe).stem.lower() == "bash" and os.path.normcase(os.path.abspath(found)) in _wsl_launchers():
        return None, ("refusing: `%s` resolves to WSL's bash (%s), which cannot run this machine's Windows paths; give "
                      "Git Bash's full path instead, e.g. %s" % (name, found, git_bash() or "the bash.exe in Git's bin folder"))
    return [found] + list(cmd[1:]), None


def job_script(cmd):
    """("bash" | "python", script path) when CMD runs a script file through bash/sh or python/py (the first argument
    after the interpreter's own options), else None (a `-c` string, `-m` module, `-` stdin, or another program)."""
    if not cmd:
        return None
    base = re.split(r"[\\/]", str(cmd[0]))[-1].lower()
    base = base[:-4] if base.endswith(".exe") else base
    if base in ("bash", "sh"):
        kind, takes_arg, stops = "bash", {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}, {"-c", "-s", "-"}
    elif re.fullmatch(r"python[0-9.]*w?|py", base):
        kind, takes_arg, stops = "python", {"-X", "-W", "--check-hash-based-pycs"}, {"-c", "-m", "-"}
    else:
        return None
    args, i = list(cmd[1:]), 0
    while i < len(args):
        a = args[i]
        if a in stops or (kind == "bash" and re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a)):
            return None
        if a in takes_arg:
            i += 2
            continue
        if a.startswith(("-", "+")) and a != "--":
            i += 1
            continue
        if a == "--":
            i += 1
            if i >= len(args):
                return None
            a = args[i]
        return kind, a
    return None


def script_refusal(cmd):
    """One sentence (with the checker's stderr) when CMD's script is missing or does not parse, else None. bash -n
    for a bash script, `ast` in a subprocess of the job's own python for a python one; at most SCRIPT_CHECK_S."""
    found = job_script(cmd)
    if not found:
        return None
    kind, script = found
    path = Path(script)
    if not path.is_file():
        # bash searches PATH for a bare script name; python does not
        if kind == "python" or re.search(r"[\\/]", script):
            return ("refusing: the job's %s script %s does not exist (from %s); fix the path, then queue again."
                    % (kind, script, os.getcwd()))
        return None
    checker = ([cmd[0], "-n", script] if kind == "bash" else
               [cmd[0], "-c", "import ast, sys; ast.parse(open(sys.argv[1], 'rb').read(), sys.argv[1])", script])
    try:
        r = subprocess.run(checker, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=SCRIPT_CHECK_S, cwd=os.getcwd())
    except subprocess.TimeoutExpired:
        return ("refusing: the syntax check of the job's %s script %s did not finish in %g s; check the script by hand, "
                "then queue again." % (kind, script, SCRIPT_CHECK_S))
    except OSError as e:
        return ("refusing: the syntax check of the job's %s script %s could not start (%s); check the interpreter path, "
                "then queue again." % (kind, script, e))
    if r.returncode != 0:
        err = " ".join((r.stderr or r.stdout or "").split())[:800]
        how = "bash -n" if kind == "bash" else "python's ast parse"
        return ("refusing: the job's %s script %s has a syntax error (%s exited %d: %s); fix it, then queue again."
                % (kind, script, how, r.returncode, err or "no message"))
    return None


def preflight_refusal(commands):
    """One sentence when a --preflight command fails, times out or cannot start, else None. Each is split like a
    Windows command line (double quotes group), resolved as the job is (`resolve_job`) and run at most PREFLIGHT_S."""
    for text in commands or []:
        argv = [a or b for a, b in _TOKEN.findall(text or "")]
        if not argv:
            return "refusing: a --preflight command is empty; give a command such as `test -f PATH`, then queue again."
        argv, why = resolve_job(argv)
        if why:
            return "refusing: the preflight `%s`: %s" % (text, why[len("refusing: "):] if why.startswith("refusing: ") else why)
        try:
            r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=PREFLIGHT_S, cwd=os.getcwd(), env=dict(os.environ, **job_env()))
        except subprocess.TimeoutExpired:
            return ("refusing: the preflight `%s` did not finish in %g s; fix what it checks (or the check), then queue "
                    "again." % (text, PREFLIGHT_S))
        except OSError as e:
            return "refusing: the preflight `%s` could not start (%s); fix the command, then queue again." % (text, e)
        if r.returncode != 0:
            err = " ".join((r.stderr or "").split())[:400]
            return ("refusing: the preflight `%s` exited %d%s; fix what it checks, then queue again."
                    % (text, r.returncode, (" (" + err + ")") if err else ""))
    return None


def queue_time_refusal(cmd, opts):
    """The queue-time check, before any ticket, slot or lock: the job's script parses, then every --preflight passes."""
    return script_refusal(cmd) or preflight_refusal(getattr(opts, "preflight", None))


def _take_machine(opts, lock, waiter, sleep, clock, budget):
    """Wait for this holder's turn (queue order, no pause, slot free, no other running lock), then take the machine slot;
    the default mode then waits for idle under it. --no-wait skips the idle wait; --take-first skips the queue order
    (and waits for idle after taking its lock, in `hold`). The turn wait is bounded by --slot-wait-min, the idle wait by
    --wait-timeout-min. Returns (mode, token, Waiter or None) or an exit code: 2 idle wait timed out, 3 turn not reached
    in --slot-wait-min, 0 release file appeared first, 130 signal."""
    runs_root = getattr(opts, "runs_root", None) or RUNS_ROOT
    slot_min = getattr(opts, "slot_wait_min", 240.0)
    slot_end = clock() + slot_min * 60
    release_file = getattr(opts, "release_file", None)
    need_idle = not opts.take_first and not opts.no_wait
    poll = getattr(opts, "turn_poll_s", None) or TURN_POLL_S
    stop = {}

    def on_signal(signum, _frame):
        stop["signal"] = signum
    old = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        klass = class_for(opts)
        inherited = _inherited(runs_root)
        if inherited:                                       # a hold inside a held job runs under its parent's admission
            mode, token = take_slot(runs_root, lock, opts.purpose, name=inherited)     # logs slot_inherited
            return mode, token, None
        me = Waiter(runs_root, "hold", opts.purpose, lock, take_first=opts.take_first, klass=klass).register()
        t_wait, last, last_log = clock(), None, None
        while True:
            ok, why = me.turn(opts)
            if ok:
                mode, token = take_slots(runs_root, lock, opts.purpose, klass)
                if mode == "taken":
                    me.admit(token)
                    if need_idle:
                        budget["end"] = clock() + opts.wait_timeout_min * 60
                        try:
                            idle = waiter(None)
                        except BaseException:
                            release_slots(runs_root, token, lock, "exception in the idle wait", klass)
                            me.withdraw("exception in the idle wait")
                            raise
                        if not idle:
                            release_slots(runs_root, token, lock, "wait-timeout", klass)
                            me.withdraw("wait-timeout")
                            return 2
                    return mode, token, me
                if mode == "nested":
                    return mode, token, me
                why = [token]
            me.heartbeat(why)
            info = "; ".join(why)
            if info != last or last_log is None or clock() - last_log >= 600:
                print("waiting for the machine slot since %s (up to %g min): %s" % (now(), slot_min, info), flush=True)
                log_line(lock, step="slot_wait", holder=info, waitedMinutes=round((clock() - t_wait) / 60, 2),
                         slotWaitMin=slot_min)
                last, last_log = info, clock()
            if stop:
                log_line(lock, step="slot_wait_ended", reason="signal %d" % stop["signal"])
                me.withdraw("signal")
                return 130
            if release_file and Path(release_file).exists():
                log_line(lock, step="slot_wait_ended", reason="release-file")
                me.withdraw("release-file")
                return 0
            if clock() + poll > slot_end:
                print("refusing: %s; still not this holder's turn after the %g min slot wait" % (info, slot_min), flush=True)
                log_line(lock, step="slot_wait_ended", reason="slot-wait-timeout", holder=info)
                me.withdraw("slot-wait-timeout")
                return 3
            sleep(poll)
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def hold(opts, cmd, waiter=None, runner=None, sleep=time.sleep, clock=time.monotonic):
    t_hold = clock()                                        # the "taken" line says how long the slot and idle waits took
    budget = {"end": t_hold + opts.wait_timeout_min * 60}
    klass = class_for(opts)
    resolve_defaults(opts)
    waiter = waiter or (lambda own: wait_idle(_with_own(opts, own, klass), max(0.0, (budget["end"] - clock()) / 60)))
    lock = Path(opts.lock)
    runs_root = getattr(opts, "runs_root", None) or RUNS_ROOT
    for f in (opts.release_file, opts.ready_file):
        if f and Path(f).exists():
            print("refusing: %s exists from an earlier hold; remove it, then start again." % f, flush=True)
            return 3
    why = settings_refusal() or root_refusal(opts) or class_refusal(opts) or small_refusal(opts, cmd)
    if why:
        print(why, flush=True)
        return 3
    if cmd:
        cmd, why = resolve_job(cmd)
        if why:
            print(why, flush=True)
            return 3
    if klass == "small":
        why = JobAccounting.available()
        if why:
            print("refusing: the small lane cannot cap memory here (%s); queue the job as heavy, under a HEAVY-LOCK "
                  "name." % why, flush=True)
            return 3
    why = queue_time_refusal(cmd, opts)
    if why:
        print(why, flush=True)
        with contextlib.suppress(OSError):              # the lock's folder may be missing: the sentence is printed
            log_line(lock, step="preflight_refused", why=why, job=list(cmd or []),
                     preflight=list(getattr(opts, "preflight", None) or []))
        return 3
    floors = disk_floors(opts)
    short = disk_short(disk_readings(floors))
    if short:
        print("refusing: %s; free space there (or lower --min-disk), then start again." % "; ".join(short), flush=True)
        return 3
    kept, job_obs = {}, {}
    runner = runner or (lambda c, s: run_job(c, s, out_path=output_path(lock), kept=kept, observer=job_obs.get("fn")))
    got = _take_machine(opts, lock, waiter, sleep, clock, budget)
    if isinstance(got, int):
        return got
    slot_mode, token, me = got
    old_env = os.environ.get(SLOT_ENV)
    old_file = os.environ.get(SLOT_FILE_ENV)

    slot_names = held_slot_names(runs_root, token, klass) if slot_mode == "taken" else ()

    def give_slot_back(reason, ran=True):
        if slot_mode == "taken":
            for name in slot_names:
                release_slot(runs_root, token, lock, reason, name=name)
        if me is not None:
            me.done(reason) if ran else me.withdraw(reason)
        for k, v in ((SLOT_ENV, old_env), (SLOT_FILE_ENV, old_file)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    at_take = disk_readings(floors)
    short = disk_short(at_take)
    if short:
        print("refusing: %s at the take, after queueing; free space there, then start again." % "; ".join(short),
              flush=True)
        log_line(lock, step="disk_refused", disk=at_take)
        give_slot_back("disk below floor", ran=False)
        return 3
    try:
        refusal = take(lock, opts.purpose, opts.max_min, klass, **({"jobEnv": job_env()} if cmd else {}),
                       **({"disk": at_take} if floors else {}), waitedSeconds=round(clock() - t_hold, 1))
    except BaseException:
        give_slot_back("exception taking the lock", ran=False)
        raise
    if refusal:
        print(refusal, flush=True)
        give_slot_back("lock refused", ran=False)
        return 3
    write_lockref(runs_root, lock)                          # a check finds this lock wherever its file lives
    os.environ[SLOT_ENV] = token                           # a hold inside this job inherits the slot
    if klass == "small":                                    # and a tool inside it sees the admitting hold
        slot_file = slot_names[0] if slot_names else (_inherited(runs_root) or small_slot_names()[0])
    else:
        slot_file = slots_of(klass)[0]
    os.environ[SLOT_FILE_ENV] = str(slot_path(runs_root, slot_file))
    t0 = clock()
    state = {"done": False, "ran": True}

    def on_signal(signum, _frame):
        if not state["done"]:
            state["done"] = True
            release(lock, "signal %d" % signum)
            drop_lockref(runs_root, lock)
            give_slot_back("signal %d" % signum)
        os._exit(130)
    old = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
    reason, extra, code = "exception", {}, 1
    # Accounting (small and heavy only; game and exclusive holds are left as they were): null until read.
    measured = klass in ("heavy", "small")
    acct = None
    if measured:
        extra.update(peakJobMemMB=None, cpuSeconds=None,
                     peakWhy="this hold ran no command, so there was no job to measure" if not cmd else
                     "the job never started")
        if klass == "small":
            extra["capReached"] = False
    watch = DiskWatch(lock, floors, DISK_WATCH_S) if floors else None
    if watch:
        watch.start()
    try:
        budget["end"] = clock() + opts.wait_timeout_min * 60    # the idle wait's budget starts once held
        if opts.take_first and not opts.no_wait and not waiter(lock):
            reason, code = "wait-timeout", 2
            return code
        if opts.ready_file:
            Path(opts.ready_file).write_text(json.dumps({"t": now(), "lock": str(lock)}), encoding="utf-8")
        left = opts.max_min * 60 - (clock() - t0)
        if cmd:
            if measured:
                acct = JobAccounting()
                why = acct.setup()
                if why:
                    acct = None
                    extra["peakWhy"] = "job accounting could not be set up: %s" % why
                    if klass == "small":
                        print("refusing: the small lane cannot cap this job's memory here (%s); queue it as heavy, "
                              "under a HEAVY-LOCK name." % why, flush=True)
                        reason, code, state["ran"] = "accounting-unavailable", 3, False
                        return code
                elif klass == "small":
                    job_obs["fn"] = mem_cap_observer(acct, opts.mem_cap_gb)
            rc, stopped = runner(cmd, max(left, 0.0))
            stop_reason = kept.get("stopReason")
            if stopped == "deadline":
                reason, code = "max-exceeded", 124
            elif stopped == "observer" and stop_reason in (MEM_CAP_STOP, MEM_CAP_STOP + "-unreadable"):
                reason, code = stop_reason, EXIT_MEM_CAP
                if stop_reason == MEM_CAP_STOP:
                    extra["capReached"] = True
                    try:
                        peak_gb = "%.2f GB" % (acct.read()[0] / 2 ** 30)
                    except OSError:
                        peak_gb = "unreadable"
                    print("stopped: this job reached the small lane's %g GB memory cap (peak %s); queue it again as "
                          "heavy, under a HEAVY-LOCK name." % (opts.mem_cap_gb, peak_gb), flush=True)
                else:
                    print("stopped: the small lane could no longer read this job's memory, so its cap did not hold; "
                          "queue it again as heavy, under a HEAVY-LOCK name.", flush=True)
            elif stopped:
                reason, code = "job-stopped " + str(stopped), 1
            else:
                reason, code = ("job-ended" if rc == 0 else "job-failed"), (rc if isinstance(rc, int) else 1)
            extra.update({"exitCode": rc, "stopped": stopped})
        else:
            while True:
                if opts.release_file and Path(opts.release_file).exists():
                    reason, code = "release-file", 0
                    break
                if clock() - t0 >= opts.max_min * 60:
                    reason, code = "max-exceeded", 124
                    break
                sleep(min(5.0, max(0.05, opts.max_min * 60 - (clock() - t0))))
        return code
    finally:
        if watch:
            watch.stop()
            if watch.low:
                extra["diskLowSeen"] = dict(watch.low)
        if acct is not None:
            try:
                peak, cpu = acct.read()
                extra.update(peakJobMemMB=round(peak / 2 ** 20, 1), cpuSeconds=round(cpu, 2))
                extra.pop("peakWhy", None)
            except OSError as e:
                extra["peakWhy"] = "the job object could not be read at the end: %s" % e
            acct.close()
        if not state["done"]:
            state["done"] = True
            extra.update({k2: kept[k1] for k1, k2 in (("path", "jobOutput"), ("note", "jobOutputNote")) if kept.get(k1)})
            release(lock, reason, heldMinutes=round((clock() - t0) / 60, 2), **extra)
            drop_lockref(runs_root, lock)
            give_slot_back(reason, ran=state["ran"])
        for s, h in old.items():
            signal.signal(s, h)


def _with_own(opts, own, klass=None):
    o = argparse.Namespace(**vars(opts))
    o.own_lock = str(own) if own else opts.own_lock
    if klass:
        o.klass = klass
    return o


def parser():
    ap = argparse.ArgumentParser(description="idle check and lock holder for heavy work (see the module docstring)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "wait", "hold"):
        s = sub.add_parser(name)
        s.add_argument("--min-free-gb", type=float, default=None,
                       help="free physical memory (RAM) floor in GB; memory, not disk (for disk use --min-disk); "
                            "default 16, or 8 for a small job")
        s.add_argument("--min-disk", type=disk_floor, action="append", default=[], metavar="VOLUME=GIB",
                       help="disk floor, repeatable: free disk space on VOLUME (a drive such as X: or a path on it) must "
                            "be at least GIB GiB, e.g. --min-disk X:=22; an unreadable volume never passes")
        s.add_argument("--max-cpu", type=float)
        s.add_argument("--exempt", action="append", default=list(DEFAULT_EXEMPT))
        s.add_argument("--runs-root", default=str(RUNS_ROOT))
        s.add_argument("--own-lock")
        s.add_argument("--class", dest="klass", choices=CLASSES,
                       help="what this use of the machine is: `heavy` (builds, probes, tests), `game` (a game launch) "
                            "and `small` (a job under the small lane's caps) do not wait for each other; `exclusive` "
                            "(performance benchmarking, anything timed) waits for all and holds up all. Default: `game` "
                            "when the lock's file name starts with GAME-LOCK, `small` when it starts with SMALL-LOCK "
                            "(small is stated by the name only), else `heavy`; a bare status or wait counts everything")
        s.add_argument("--checks", type=int, default=None, help="consecutive idle checks (default 3, or 1 for small)")
        s.add_argument("--ok-interval-s", type=float, default=20.0)
        s.add_argument("--busy-interval-s", type=float, default=60.0)
        s.add_argument("--pause-file", help="default: PAUSE-MACHINE beside the runs root")
        if name == "status":
            s.add_argument("--text", action="store_true", help="a table for a person instead of JSON")
        if name == "wait":
            s.add_argument("--timeout-min", type=float, required=True)
        if name == "hold":
            s.add_argument("--lock", required=True)
            s.add_argument("--purpose", required=True)
            s.add_argument("--max-min", type=float, required=True, help="release (and stop the job) after this")
            s.add_argument("--wait-timeout-min", type=float, required=True)
            s.add_argument("--slot-wait-min", type=float, default=240.0,
                           help="how long to wait for this holder's turn at the machine slot (separate from the idle wait)")
            s.add_argument("--turn-poll-s", type=float, default=TURN_POLL_S, help=argparse.SUPPRESS)
            s.add_argument("--take-first", action="store_true",
                           help="jump the queue: take the slot and lock when free, then wait for idle under them")
            s.add_argument("--no-wait", action="store_true",
                           help="no idle wait (still waits for its turn in the queue, up to --slot-wait-min)")
            s.add_argument("--ready-file", help="written once idle and the lock is held")
            s.add_argument("--release-file", help="without CMD: hold until this file exists")
            s.add_argument("--mem-cap-gb", type=float, default=None,
                           help="small jobs only: stop the job's whole tree once its peak memory reaches this many GB "
                                "(default 6, at most 8)")
            s.add_argument("--preflight", action="append", default=[], metavar="CMD",
                           help="repeatable: a command run at queue time (e.g. \"test -f PATH\"); a non-zero exit or "
                                "60 s without finishing refuses the hold before it queues")
            s.add_argument("job", nargs=argparse.REMAINDER, help="-- CMD ARGS...")
    ls = sub.add_parser("lease", help="who has a Mod Organizer instance: status, take, add (an owner), release")
    ls.add_argument("action", choices=("status", "take", "add", "release"))
    ls.add_argument("--instance", help="the folder of the Mod Organizer instance")
    ls.add_argument("--purpose")
    ls.add_argument("--owner-pid", type=int, help="take/add: a running process the lease lasts as long as; release: "
                                                  "the owner to drop (default: this command's own process)")
    ls.add_argument("--token", help="add/release: the token `lease take` printed")
    return ap


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):                 # an echoed character the console cannot show is replaced
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="replace")
    a = parser().parse_args(argv)
    if a.cmd == "lease":
        return lease_main(a)
    resolve_defaults(a)
    with contextlib.suppress(OSError):                      # the shared root is made on first use
        Path(a.runs_root).mkdir(parents=True, exist_ok=True)
    if a.cmd == "status":
        r = check(a)
        r.update(queue_status(a))
        r["instanceLeases"] = leases()
        print(status_text(r) if a.text else json.dumps(r, indent=1))
        return 0 if r["idle"] else 1
    if a.cmd == "wait":
        return 0 if wait_idle(a, a.timeout_min) else 2
    job = a.job[1:] if a.job[:1] == ["--"] else a.job
    return hold(a, job)


if __name__ == "__main__":
    sys.exit(main())
