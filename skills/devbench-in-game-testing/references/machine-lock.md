# The machine lock

**Class:** LIVING reference. `scripts/idle_lock.py` makes sessions on one machine take turns: one game
launch at a time, one heavy job at a time, two small jobs beside them, and one user of a Mod Organizer
instance at a time. The file's own docstring is the full rule book; this page is what a session needs
before its first launch or test run. When this page and the code disagree, the code is right.

It is cooperative. It orders the sessions that call it and stops nothing that does not.

## When to use it

| You are about to | Do this |
|---|---|
| Launch the game, start Mod Organizer, or start OBS for a recording | Run the driver under `hold` with a lock named `GAME-LOCK-<what>` |
| Run a build, a test suite, self-tests, or a scan that only reads | `hold` with `SMALL-LOCK-<what>` if it fits the small lane's caps, else `HEAVY-LOCK-<what>` |
| Take a timing or a memory peak that other work would spoil | `hold --class exclusive`. Nothing else: it waits for every lane and every lane waits behind it |
| See who holds what | `status --text` |

Name a lock for what the job is. A test run is small or heavy even inside a game-testing task.

```
python idle_lock.py hold --lock <folder>/GAME-LOCK-validate --purpose "validation launch" ^
    --max-min 30 --wait-timeout-min 60 --min-free-gb 8 -- python my_driver.py
```

`hold` waits for its turn, waits for the machine to be idle for its lane, runs the command, and releases
on every exit path it can. The job's output is echoed and kept beside the lock as
`held-job-<lock name>-<stamp>.txt`; every take and release is a JSON line in `idle_lock.log` there. Run
`hold` from a folder where those two files may be written, such as the run's own folder.

## The lanes

| Lane | Named by | Waits for | Limits |
|---|---|---|---|
| game | a lock file name starting `GAME-LOCK` | another game hold; a running game, loader, Mod Organizer or OBS | free memory floor (`--min-free-gb`, default 16) |
| heavy | any other lock name | another heavy hold; a running heavy program of this machine | the same floor |
| small | a lock file name starting `SMALL-LOCK` | a free small slot (two); never heavy or game work | at most 15 minutes (`--max-min`); memory cap `--mem-cap-gb`, default 6, at most 8; floor default 8 |
| exclusive | `--class exclusive` | everything | none of its own |

A small job that reaches its memory cap is stopped and `hold` exits 125: queue it again as heavy. A
small or heavy job's release line records `peakJobMemMB` and `cpuSeconds`; read them before deciding
which lane a job belongs in. Do not add a wait on a condition the job does not physically need: free
memory, free disk (`--min-disk X:=22`) and one game at a time are real limits; "something else is
running" is not.

Before it queues, `hold` checks that a script the job runs exists and parses, and runs each
`--preflight "CMD"`. A mistyped path fails at once and not after an hour in the queue.

Exit codes: 0 the job exited 0; 2 the idle wait timed out; 3 refused (class, caps, the queue-time
check, disk, unusable settings); 124 stopped at `--max-min`; 125 a small job stopped at its memory
cap; otherwise the job's own code.

## Where its state is

Everything shared is in one per-user folder, `%LOCALAPPDATA%\dbharness\machine-lock`:

| Path | What |
|---|---|
| `runs\` | the slot files (`HEAVY-SLOT`, `GAME-SLOT`, `SMALL-SLOT-n`), the queue tickets and their log, and a reference to each held lock |
| `PAUSE-MACHINE` | create this file to stop anything new from starting; a running job is not stopped |
| `settings.json` | this machine's heavy programs and exempt executables, below |
| `instances\` | the instance leases |

The folder is not a setting. Two copies of the tool that disagreed about it would each queue alone, so
every copy on the machine uses the same one. The lock file itself may be anywhere.

### settings.json

Optional. Without it no program counts as heavy and no executable is exempt.

```json
{
  "heavy_programs": ["\\w+probe", "conflictdiff"],
  "exempt": ["D:\\Tools\\MO2\\ModOrganizer.exe"]
}
```

`heavy_programs` are regular expressions, matched whole and without case against a running
executable's name (without `.exe`) or a `dotnet` host's program (without `.dll`). A process whose
command line merely names one (a `tail`, a shell) is noted and not counted. `exempt` lists executable
paths that never count, such as a Mod Organizer that serves no instance under test. A file that cannot
be parsed is a wait reason for every check and refuses every hold: a machine whose heavy programs are
unknown is not known to be idle.

## Instance leases

The game slot orders launches. It does not say which Mod Organizer instance a launch uses, and it does
not cover a Mod Organizer started to run some other program. A lease does: one per instance, held by
the processes that use the instance.

`dbharness.launch()` takes the lease itself when its shortcut starts a Mod Organizer, adds that Mod
Organizer as an owner, and `teardown()` gives up the driver's share. The lease ends when the last
owner has exited, so a driver that crashes does not strand the instance. A second driver's `launch()`
on the same instance refuses with the owner's purpose and process id.

A tool that is not the harness asks on the command line:

```
python idle_lock.py lease take --instance "<instance folder>" --purpose "what for" --owner-pid <pid>
python idle_lock.py lease add --instance "<instance folder>" --token <token> --owner-pid <pid>
python idle_lock.py lease release --instance "<instance folder>" --token <token> --owner-pid <pid>
python idle_lock.py lease status
```

`take` exits at once, so it must name a process that lasts: the driver, or the Mod Organizer it
started. Exit 3 with one sentence means another running process has the instance.

The 2026-12-04 live check observed one real Mod Organizer lease, refusal of a second
command-line take, and release after exit. On 2026-12-14 a second process called
`select_profile` without a target during a running game. The lease guard refused
before profile validation or writing. The first driver retained its lease through
selection restoration and then released it. Two real racing launches and a driver
dying while Mod Organizer runs still need live checks. See `docs/SUPPORT.md`.

`select_profile`, `set_arm`, `restore_plugins`, `restore_loadorder`, `quiet_popups` and
`quiet_vanity` use the same lease
during each edit when the bundled lock tool is available. Hold `lease_instance(instance)`
before the initial snapshot to cover gaps between calls. Release this outer lease with
`release_instance(lease)` after restoring the instance. Keep selection, launch and
teardown in one driver. Check `instanceLease` and handle a failed launch in cleanup.
A program that bypasses the lease can still interfere.

## A held job can tell

A job started by `hold` has `IDLE_LOCK_SLOT` (a token) and `IDLE_LOCK_SLOT_FILE` (the slot file's
path) in its environment. It was admitted when that file exists, names that token, and its `pid` is
running. A `hold` started inside a held job inherits the slot and does not queue again.

## Stale locks

A lock whose holder is no longer running is reported as `STALE` by every check and is never removed
by the tool: the holder's child, a game for instance, can outlive it. Check that nothing it started
is running, then delete the lock file by hand. A stale slot or lease is different: the tool reclaims
those itself, because they name processes it can test.
