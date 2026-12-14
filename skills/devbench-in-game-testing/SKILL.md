---
name: devbench-in-game-testing
description: "Drive a RUNNING Skyrim from outside the game through DevBench, an SKSE plugin that hosts a localhost MCP + REST server — run console commands and actually capture their output, replay timed scenario scripts that wait on real game events instead of guessed sleeps, call Papyrus functions, inspect live refs/quests/player/cell state, drive the camera, and record/replay player trajectories. Use when a test needs the game running and the question is \"what does the engine actually do\" rather than \"what do the records say\": measuring runtime actor positions, forcing a quest or scene, confirming a scene fires, watching for an event over hours of game time, or automating any in-game check that would otherwise mean a human waiting at the keyboard. Also use when a console batch (`bat`) file has failed to produce output or carry state. Load BEFORE writing any `bat` file for a measurement — bat files silently drop stateful console selection, and DevBench's captured console is the fix."
---

# DevBench In Game Testing

## Overview

Drive a running Skyrim through DevBench using `scripts/dbharness.py`, in the `scripts` folder
beside this file. Load `skyrim-autopilot`
for launch/profile/teardown work and `devbench-screenshots` before camera or capture work; the
three skills are installed together and link to each other's references.
Machine settings and the optional integrations are in [configuration](references/configuration.md).
Sessions on one machine take turns through [the machine lock](references/machine-lock.md)
(`scripts/idle_lock.py`): run a launch under a `GAME-LOCK` hold and a test run under a `SMALL-LOCK`
or `HEAVY-LOCK` one.
Use the installed `/api/tools` schema and the linked API reference for call shapes. The skill was
last checked in depth against DevBench 1.36.0 on SkyrimSE 1.7.104 (2026-11-13); 1.39.0 passed the
smoke on 2026-11-23. Its new
`actor` node and run-in-place calls and per-frame node recording are untested; see the
[API reference](references/api.md#tools-added-in-1341390). A reply's `warnings` array
names any request key that version does not accept, and `blockedBy` names a menu that blocks play.
Never call `game setAlwaysActive false` on a minimized or background window: the game pauses and cannot
be set back remotely ([finding](references/protocol-findings.md#version-adoption-devbench-1320--1360-2026-11-13)).

The derivation of these protocols is in [protocol findings](references/protocol-findings.md).
**Before modifying or working around a protocol, search that reference first**, then read its
relevant evidence and limitations. Routine use needs only the operational guidance below and
the reference for the operation being performed; do not preload the entire history.

## Workflow

### Define what the measurement can establish

Use the `visual-test-designer` skill when designing image-based measurements or investigating
pixel-comparison failures. It covers nuisance motion, UI exclusions, masks and control design;
the lifecycle and capture procedures below still govern execution. It is a separate skill, not
part of this collection; without it, write the contract below yourself.

Before a new measurement campaign, write a short contract in the run's existing plan:

- Quantity and scope: what is observed, on which object/shape/pixels, in which world/camera state.
- Proposed conclusion, and an alternative explanation that could produce the same observation.
- A positive control and a negative control that distinguish those explanations.
- Acceptance and refusal conditions, reference identities, repeats, and the authorized run budget.

For a two-factor image experiment, collect the full combinations needed to separate the factors.
Reference validity and contribution must be checked at the scope of each reported result.
Whole-object visibility does not establish that a culled rear shape had otherwise-visible pixels.
Aggregate counts and overlapping crops do not independently identify each shape's contribution.
Keep unknown/partial states representable; a binary scorer cannot settle a partial observation.
Keep thresholds in the experiment, with their justification, rather than hard-coding them in a skill.
A pixel comparison defaults to a flat backdrop behind the subject where the cell allows it
(`devbench-screenshots`, camera and capture, "Flat backdrop").

### Prepare and establish readiness

1. Inspect current process and profile state; load the project policy and budget. Use
   `popup_preflight` / `vanity_preflight` before launch. Apply `quiet_popups` / `quiet_vanity`
   only within existing authorization; the consent and INI mechanics are in
   [harness operations](references/harness-operations.md).
2. Use the shared harness for REST, port discovery, setup, mutations and failure markers.
   Confirm the intended executable, VR mode and PID. A responding HTTP endpoint establishes
   connectivity; `dataLoaded` establishes a lifecycle milestone. Neither proves the world is ready.
3. Separately establish a successful required main-thread operation, a loaded player/cell where
   needed, advancing frames/clock during sampling, and a usable visual baseline. Preserve a
   `CALL-FAILED` response as a failure; a partial health result is not "healthy throughout."
4. Start a fresh game from the main menu unless saved state is the subject. Never use `loadLast`
   to cure a main-menu query failure. Prove the running load order and intended mutation with
   `assert_arm` and a world-state postcondition, not just profile files.
5. Protect the player body with `protect_body(log)` unless combat/damage/detection is the test;
   record exceptions. Death or an unintended save load invalidates the fresh-game arm.

### Execute a bounded run

Use [harness operations](references/harness-operations.md) and the shared
`scripts/sessionguard.py` for configurable deadlines, attempt limits, explicit evidence refusal
and cleanup-step isolation. The experiment supplies the allowance; a new client does not reset it.
The harness logs its own waits through its [run log](references/run-logging-adapter.md) unless
that is turned off. Keep a driver's own run logging in the entry point and write raw observations
before scoring.
Apply retry limits to the same concrete unmet task, as described in
[attempt accounting](references/harness-operations.md#attempt-accounting). Unrelated startup,
camera and capture failures do not share a total launch cap unless the user explicitly requests one.

- Use one owner for launch, recording and teardown. Set up and measure in the same managed run.
- Reserve cleanup time within a monotonic deadline. Bound each blocking call; a Python deadline
  cannot interrupt a blocked external call. Report actual overruns and incomplete cleanup.
- Verify every setup mutation. An unloaded actor, failed placement, paused world, missing frame,
  failed mark or invalid reference refuses the dependent measurement with a reason.
- Clear permitted modals and prove the clock advances immediately before an arm. During an arm,
  detect a pause rather than silently clearing it and mixing states into one measurement.
- Inspect actual outcomes during long runs. Stop a block producing no valid measurements under
  its declared stop rule; do not spend its remaining nominal allowance on new recovery recipes.
- Retain raw frames/state and explicit failures. Re-score uniformly offline after a verified
  scorer correction; do not change thresholds during the run to obtain the expected answer.

### Write an unattended driver

Read [writing an unattended driver](references/unattended-driver.md) before writing any script
that launches the game and runs a whole schedule with nobody watching. The rules that cost the
most when skipped:

- **Inherit from a driver that has completed against the real game**; write only what is new for
  the station. Never stand in for the harness with your own model of it — `papyrus()` returns the
  response envelope and `ret()` the value, `shot()` fails until a shot directory is configured,
  and none of that shows up against a fake written from assumptions.
- **The first launch of a new driver is a smoke** exercising every moving part once. Expect
  guards to refuse; diagnose each refusal from the run's own artifacts before changing a guard.
- **The clock is a harness dependency.** `unpause()` and `assert_running()` prove liveness by
  watching it, so slow it for a still sky; never stop it.
- **Freeze regions, thresholds and the scorer, with digests, before scored frames exist**, and
  prove the instance restored after every launch, failed ones included.
- **Launch with `db.launch()`, never your own `Start-Process` or `os.startfile`.** A Claude Code
  shell runs in a job object that forbids breakaway, and MO2 spawns the game with
  `CREATE_BREAKAWAY_FROM_JOB`, so a launch that inherits the job ends on MO2's "Cannot launch
  program" dialog with `ERROR_ACCESS_DENIED`. `launch()` starts MO2 through WMI, outside the job,
  and refuses if the new process is still in one. Older drivers that set
  `db.launch = WL.launch_outside_job` still work and no longer need to.

### Record and inspect evidence

Read the project's existing video policy; confirmed preferences do not need reconfirmation.
When game footage is required, use `video_start(..., allow_display=False)` and require `mode=game`.
Recording/capture failure stops dependent measurements. An explicitly authorized alternative
capture method must be labelled and verified against actual content; it is never a silent fallback.

Keep the tested area in view, re-drive a free camera when needed, and use first person when the
camera mode is itself part of the test. Suppress vanity before filming from the player camera.
Open the baseline and evidence supporting new engine claims. Inspect representative transitions
in the actual recording and verify marks against the file before delivering a clip. Source size,
brightness, a decoding success or a returned capture mode alone does not establish usable footage.
Keep native screenshots and their sidecars; do not read their built-in `passed` as a verdict.
Supply the test's true-scale schematic and a verified clip per condition where recorded.

### Diagnose every failed trial from its pictures

A trial that fails, refuses or times out is not scored as noise until its frames have been read.
For each failure, open:
- the station's start and target stills;
- the still taken at the stop point (unattended driver, rule 11);
- the recording around the stop.

Write one line per failure in the run's result: what the frames show at the start, along the route
and at the stop, in the scene's own words — a ledge, a hole in the walkable mesh, a slope, an
obstacle, another actor, the actor's pose. A failure the frames do not explain is reported as
**UNDIAGNOSED**, with what was checked; never as run-to-run spread.

A failure that recurs at the same start or target across arms, **the control arm included**, is a
station defect until shown otherwise. Investigate it before running more arms. High and top-down
views flatten height; read at least one view taken at the subject's height before concluding that
nothing at the start explains a failure.

Why: on 2026-11-21 the Moon and Star north start failed about half its N→S walks in every arm,
vanilla included, across two lab campaigns. Each time the failures were filed as spread, while
every launch's stills showed the walker at the foot of a rock slab. The marker sat on the edge of a
hole in the walkable mesh, 87 u below the slab top. Started 40 u further in, the same walk arrived 3
of 3. The operator spotted the
ledge from a top-down still; the runs' own confirm pauses had only asked whether the walker was
clothed.

### Choose domain-specific calls

| Task | Read before using or changing it |
|---|---|
| Endpoints, scenario response shapes, console, inspect, events, extensions | [API reference](references/api.md); installed `/api/tools` wins on schema |
| Actor placement, walking, packages, dialogue or time skips | [domain protocols](references/domain-protocols.md) |
| Profile preflight, OBS lifecycle, capture ownership and cleanup | [harness operations](references/harness-operations.md) |
| Comparing frame rate, frame time or GPU cost between runs | the `skyrim-benchmarking` skill |
| Reconsidering a procedure or diagnosing its failure | [protocol findings](references/protocol-findings.md) first |

Pass every Papyrus argument. Since DevBench 1.25 an omitted argument without a known default makes
the call a 400 that is **not run**, and a known default can differ from the old neutral padding
(`PlaceAtMe` count 1, `MoveTo` matching rotation); a driver written for 1.22 or older that omits one
fails until it passes the argument explicitly.
Verify Papyrus signatures through current source, or a Papyrus reference skill such as
houseCARL's `papyrus-reference` when one is installed. Avoid speculative live
`papyrus describe`: it has crashed both at the main menu and in a loaded game. An empty or failed
describe cannot prove a function absent; inherited functions require their declaring script.
Prefer structured `inspect` over console text and stateless `<formid>.command` over selection.
Missing markers, missing keys or an empty unexpected parse are missing evidence, not negative results.
Validate the declared return contract: a successful void Papyrus call has `returned:null`.
Use `require_papyrus_call(..., returns_void=True)` for verified void signatures and check the
world-state postcondition separately; see [Papyrus responses](references/api.md#papyrus--call-into-the-vm).

## Verification

Before relying on a scorer or orchestration change, run the real implementation offline with
known-ground-truth inputs or hardware boundaries stubbed. Include healthy counterexamples and
confounds that could otherwise pass. Assert numerical relationships, required fields, refusal
reasons, and absence of a score on refusal. Show that removing the guard or corrupting its reason
makes the relevant assertion fail; protect and verify source restoration for mutation checks.
Stub the transport boundary with representative actual payloads so production response parsing
and guards execute. A fake `baseline()` that only appends its name tests sequencing, not its
Papyrus, camera or capture contracts; include successful void/false/zero replies and malformed ones.
Run these checks once after the final relevant change; another review is not a reason to repeat them.

Live harness validation is separate from offline tests. `selftest.py --offline-only` uses no game;
live game checks require `--game-pid PID` for an independently approved game. Add
`--teardown` only if authorized to quit it. For a new installation, the
[one-launch example](references/unattended-driver.md#one-launch-example) exercises
selection, binding, positive control, clock checks and cleanup. Its validation is offline. A fake passing suite
does not prove capture, readiness or an engine hypothesis. Reproduce suspected DevBench defects
on an authorized minimal profile before assigning cause; until then, leave attribution unresolved.

## Notes

Record successful procedures as well as failures. When a previously working recording path fails,
compare the earlier evidence, configuration and current environment before redesigning it.
DevBench is a localhost development interface with console-level power; keep it local.

For OBS window acquisition and the required smoke review, follow
[OBS game acquisition](references/obs-acquisition.md). Search the project's protocol-history
index before changing that procedure; a successful source-size check is not inspected footage.
