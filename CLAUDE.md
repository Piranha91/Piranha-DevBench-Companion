# Piranha's DevBench Companion

Third-party AI skills and a Python harness for operating a running Skyrim through DevBench and Mod Organizer 2. Scope and project boundaries are in [README.md](README.md); read it before changing what the project owns. This file is for whoever is changing the repository.

## Layout

| Path | What |
|---|---|
| `skills/devbench-in-game-testing/` | The in-game skill, its references, and `scripts/`: `dbharness.py` (DevBench client, MO2 launch and teardown, profile helpers, OBS recording), `idle_lock.py` (the machine lock and instance leases), `runlog.py` (the run log and the job runner the lock uses), `sessionguard.py`, `selftest.py`, `test_*.py` |
| `skills/devbench-screenshots/` | Camera and capture skill |
| `skills/skyrim-autopilot/` | MO2 profile changes, launch, readiness, teardown, restoration |
| `skills/skyrim-benchmarking/` | Performance comparison method, flat and VR; no code of its own |
| `.claude-plugin/plugin.json` | Claude Code plugin manifest; the skills load from `skills/` |
| `tools/` | Repository tooling: the offline test runner and the installer |
| `docs/` | Installation, configuration, support matrix, migration inventory, follow-up work |

## Rules

1. **Standalone.** Nothing here may need a houseCARL, SkyWright or SkySteward checkout, a private directory, or an unpublished file. An optional integration is opt-in through documented configuration and must degrade to a stated no-op or a plain refusal.
2. **No personal material in tracked files.** No machine paths, instance or profile names, credentials, ports chosen for one machine, or run evidence. Personal configuration goes in a `*.local.json` outside the tree (see [configuration](skills/devbench-in-game-testing/references/configuration.md)); private notes go in `_claude/` or `CLAUDE.local.md`, both ignored. A finding states what was measured, on which versions, in words; it does not cite a private folder.
3. **The harness is one stdlib-only file family.** No third-party Python packages. Setup mutations raise `HarnessError` when a postcondition fails; measurement reads return an explicit failure marker. Nothing is added to `dbharness.py` without a postcondition and a dated note of what it was verified against.
4. **Offline tests and live validation are different claims.** `python tools/run_offline_tests.py` needs no game and is what "tests pass" means here. Anything about a running game, MO2, or OBS is a live claim: say which DevBench, game edition and runtime version it was measured on, or say it is unverified. Keep [docs/SUPPORT.md](docs/SUPPORT.md) current.
5. **Installing or editing a skill authorizes nothing.** Do not launch Skyrim, start MO2, change a profile, or take over a running game unless the operator has selected the instance and allowed the action in the current task.
6. **Boundaries.** This repository owns how a session is launched, driven, observed, recorded and restored. Spatial scenarios and their interpretation belong to SkyWright; mod research and installation tracking belong to SkySteward. A helper that decides what a measurement means for one of those domains does not belong here.
7. **Names other projects call are a contract.** `skills/devbench-in-game-testing/scripts/consumer_surface.json` lists the harness names known consumers use, private ones included, and the lock tool's commands, options, file names and exit codes; `test_consumer_surface.py` fails when one disappears. Rename through that list, not around it.8. **Search a skill's `references/protocol-findings.md` before changing a protocol.** The procedures encode failures that were already paid for.
9. **One queue per machine.** The lock tool's shared folder is fixed per user and is not a setting. Do not add a way to move it: two copies that disagreed would each queue alone. Its tests use `IDLE_LOCK_PRIVATE_HOME` and `IDLE_LOCK_PRIVATE_ROOT`, which nothing else may set.

## Test

```
python tools/run_offline_tests.py
```

Runs every `test_*.py` and `selftest.py --offline-only` from a scratch working directory with the harness's environment settings cleared. `--forbid-path DIR` (repeatable) fails the run if the Python process opens anything under `DIR`; use it to show independence from another checkout. Windows is the supported platform; see [docs/SUPPORT.md](docs/SUPPORT.md).

## Commits

One change per commit, plain imperative subject of at most 72 characters, detail in the body. Commit only when asked.
