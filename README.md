# Piranha's DevBench Companion

Third-party AI skills and automation helpers for Skyrim testing with DevBench and Mod Organizer 2.

**Status: live-validated on one configuration.** The skills and their harness are here and install without a houseCARL or SkyWright checkout. Their offline tests pass from a standalone copy. On 2026-12-04 this repository's harness launched, drove, recorded and restored a game on one configuration: Skyrim Special Edition 1.7.104, DevBench 1.36.0, Mod Organizer 2.5.2 and OBS 32.1.1 on Windows 11. The instance lease and default run logging were added later that day and have had one live launch, not a full rerun. Other game builds, Skyrim VR and other OBS versions are unverified. See [docs/SUPPORT.md](docs/SUPPORT.md) for what was verified on which versions, and [docs/FOLLOW-UP.md](docs/FOLLOW-UP.md) for the work still owed.

## Getting started

- **Install:** [docs/INSTALL.md](docs/INSTALL.md). As a Claude Code plugin loaded in place (`claude --plugin-dir <this repository>`), or copied into a skills folder (`python tools/install.py --dest <skills folder>`).
- **Check:** `python tools/run_offline_tests.py` needs no game and takes about 12 minutes, nearly all of it the machine lock's queue tests.
- **Configure:** [configuration](skills/devbench-in-game-testing/references/configuration.md). Nothing is needed to import the harness; recording needs a machine file kept outside the repository.
- **Requires:** Windows, Python 3, and for live use Skyrim Special Edition with SKSE, Mod Organizer 2 and [DevBench](https://github.com/alandtse/devbench); OBS Studio and ffmpeg for recording.

| Skill | Use it for |
| --- | --- |
| [`devbench-in-game-testing`](skills/devbench-in-game-testing/SKILL.md) | Driving a running game through DevBench, bounded measurement runs, OBS recording. Holds the Python harness (`scripts/dbharness.py`) and its tests. |
| [`devbench-screenshots`](skills/devbench-screenshots/SKILL.md) | Camera control, capture, and reading what a frame can establish. |
| [`skyrim-autopilot`](skills/skyrim-autopilot/SKILL.md) | MO2 profile changes, launch, readiness, teardown and restoration. |
| [`skyrim-benchmarking`](skills/skyrim-benchmarking/SKILL.md) | Comparing frame rate, frame time and GPU or CPU cost between runs, flat or VR: what to hold fixed, measure and verify. |

Installing a skill selects no game instance and authorizes no launch. Where each part came from is in [NOTICE.md](NOTICE.md) and [docs/MIGRATION-INVENTORY.md](docs/MIGRATION-INVENTORY.md).

## Purpose

This is Piranha's collection of workflows and supporting code for using DevBench. DevBench itself is a separate project and runtime dependency. The Companion complements it with reusable instructions, automation, evidence capture, and test-session management.

The intended users are AI-assisted modders and tool developers who need to operate a running Skyrim and collect useful evidence. The collection should work without a houseCARL fork or a SkyWright checkout. Optional integrations can use those tools when a particular test needs them.

## Intended scope

- Launch Skyrim through MO2 using an explicitly configured game and profile, identify the processes started for the session, and establish readiness.
- Drive DevBench for console output, runtime inspection, game state changes, and measurements through the supported interfaces.
- Manage temporary test configurations, save/load or fresh-game setup, teardown, and verified restoration.
- Control cameras, capture screenshots, and record video with OBS and supporting tools when required.
- Provide reusable measurement helpers, diagnostics, evidence records, and handling for failed or interrupted trials.
- Maintain operating knowledge and tests for supported DevBench, MO2, game-runtime, and capture-tool versions.
- Keep sessions on one machine from colliding: a machine lock that makes game launches, heavy jobs and small jobs take turns, and a lease that gives a Mod Organizer instance one user at a time.
- Record what was run: a run log of the harness's waits and of every job the lock holds.
- Package reusable AI skills, their reference material, configuration examples, and supporting scripts.

Runtime testing can concern dialogue, combat, animations, scripts, performance, actors, or world changes. Spatial testing is one consumer of the collection.

## Project boundaries

| Project | Responsibility |
| --- | --- |
| DevBench | The underlying runtime tools and interfaces used to inspect and control the game. |
| Piranha's DevBench Companion | How to launch, drive, observe, record, and restore a reproducible test session. |
| [SkyWright](https://github.com/Piranha91/SkyWright) | Spatial test questions, domain-specific scenarios, assertions, analysis, and conclusions about world/cell compatibility. |
| [SkySteward](https://github.com/Piranha91/SkySteward) | General mod research, patch discovery, author advice, instance-tracking procedures, and deciding when runtime evidence is useful. |
| [Upstream houseCARL](https://github.com/Avick3110/houseCARL) | Record and asset inspection and supported patch authoring when a test calls for those capabilities. |
| A user's Skyrim instance or test lab | Machine configuration, installed mods, saves, local policies, permissions, and the evidence and decisions produced for that instance. |

The Companion owns how a measurement is executed. The caller or specialist owns what it is intended to establish. For example, moving an actor and recording its positions is a reusable operation; deciding whether those observations prove a spatial patch restored a route belongs to the spatial test's owner.

MO2 operations needed to launch and restore test sessions belong here. General mod identity, installation tracking, and advisory workflows belong in SkySteward. Shared readers should have one reusable owner.

## Initial migration sources

The existing collection includes these skills and their supporting resources:

- `devbench-in-game-testing`: the DevBench harness, runtime operations, measurement helpers, and OBS recording support.
- `devbench-screenshots`: camera and capture workflows and interpretation of the capture/readback contract.
- `skyrim-autopilot`: MO2 configuration changes, launch, readiness, teardown, and restoration.

OBS support lives in the in-game-testing skill and its harness; it is not a separate skill.

Since 2026-12-04 the collection also owns the machine lock (`idle_lock.py`) and a run log (`runlog.py`), both beside the harness: this project is what launches and manages runs, so it holds the tool that orders them and the record of them. The run log is on by default and can be turned off or replaced. It is this project's own copy with its own store; SkyWright keeps its own run log for its own tools. Where each came from is in [docs/MIGRATION-INVENTORY.md](docs/MIGRATION-INVENTORY.md).

The collection installs independently. The earlier package's requirement to unpack into a houseCARL checkout is gone. What was reconciled, and against which source revisions, is recorded in [docs/MIGRATION-INVENTORY.md](docs/MIGRATION-INVENTORY.md).

## Integration and execution principles

- Keep DevBench, Skyrim/SKSE, and MO2 as explicit external dependencies. Declare additional dependencies by feature, such as OBS and ffmpeg for recording.
- Keep machine paths, credentials, port settings, and capture configuration in user-owned configuration, with portable examples in the repository.
- Preserve useful diagnostics, explicit failures, session ownership, and cleanup/restoration behavior.
- A successful helper call is not, by itself, proof that the intended game state or observation was obtained.
- Distinguish offline tests, live smoke tests, and domain-specific experiments. Document what was actually measured and on which game/runtime versions.
- Let the operator or calling workflow select the instance and permitted actions. Installing a skill is not authorization to alter a production profile or take over a running game.
- Keep optional logging and integrations usable without a fork-specific executable, private directory layout, or unpublished sibling checkout.

## Initial migration milestones

1. **Done (2026-12-03).** Compare the packaged skills with their current sources and identify the required scripts, references, examples, tests, and dependencies.
2. **Done (2026-12-03).** Transfer the reusable collection with source provenance and attribution. Replace checkout-specific paths and private project references with supported configuration and public documentation.
3. **Done (2026-12-03).** Establish a standalone installation route and run the offline tests from a standalone copy with houseCARL and SkyWright unavailable.
4. **Open.** Live operation was validated on one configuration on 2026-12-04 ([docs/SUPPORT.md](docs/SUPPORT.md)). Consumers are moving over, the machine lock and run log brought in on 2026-12-04 have not yet replaced the copies in use, and the source copies are not yet retired. The steps are in [docs/FOLLOW-UP.md](docs/FOLLOW-UP.md).

Specialist tests and their interpretations remain with the project that owns the question. Personal instance policies and actual run evidence remain outside this public source tree.

## License

GPL-3.0-only; see [LICENSE](LICENSE). Attribution, provenance and the third-party projects this collection drives are in [NOTICE.md](NOTICE.md). Migrated material must retain its applicable copyright and attribution notices.
