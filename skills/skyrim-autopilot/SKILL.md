---
name: skyrim-autopilot
description: "Run Skyrim play-tests autonomously end to end — launch the game through Mod Organizer 2, wait for it to be ready, change profile/plugin state safely, drive a fresh cell load, take measurements, and shut the game down cleanly — without a human at the keyboard. Use when a test needs the game actually running and repeated across arms or conditions: A/B-ing a plugin on and off, sampling actor or world state across a day cycle, reproducing an in-game symptom, or any check that would otherwise mean someone sitting there waiting. Covers the harness around the game (MO2 state, launching, readiness, teardown, save-vs-fresh-load semantics, console batch-file limits); the in-game API itself is the `devbench-in-game-testing` skill, which this one assumes. Load before launching Skyrim programmatically or editing an MO2 profile from outside MO2 — both have silent failure modes that corrupt a run without erroring."
---

# Skyrim Autopilot

## Overview

Operate an authorized Skyrim test from profile preparation through verified cleanup. Use
`devbench-in-game-testing` for measurements and `devbench-screenshots` for visual evidence; the
harness this skill calls is that skill's `scripts/dbharness.py`, so install the three together.

The derivation of these protocols is in [protocol findings](references/protocol-findings.md).
**Search that reference before changing a protocol**, including launch, focus or cleanup
workarounds. Read [profile and process operations](references/profile-and-process.md) for
the relevant file formats and helper calls, rather than loading historical investigations routinely.

## Workflow

### Prepare the run

Read the task's authority, current budget and required evidence. Record attempts by concrete
unmet outcome, following DevBench's [attempt accounting](../devbench-in-game-testing/references/harness-operations.md#attempt-accounting).
Different startup, camera and capture tasks have separate retry counts; a new client or method
does not reset the same task's count. Keep total launches as resource history, enforcing a total
ceiling only when explicitly requested. Announce a launch; a watched one (below) takes over the screen.

Inventory the intended game, MO2 and OBS processes. Do not take over an unrelated live session.
Snapshot the active profile, list files, selected profile and settings the test will change.
Close the relevant MO2/game before modifying active profile state: MO2 otherwise retains and
rewrites its in-memory state. Read back edits after each change and check the resulting load
order for missing masters; use a record-level tool for that where the project has one.
Use the harness's `select_profile`, `set_arm`, `arm_closure` and restoration helpers.
Disabling a plugin also requires disabling its enabled dependent-master closure.
Record the startup SHA-256 and check each returned `backup_sha256`. Preserve unresolved
backups and follow [recovery instructions](../devbench-in-game-testing/references/harness-operations.md#preflight-and-profile-helpers)
before a new run. Never substitute the hash of a leftover backup for the startup record.

### Launch and establish readiness

Use `launch(shortcut, expected_instance=instance)` for the approved MO2/SKSE shortcut.
The returned PID is Mod Organizer's. In the same driver, `wait_ready()` and `health_check()`
bind the game to the launch by process ancestry, creation time and runtime. An SKSE loader
can exit before the first health reply. The harness can verify that link if it observed the
loader's lifetime and the game was created within it. A missing link still causes a
refusal. Use `attach_game(pid)` only for an
independently identified, explicitly authorized game. See the
[one-launch example](../devbench-in-game-testing/references/unattended-driver.md#one-launch-example).

**`launch()` starts MO2 outside the caller's job object.** From a Claude Code shell, a launch that
stays in the shell's job ends on MO2's "Cannot launch program" dialog with `ERROR_ACCESS_DENIED`:
MO2 spawns the game with `CREATE_BREAKAWAY_FROM_JOB` and the job forbids it. That error is not
antivirus, whatever the dialog says. `launch()` creates MO2 through WMI and refuses, naming the job,
if the new process is still in one; a Terminal panel tab is the manual fallback. A failed launch
leaves MO2 on its dialog: close that MO2 and restore the selected profile before the next attempt.
**`launch()` refuses while any Mod Organizer is running**, another instance's included: MO2 hands
a shortcut to the process already running, which starts the game from its own instance
([finding](references/protocol-findings.md#profiles-and-fresh-state)). Wait for that MO2 or ask
its owner; never close one the run did not start.
**Take turns with other sessions.** Run the driver under the machine lock with a `GAME-LOCK-<what>`
name, so one game launch happens at a time: see
[the machine lock](../devbench-in-game-testing/references/machine-lock.md). `launch()` also leases
the Mod Organizer instance its shortcut starts and refuses when another running driver holds it;
the result's `instanceLease` says what was taken, and `teardown()` gives up the driver's share. The
lease was checked around one real MO2 launch on 2026-12-04. Racing launches remain
unverified. As a cooperative guard, it does not replace checking
which Mod Organizer is running.
**Launches run minimized by default.** `launch()` minimizes the game window as soon as it exists
(`ShowWindowAsync(SW_MINIMIZE)`, which hands the foreground back to the window below) and returns
the read-back (`iconic`, `foreground`). Opt out to watch with `launch(watch=True)` or
`DEVBENCH_WATCH=1`. A minimize that fails leaves the window up and says so in the result. Minimized
needs `bAlwaysActive=1`; with it, minimized and front launches matched on game time, frame rate,
NPC movement, havok, console, save/load, native captures and OBS game capture
([finding](references/protocol-findings.md#readiness-and-focus)). Read `window_state()` to check
mid-run; never restore the window to look at it, as `SW_RESTORE` changed the viewport.

Poll within the run deadline. A bound HTTP port or `dataLoaded` alone is not measurement readiness.
Establish the required main-thread call, loaded world/player, advancing frames/clock and usable
visual baseline separately. A failed query remains a failure even inside an otherwise healthy
response object. Do not characterize a single snapshot as continuous health.

If progress stalls, inspect menus, window existence and foreground/focus before attributing a
hang. Use previously verified focus handling within task scope; avoid `SW_RESTORE` on the game,
which has changed its viewport. `bAlwaysActive` belongs in the correct profile INI and requires
authorization to change. It does not itself prove OBS receives frames. On DevBench 1.32+ read the
live value from `inspect state` (`alwaysActive`, `windowFocused`, and a `warning` when the engine is
paused in the background) or `game getAlwaysActive`, rather than inferring it from the INI. Never set it false
remotely on a minimized or background window: on DevBench 1.36.0 the game paused at once and the call to set
it back could not run ([finding](references/protocol-findings.md#readiness-and-focus)). On 1.34+ a reply's
`blockedBy` names a menu that blocks play (the main menu included) with the next call as a hint; read it
before attributing a stall.

### Reach and verify the intended state

Start a fresh game using `new_game_at_cell` / `new_game_at_ref` from the main menu unless the
save's accumulated state is the test. A save can retain placements and package anchors despite
correct record overrides. Do not load a save to recover a main-menu query failure.
Verify the actual running load order with a known-present control and the mutation in the world.

Use `coc` for cross-cell travel, atomic `move_within_cell` for a position within the loaded cell.
Do not `coc` into the already loaded cell. Verify loaded state, position after settling, floor
and player survival. Death/autoload ends the fresh-game arm. Protect the player unless its
combat/damage/detection behaviour is the subject, and log those choices.

### Measure under executable limits

Use `sessionguard.py` from the DevBench scripts for a deadline with cleanup reserve, attempt
accounting, evidence checks and cleanup isolation. Specify budgets per experiment; these helpers
do not authorize launches. Bound external waits separately. The harness logs its own waits through
its [run log](../devbench-in-game-testing/references/run-logging-adapter.md) unless that is turned
off; a driver can open runs on the same log for its own stages. Confirm recording requirements before any dependent measurement.

Keep one driver/recording owner throughout. A capture, mark or required readiness failure stops
dependent arms. Inspect outcomes as they land and honor the task's no-progress stop rule.
Write raw samples to unique, line-buffered run logs before scoring. Never read a previous run's
file as current evidence or treat a parser's empty output as a negative result.

### Tear down on every path

Register cleanup as resources are acquired. Stop and preserve the owned recording, close owned
game/MO2/OBS resources, restore changed profile/configuration state, then verify restoration.
One failed cleanup action or log write must not prevent remaining cleanup actions. Record each
failure and actual overrun. Do not hide failure under an overall successful outcome.

Call `teardown()` in the owning driver. It rechecks the endpoint before quitting and
checks the same process handle before forced termination. If it refuses, report the
remaining processes and continue other safe cleanup. Keep the original startup hashes.
Identify ownership by recorded launch/attachment identity; executable-name matching or a PID
that merely appeared during the run does not by itself authorize termination. Request normal
exit first, use bounded waits and owned-PID termination only as required, then verify absence.
Restore OBS's user profile/collection after exit, without switching a live collection.
Do not delete retained evidence or close unrelated user applications to make a test pass.

## Verification

Exercise the real driver with hardware boundaries stubbed before spending a launch on new
orchestration. Cover success, startup failure, mid-run evidence failure, exhausted budget and
cleanup failure. Assert which later arms were prevented and which cleanup actions still ran.
Compare files to the startup snapshot after teardown and report any remaining owned process.
Distinguish assignment completion, experiment result, and unresolved research questions.
