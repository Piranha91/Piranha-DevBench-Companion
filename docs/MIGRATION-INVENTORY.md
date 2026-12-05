# Migration inventory

**Class:** RECORD of the initial migration, 2026-12-03, and of the second one, 2026-12-04 (the machine
lock and the run log; its own section below). It says where each component came from, what it
depends on, what tests cover it, where it is now, and what its consumers still have to change. The
consumer and retirement work is listed step by step in [FOLLOW-UP.md](FOLLOW-UP.md).

## Sources

| Source | Revision | Role in this migration |
|---|---|---|
| houseCARL development fork, the author's working branch | `08464a27` (2026-11-27), clean working tree | **The source of record.** Everything migrated was exported from this commit |
| Packaged archive `houseCARL-devbench-mo2-skills.zip`, built 2026-11-27 | SHA-256 `d6b1622e…96b4c` | Inventory and comparison point only |
| SkyWright, branch `main` | `6ed70ff1` (2026-12-02) | Read to find the current consumers |
| Upstream houseCARL | not used | The migrated material was never upstream |

**Package compared with the source.** Byte-for-byte the archive's three skills equal `08464a27` apart
from line endings and five sentences the packaging step added to mark `shotplan.py` as an unreleased
SkyWright tool. The archive also added `scripts/runlog.py`, `standards/HOUSECARL_RUN_EVENTS.md`, a
`harness/harness.example.json` and a README telling the reader to unpack into a houseCARL checkout.
Nothing in the archive is newer than the source, so the source was migrated and the archive's
additions were handled one by one below.

**Claims from the packaging session that no longer hold.** That session (2026-11-27 to 2026-11-29)
predates SkyWright's decoupling. Checked against current code:

| Claim then | Now |
|---|---|
| SkyWright imports `dbharness` from a pinned houseCARL copy | No. `integration/housecarl/switchflip.py` takes the harness as an explicit `--dbharness FILE`, refuses without it, and hashes the bytes it executes. A houseCARL copy still sits untracked under SkyWright's `external/` at an older commit (`0ddd0592`), but no code reads the skills from it |
| The harness's logger belongs in a houseCARL checkout | SkyWright keeps its own `scripts/runlog.py`; the fork keeps its own. Neither is needed here |
| Keep reading the old `HOUSECARL_*` names as fallbacks | Not done: an old name is reported, not read. See *Decisions* |
| Move the files with their git history | Not done: the migration is a plain export so that this repository's history can start uncommitted, as instructed. Provenance is this table |

## Components

Paths in the *Source* column are under `.claude/skills/` in the fork. *Last change* is the last source
commit that touched the component.

| Component | Source | Last change | Destination | Depends on | Tests | Changed in transfer |
|---|---|---|---|---|---|---|
| In-game skill text | `devbench-in-game-testing/SKILL.md` | `de767811` 2026-11-25 | `skills/devbench-in-game-testing/SKILL.md` | The other two skills; optionally `visual-test-designer` and a Papyrus reference (neither migrated) | — | 6 wording edits: private labels, a lab detail, pointers to the new references |
| In-game references | `devbench-in-game-testing/references/` (6 files) | `de767811` | same folder under `skills/` | DevBench's own documentation | `selftest.py` reads one table row of `unattended-driver.md` | 6 wording edits: settings names, a private run folder, a private claim label, the planner note |
| **New** configuration reference | — | — | `skills/devbench-in-game-testing/references/configuration.md` | — | `test_standalone_config.py` | New. Replaces the archive README's configuration notes |
| **New** adapter reference | — | — | `skills/devbench-in-game-testing/references/run-logging-adapter.md` | — | `test_standalone_config.py` | New. Replaces `HOUSECARL_RUN_EVENTS.md` for this harness's needs |
| Harness | `…/scripts/dbharness.py` | `de767811` | `skills/devbench-in-game-testing/scripts/dbharness.py` | Python standard library; at run time DevBench, MO2, Windows; for recording OBS and ffmpeg | every `test_*.py`, `selftest.py` | Logger lookup replaced by an explicit adapter; three settings renamed; `runlog_status()`, `renamed_settings()` added; two docstrings corrected |
| Session guard | `…/scripts/sessionguard.py` | `d2105551` 2026-09-09 | same name under `skills/` | Standard library | `test_sessionguard.py` | None |
| Self-test | `…/scripts/selftest.py` | `de767811` | same name under `skills/` | `dbharness.py`; live modes need a game or OBS | `test_selftest_accounting.py` | Logger lookup removed (uses the harness's); a skipped check is no longer also counted as a pass |
| Existing unit tests | `…/scripts/test_*.py` (7 files) | `fb0fe83f` 2026-11-21 | same names under `skills/` | `dbharness.py`, `sessionguard.py` | themselves | One process marker renamed so two copies of the test cannot stop each other's process |
| **New** unit tests | — | — | `test_standalone_config.py`, `test_consumer_surface.py`, `test_selftest_accounting.py` | — | themselves; each was shown to fail on the wrong behaviour | New |
| **New** consumer list | — | — | `skills/devbench-in-game-testing/scripts/consumer_surface.json` | — | `test_consumer_surface.py` | New |
| Screenshot skill | `devbench-screenshots/` (SKILL.md, 2 references, `evals/eval_set.json`) | `08464a27` 2026-11-27 | `skills/devbench-screenshots/` | In-game skill; optionally SkyWright's `shotplan.py` and `visual-test-designer` | none (`eval_set.json` has never been run) | 11 wording edits: planner notes, two private run folders, an instance name, an attribution |
| Autopilot skill | `skyrim-autopilot/` (SKILL.md, 2 references) | `fb0fe83f` 2026-11-21 | `skills/skyrim-autopilot/` | In-game skill and its harness | harness tests (`test_mo2_busy`, `test_launch_outside_job`, selftest profile checks) | 3 wording edits |
| Configuration example | archive `harness/harness.example.json` | archive only | `skills/devbench-in-game-testing/examples/harness-config.example.json` | — | — | Portable values; a canvas and an encoder that work without one machine's GPU |
| **New** example adapter | — | — | `skills/devbench-in-game-testing/examples/runlog_adapter_example.py` | Standard library | `test_standalone_config.py` | New, about 60 lines |

## Second migration, 2026-12-04: the machine lock and the run log

The operator decided on 2026-12-04 that this project owns the machine lock and the run log, because it
is what launches and manages runs. This reverses two rows of the first migration ("the machine lock
tool" and `scripts/runlog.py` under *Not migrated, on purpose*, both removed from that table) and
decision 1 below. Everything in this section is in `skills/devbench-in-game-testing/scripts/`.

| Component | Source | Source state | Destination | Depends on | Tests |
|---|---|---|---|---|---|
| Lock tool | The author's private tool folder beside the fork: `idle_lock.py`, about 2,000 lines, never tracked anywhere | SHA-256 `02f75227…` as copied | `idle_lock.py` | Standard library; `runlog.py` beside it to run a held job; Windows for the process snapshot, job objects and process start times | `test_idle_lock.py` |
| Lock tool tests | The same folder: `test_idle_lock.py`, about 2,100 lines | as copied | `test_idle_lock.py` | The tool; starts `python` and `bash` children | themselves, with sabotage arms |
| Run log | SkyWright `scripts/runlog.py`, about 1,800 lines | SkyWright commit `0b92a843` (2026-12-02); SHA-256 `f71db673…` | `runlog.py` | Standard library; Windows job objects for the process-tree runner | `test_runlog.py`, `test_runlog_store.py` |
| Run log tests | SkyWright `scripts/test_runlog.py`, `scripts/test_runlog_store.py`, and the helper `scripts/heldprocess.py` | same commit | `test_runlog.py`, `test_runlog_store.py`, `heldprocess.py` | The run log; start `python` children | themselves |

**What each needed from outside itself, and what replaced it.**

| Need | Was | Now |
|---|---|---|
| Lock tool: which programs are heavy work | A probe list and a "`<word>probe`" rule imported from a SkyWright file, found through a variable or a sibling checkout | `heavy_programs` patterns in the lock's own `settings.json`; none by default |
| Lock tool: which programs a game launch waits for | The same imported list | Built in (`GAME_NAMES`): the game, its loaders, Mod Organizer, OBS. This is this project's own domain |
| Lock tool: executables that never count | Two machine paths in the source | `exempt` in `settings.json` |
| Lock tool: where the slots and queue are | A `runs` folder beside the tool, so a copy elsewhere would have queued alone | One per-user folder, not configurable |
| Lock tool: which lock files a check sees | Only those one or two folders under that `runs` folder | Those, and any lock a hold left a reference to |
| Lock tool: the job runner | `runlog` from the fork's `scripts` folder | `runlog.py` beside it |
| Run log: store and setting names | SkyWright's per-user store; `SKYWRIGHT_RUNLOG_DIR`, `SKYWRIGHT_DATA_DIR`, `SKYWRIGHT_SESSION_ID` | `%LOCALAPPDATA%\dbharness\runs`; `DBH_RUNLOG_DIR`, `DBH_DATA_DIR`, `DBH_SESSION_ID` |
| Run log: what bounds the store | A C# library in SkyWright, run when a C# tool finishes | `upkeep()` in the file itself, new here |
| Run log: refusals guarding two other projects' stores, and notices about their old setting names | Present | Removed: they have no meaning here |
| Run log: an estimator | None in the Python file; it named a C# one | None; `estimate()` says so |

**The two run-log copies compared** (fork `scripts/runlog.py`, last change `f1e17c33`, 2026-11-05,
against SkyWright's, 396 lines added and 90 removed going from the first to the second). SkyWright's
has and the fork's lacks: the 16 KiB history line cap with its two cuts, a history append that waits
for the lock and is never made without it, a windowless start for child programs, and in the
process-tree runner a held handle per job member so that "the tree has ended" is read from the
processes themselves. The fork's has and SkyWright's lacks: an `estimate()` that shells out to the
fork's own C# command-line tool (`cli_path`). SkyWright's copy was taken because it is the newer and
the stricter one, and its missing piece needs an executable this collection does not ship.

**Not brought in.** SkyWright's C# run-log library, its estimator and its record-contract tests; the
fork's `housecarl-runlog`, `RunLog.psm1`, its run-events standard and its coverage manifest. Each stays
with its project. SkyWright keeps its own run log for its probes and its application, which must run
without this repository, so the copy here diverges from now on by design.

**Callers of the lock tool found on the author's machine** (files that name it, tracked or not; they
were counted by name and not read, so mentions and invocations are not separated): about 106 in the
fork's working tree, nearly all private notes, handoffs and one-off tools; 28 in SkyWright, 13 of them
tracked (three C# launcher files, two documents, two integration scripts, tests and fixtures); 6 in
a third project plus a copy of its in-game bench; 1 in a fourth; and the author's global
instructions. None calls this repository's copy yet: see the cutover steps in
[FOLLOW-UP.md](FOLLOW-UP.md).

SkyWright's tracked files were then read (2026-12-04). None names the old tool's path. Its launcher and
its evaluation pipeline take the hold command as a configured prefix
(`python idle_lock.py hold --lock … --purpose … --max-min … --wait-timeout-min … --min-free-gb …
--min-disk …`), write and read `idle_lock.log` beside a lock (the `step` of each line, the release
line), read the two variables a held job is given, and expect exit 3 for a refusal. One test looks
for the tool in a private folder beside a sibling checkout and skips when it is not there. Those
parts of the tool are listed in `consumer_surface.json` so that a change to them fails a test here.
The other projects' callers were not read.

## Not migrated, on purpose

| Item | Where it is | Why |
|---|---|---|
| `standards/HOUSECARL_RUN_EVENTS.md` | fork, last change `48b72f92` | The contract of the fork's logging platform and of `housecarl-runlog.exe`, which this collection does not ship |
| `scripts/RunLog.psm1`, `housecarl-runlog`, the run-coverage manifest, the tool index | fork | Fork CI and logging machinery |
| Archive `README.md` | archive | Its install step is "unzip into a houseCARL checkout", the dependency this migration removes |
| `shotplan.py` and its build layout | SkyWright | A spatial planning tool; SkyWright's. The skills name it as optional |
| `visual-test-designer`, `papyrus-reference` skills | fork and upstream houseCARL | Outside the three skills in scope. Named as optional |
| Follower kit (console batch files for walking a navmesh), `harness.local.json` | the author's private working folder | Private or unreferenced by the skills |
| Run folders, recordings, session logs | private | Evidence stays outside the public tree |

## Decisions made in this migration

1. **Run logging is an explicit, optional adapter.** `DBH_RUNLOG_PY` names a Python file with a `Run`
   class. Nothing else is searched: the old lookup walked four folders up to `scripts/runlog.py`, which
   in any other install lands in an unrelated folder. `runlog_status()` says whether logging is on and
   why not. *(Changed 2026-12-04: the harness now loads the `runlog.py` beside it by default;
   `DBH_RUNLOG_PY` replaces it or turns it off. Still nothing else is searched.)*
2. **Old setting names are reported, not read.** `HOUSECARL_HARNESS_CONFIG`, `HOUSECARL_RUNLOG_PY` and
   `HOUSECARL_OBS_VERBOSE` became `DBH_CONFIG`, `DBH_RUNLOG_PY` and `DBH_OBS_VERBOSE`. A machine that
   still sets only an old name gets one sentence saying so (`renamed_settings()`, and inside
   `video_start()`'s missing-policy refusal). This is the rule SkyWright already applies to its own
   renamed settings. Settings that were never fork-specific keep their names: `DEVBENCH_*`,
   `DBH_OBS_EXE`, `DBH_FFMPEG`.
3. **Names consumers call are pinned.** `consumer_surface.json` lists the 29 harness names SkyWright's
   live check calls, seven of them underscore-prefixed. A test fails if one disappears.
4. **Private references became words.** A finding keeps what was measured, when and on which versions;
   it no longer cites a private run folder, a private question number or an instance name.

## Defects found in the source while migrating

| Defect | Handling |
|---|---|
| `selftest.py`: a check that skipped itself was also counted as a pass. With a Mod Organizer open, a 40-check offline run printed "45 checks: 40 pass, 5 skip" | Fixed here; known-answer test added. **Still present in the fork's copy** |
| `dbharness.configure` documented a `DEVBENCH_SHOT_DIR` environment fallback that no code reads (since the first commit) | Docstring corrected here; behaviour unchanged. **Still present in the fork's copy** |
| `dbharness.launch` started the shortcut while another Mod Organizer was running. MO2 2.5.2 hands the shortcut to that process, which starts the game from its own instance; the caller saw only "exited at once" (found 2026-12-04 from MO2's source while preparing live validation; not provoked) | `launch()` now refuses before creating anything; two tests added. **Still present in the fork's copy** |

## Consumers found

| Consumer | How it uses this material today | Change needed |
|---|---|---|
| SkyWright `integration/housecarl/switchflip.py` | Loads a harness file given as `--dbharness`; calls 29 of its names; relies on the harness reading the machine's video policy | Pass this repository's `dbharness.py`; set `DBH_CONFIG`. See FOLLOW-UP |
| SkyWright `integration/housecarl/evalreel.py` | Reads `DBH_FFMPEG` itself; restates the harness's ffmpeg search order | None: the name is unchanged |
| SkyWright `world-edit-compatibility` and `evaluation-reporting` skills | Tell the reader the "calling DevBench skill" supplies the harness file | Name this collection as where that skill comes from |
| SkyWright `_geometry-harness/viewprobe/README.md` | Two links into `.claude/skills/devbench-screenshots/…`, a path that does not exist in SkyWright | Point at this repository |
| SkyWright `src/SkyWright.Guards/ToolIndexRule.cs` | Lists `.claude/skills/devbench-in-game-testing/scripts` as a default tool-index root | Remove the root, or confirm it is inert |
| SkyWright `_geometry-harness/renamed_environment.py` and its C# twin | Map `SKYWRIGHT_HARNESS_CONFIG` to the old `HOUSECARL_HARNESS_CONFIG` | Decide whether SkyWright still owns a harness-config setting at all; see FOLLOW-UP |
| houseCARL fork: `standards/housecarl-run-coverage.json`, `standards/HOUSECARL_TOOLS.md`, `src/housecarl-generator/ToolIndex.cs` and `ToolIndexProbe.cs`, `plugin/codex/housecarl/SKILL.md`, `plugin/CHANGELOG.md`, `UPSTREAMING.md` | Register, index, guard or point at the three skills in place | Source retirement; see FOLLOW-UP |
| The author's machine | `HOUSECARL_HARNESS_CONFIG` set; private instructions tell sessions to load the three skills from the fork | Set `DBH_CONFIG`; repoint the instructions; see FOLLOW-UP |
