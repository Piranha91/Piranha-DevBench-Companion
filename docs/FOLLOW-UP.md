# Follow-up work after the initial migration

**Class:** LIVING task list, opened 2026-12-03. The migration copied the three skills here and made
them independent. It changed nothing in houseCARL, SkyWright or any game instance, and it launched no
game. Three pieces of work were left, in this order; part A was done on 2026-12-04. Tick an item only
when its check has been run.

Until part B is done there are two live copies of the harness on the author's machine: this one and
the fork's. They are the same code apart from the changes listed in
[MIGRATION-INVENTORY.md](MIGRATION-INVENTORY.md). A fix made to one must be made to the other until
the fork's copy is removed in part C.

## A. Live validation of this repository's harness

**Done 2026-12-04 on one configuration**; the results are in [SUPPORT.md](SUPPORT.md).

**Why:** every live claim in the skills was measured with the fork's copy. Until this part ran, this
copy had passed only offline tests.

**Needs the operator's go-ahead**: it launches the game. Use a scratch MO2 instance with DevBench
installed, never an instance someone plays on, and one owner for the game, MO2 and OBS.

**Before the first launch**

- [x] Choose the scratch instance and profile. Record the game executable and version, the DevBench
      version, the MO2 version, the OBS version. (2026-12-04: the operator named the scratch
      instance; a minimal DevBench 1.36.0 profile on `SkyrimSE.exe` 1.7.104, MO2 2.5.2, OBS 32.1.1.)
- [x] Set `DBH_CONFIG` to the machine file (the harness reads only its `video` block, so an existing
      machine file can be reused). Confirm `python -c "import dbharness; print(dbharness.renamed_settings())"`
      prints `[]` from the installed `scripts` folder. (2026-12-04: set for the validation's own
      processes only, not as a user variable; printed `[]`.)
- [x] Close every Mod Organizer and Skyrim, including one from another instance: `launch()` refuses
      otherwise. Then run `selftest.py --offline-only` from the installed copy: expect 40 pass,
      0 skip. (2026-12-04: 40 pass, 0 skip once the other instance's Mod Organizer was closed; 35
      pass, 5 skip while it was open.)
- [x] Snapshot the profile's files and OBS's `user.ini` profile and collection, for the restoration
      check at the end. (2026-12-04; popup and vanity preflights of the profile both read clean.
      Lesson: take it immediately before the launch and keep the contents of the small text files,
      not only hashes. A hash snapshot four hours old left two changed list files unexplained.)

**Launches** (three, each a separate attempt with its own evidence folder outside this repository)

1. [x] **Harness against a running game.** Launch through the instance's MO2 shortcut with
       `dbharness.launch()`, wait with `wait_ready()`, then `python selftest.py --skip-danger --teardown`.
       Pass: every check passes or skips for a stated by-design reason; the game exits; no owned
       process remains. The last recorded result for the fork's copy was 64 pass, 0 fail, 5 by-design
       skips on DevBench 1.36.0. That tally was printed before the double-counted-skip fix, so some
       of its 64 passes may be skips counted twice; expect a lower pass count here, not a regression.
       (2026-12-04, two tries. First: the game crashed in the cross-cell travel at an address already
       recorded for this version; 56 pass, 2 fail, 6 skip. Second: 58 pass, 0 fail, 6 by-design skips;
       game and Mod Organizer gone, selected profile restored.)
2. [x] **Recording.** `python selftest.py --video-only` with OBS closed. Pass: setup, a short recording
       with marks, the file checks, and mark verification against the file. (2026-12-04, OBS 32.1.1:
       13 of 13 recording checks passed and OBS's profile and collection were the user's again. The
       self-test records the display and deletes the file, so no picture was inspected here; looking
       at real footage is part of launch 3. A decode success is not inspected footage.)
3. [x] **Game capture and restoration.** One short managed run that records the game with
       `video_start(..., allow_display=False)`, requires `mode=game`, takes one native screenshot,
       tears down, and calls `obs_close()`. Pass: game content identified in the recording by eye; the
       profile's files match the snapshot; OBS's profile and collection are the user's again.
       (2026-12-04, one try: `mode=game`, frames at two marks and the native screenshot looked at, OBS
       restored. The profile's files matched a copy taken at the start of the launch except for the
       game's own screenshot counter in `skyrimprefs.ini`.)

**If run logging matters to the operator**

- [x] With `DBH_RUNLOG_PY` pointing at the adapter in use, confirm `runlog_status()["loaded"]` is true
      and that launch 1 left `dbharness.wait_ready` and `dbharness.teardown` runs in that log.
      (2026-12-04: loaded; both present with outcome Ok, with `dbharness.launch` and
      `dbharness.wait_loaded`.)

**Afterwards**

- [x] Write the versions and results into SUPPORT.md under "Live validation from this repository".
- [ ] Skyrim VR, an Anniversary Edition or GOG build, and OBS versions other than 32.1.1 stay
      "unverified" until someone runs the same three launches on them. (Skyrim VR was launched and
      driven with no headset on 2026-12-07, but not through these three launches: `selftest.py` and
      OBS recording have not run on it. See the VR items at the end of this page.)

## B. Consumer cutover

Do this after part A passes, so a consumer never moves onto an unvalidated copy.

**The author's machine**

- [x] Set the user environment variable `DBH_CONFIG` to the machine file that
      `HOUSECARL_HARNESS_CONFIG` names today. Keep `HOUSECARL_HARNESS_CONFIG`: other fork tools (the
      local tool index, the probes' instance settings) still read it. (2026-12-04: set; a new
      process reads the video policy through it and `renamed_settings()` is `[]`. Sessions already
      running keep their old environment until restarted.)
- [x] Run logging for harness waits. (2026-12-04: `DBH_RUNLOG_PY` was left unset. Later that day
      the harness gained its own run log, on by default, so nothing needs setting once the installed
      copy is refreshed; until then the installed copy's waits are unlogged. See "The machine lock
      and the run log" below.)
- [x] Install the skills (`tools/install.py --dest <personal skills folder>`, or load the plugin) and
      confirm the three skills resolve from there. (2026-12-04: copied into the personal skills
      folder; the offline suite passed against that copy with this checkout's `skills` folder
      forbidden, and a running session listed the three skills. Claude Code loads a personal skill
      in preference to a project skill of the same name, so the fork's copies stop loading from this
      point, before part C removes them. The install is a copy: reinstall with `--replace` after
      every change here.)
- [x] In the private instructions that tell sessions to "load `devbench-in-game-testing`,
      `devbench-screenshots` and `skyrim-autopilot`", say they come from this collection. Keep the
      local capture, video and retention policy where it is: it is instance policy, not skill content.
      (2026-12-04: one private file named them; it now says where they come from, which harness
      file to import and which settings name the harness reads. The policy text was not touched.)

**SkyWright** (its own repository, its own review)

On 2026-12-04 the three text and guard edits below were made on a SkyWright branch,
`claude/devbench-companion-cutover`, in its own worktree: uncommitted and not merged. They stay
unticked until they land on SkyWright's `main`.

- [ ] `integration/housecarl/claude-plugin/skills/world-edit-compatibility/SKILL.md`: where it says
      "the calling DevBench skill supplies FILE", name this collection and the file
      `devbench-in-game-testing/scripts/dbharness.py` in it. (Edited on the branch.)
- [ ] `integration/housecarl/switchflip.py`: no code change is required. Run its live check once with
      `--dbharness` pointing at this repository's harness and with `DBH_CONFIG` set. The receipt
      records the harness's SHA-256, which will differ from earlier receipts: expected.
- [ ] Decide what `SKYWRIGHT_HARNESS_CONFIG` means now. SkyWright's renamed-settings tables
      (`_geometry-harness/renamed_environment.py`, `src/SkyWright.RunLog/RenamedEnvironment.cs`) map it
      to the old `HOUSECARL_HARNESS_CONFIG`. If SkyWright's own tools read a machine file, that stays
      SkyWright's. The harness's video policy is read from `DBH_CONFIG` and from nothing else.
- [ ] `integration/housecarl/switchflip.py` calls seven underscore-prefixed harness names
      (`_exe_running`, `_mod_roots`, `_modlist`, `_modlist_path`, `_pids_of`, `_plugin_file`,
      `_profile_dir`). They are pinned here by `consumer_surface.json`. Follow-up for this repository:
      give them public names, keep the old ones as aliases for one release, then have SkyWright switch.
- [ ] `_geometry-harness/viewprobe/README.md`: two links to
      `.claude/skills/devbench-screenshots/references/camera-and-capture.md` point at a path that is
      not in SkyWright. Point them at this repository. (Edited on the branch: the links name this
      repository's file on its remote, so they resolve only once this repository is pushed.)
- [ ] `src/SkyWright.Guards/ToolIndexRule.cs`: `.claude/skills/devbench-in-game-testing/scripts` is
      listed as a default tool-index root. Remove it, or confirm the rule ignores a missing folder.
      (Removed on the branch. The rule did not ignore a missing folder: its sweep lists the folder
      without checking that it exists. SkyWright's own manifest names its roots, so the default was
      never reached. SkyWright.Guards builds and its `tool-index` and `fence` guards pass there.)
- [ ] The untracked houseCARL copy under SkyWright's `external/` holds a third, older copy of the three
      skills. No code reads them. Leave it; it goes when SkyWright stops needing that copy.
- [ ] `shotplan.py`'s messages name `dbharness.close_doors` and `dbharness.move_within_cell`. They
      stay correct; no change.

## The machine lock and the run log (operator decision, 2026-12-04)

The operator decided that this project owns the run log and the machine lock, because it is what
launches and manages runs. What was brought in, from where, and what changed is in
[MIGRATION-INVENTORY.md](MIGRATION-INVENTORY.md); how to use the lock is in
[the machine lock](../skills/devbench-in-game-testing/references/machine-lock.md).

**Built and tested offline, 2026-12-04**

- [x] The run log (`runlog.py`), with its own store, setting names and upkeep. The harness logs its
      waits through it by default; `DBH_RUNLOG_PY` replaces it or turns it off.
- [x] The lock tool (`idle_lock.py`): heavy programs and exempt executables from its own
      `settings.json`, one per-user queue folder for every copy on the machine, and a reference so a
      lock file anywhere is still seen by a check.
- [x] A per-instance lease. `launch()` takes it when its shortcut starts a Mod Organizer, and
      `teardown()` gives up the driver's share; other tools ask through `idle_lock.py lease`.

**The cutover, done on the author's machine 2026-12-04.** The lock tool in use there is now the
installed copy of this repository's, and the private copy beside the fork is a stub that forwards to
it. The reason it had to be one move: the old copy kept its queue in another folder and did not see
the new one's holds at all, and the new one saw the old one's only as processes named
`idle_lock.py hold` (its scan for waiters without a ticket).

- [x] Choose a moment when no hold is active on the old tool (`status` on the old copy), and stop
      new work with its pause file.
- [x] Write the machine's `settings.json` in the lock's home: the heavy-program patterns that
      reproduce the old probe rule, and the exempt Mod Organizer paths from the old source.
- [x] Replace the old `idle_lock.py` with a stub that runs this repository's installed copy **in the
      same process** (`runpy.run_path`), and keep the old file under another name. A stub that
      started the new tool as a child would be found by the new tool's scan for old-code waiters
      and given a queue ticket of its own. With the stub, every existing command line keeps working
      and both paths share one queue. (Checked on Windows 11, Python 3.15.2: two small holds, one
      through each path, took the two small slots in the new folder; a third through the stub
      queued behind both and ran when one ended; no old-code ticket appeared; the new pause file
      was honoured through the stub. No heavy or game hold was part of the check.)
- [x] Reinstall the skills so the installed copy has the lock, the run log and the lease. From here
      on a reinstall replaces the machine's lock tool: do it only while nothing holds or waits.
- [x] Reword the author's standing instructions that name the old path and the old runs folder
      (the pause file moves with the queue).
- [ ] SkyWright reads `IDLE_LOCK_SLOT` and `IDLE_LOCK_SLOT_FILE` to tell that a hold admitted it;
      those names and the slot file's content are unchanged. Its launcher that starts a Mod
      Organizer for a program other than the game should take the instance lease
      (`idle_lock.py lease take`); that is a change in SkyWright.
- [x] One live launch through `hold` with a `GAME-LOCK` name from this repository's copy, checking
      that the lease is taken, names the started Mod Organizer, and is gone after it exits. (Done
      2026-12-04; what it showed is in [SUPPORT.md](SUPPORT.md). After the exit the lease file
      remains, marked not live, until the next take; a guard file beside it is also left.)
- [ ] Sort the callers found on the author's machine into invocations and mentions, and repoint the
      invocations at the installed copy over time. With the stub in place none of them is urgent.
- [ ] Retire the old copy and its tests once the stub has carried real work.

**Open questions**

- [ ] The run log here and SkyWright's are now two descendants of one file. A fix made in one does
      not reach the other. Decide whether SkyWright should ever consume this one, or whether the
      two stay apart for good. First case, 2026-12-04: a timing race in `test_runlog.py` (the
      injected failure could arrive before the test had taken a handle on the child) failed one run
      in five here and was given a pause; SkyWright's copy of the test has the same race.
- [ ] The whole offline suite went from under a minute to about 12 minutes, nearly all of it the
      lock tool's queue tests. Consider a quick mode that leaves those out for everyday changes to
      the harness, with the full run kept for changes to the lock tool or the run log.
- [ ] The fork's copy of the run log, its C# tool and its run-events standard are untouched and are
      part C's business.

## C. Source retirement in the houseCARL fork

Do this last, after parts A and B, in one change so the fork's guards pass.

- [ ] Port or drop the three defects recorded in the inventory if the fork's copy will be used again
      before removal: the self-test's double-counted skip, the `DEVBENCH_SHOT_DIR` docstring, and
      `launch()` starting a shortcut while another Mod Organizer is running. The third matters on
      any machine with more than one MO2 instance: the fork's copy can start the wrong instance's
      game.
- [ ] Remove `.claude/skills/devbench-in-game-testing/`, `.claude/skills/devbench-screenshots/` and
      `.claude/skills/skyrim-autopilot/`.
- [ ] `standards/housecarl-run-coverage.json`: remove the scan root
      `.claude/skills/devbench-in-game-testing/scripts` and the entries `dbharness`,
      `devbench-sessionguard`, `dbharness-selftest`, and the `support.test_*` entries for
      `test_obs_capture`, `test_sessionguard`, `test_shot_dir`, `test_mo2_busy`,
      `test_launch_outside_job`, `test_path_status` and `test_actor_census`.
- [ ] `src/housecarl-generator/ToolIndex.cs` (the `DefaultRoots` list) and `ToolIndexProbe.cs` (two
      fixture folder lists): remove the skill scripts folder.
- [ ] Regenerate `standards/HOUSECARL_TOOLS.md` with the generator's `tool-index --write`, and run the
      fork's `ci-all`; the run-coverage guard and the tool-index guard must pass.
- [ ] `plugin/codex/housecarl/SKILL.md`: three rows send the reader to `housecarl:devbench-in-game-testing`,
      `housecarl:devbench-screenshots` and `housecarl:skyrim-autopilot`, which the plugin never shipped.
      Remove them or point at this collection.
- [ ] `plugin/CHANGELOG.md`: add a line that the three skills moved to this collection. Leave the
      earlier entries that mention them as history.
- [ ] `standards/HOUSECARL_RUN_EVENTS.md` names `dbharness.<helper>` as an operation. It stays true for
      anyone who points `DBH_RUNLOG_PY` at that logger; no change needed.
- [ ] The fork's private instructions and capability registry that index the three skills and the
      harness: repoint or remove.
- [ ] Retire the 2026-11-27 packaged archive. Its README tells the reader to unpack into a houseCARL
      checkout and calls the logger houseCARL's. Anyone who received it should be pointed here.

## Smaller items for this repository

- [ ] Run `skills/devbench-screenshots/evals/eval_set.json`; it has never been run.
- [ ] Decide whether to publish through a Claude Code marketplace. Only loading with `--plugin-dir` and
      copying with `tools/install.py` were exercised.
- [ ] The harness leaves a few files unclosed in its profile and config readers (Python prints
      `ResourceWarning` under the tests). Harmless today; inherited.
- [ ] Game-exit checks for `goto_cell` and `wait_ready` are consolidated in
      [the transferred follow-up](#dead-game-waits) below.
- [ ] The render-thread crash at `SkyrimSE.exe+154BC2B` in the self-test's cross-cell arm has now
      been seen twice on DevBench 1.36.0 and is unexplained (in-game skill's protocol findings).
      Deciding whether it is the game, the load order or DevBench needs runs designed for that.
- [ ] One lock-tool test depends on how the suite itself was started. When the offline suite runs
      inside a hold whose `--lock` was given as a relative path, `test_idle_lock`'s R2 (a hold
      leaves its reference only while it holds) times out at 120 s: its inner hold reads the
      machine's real process list, cannot resolve the outer hold's lock path from the suite's
      scratch working directory, registers the outer hold as an old-code waiter in its own
      temporary queue and waits behind it. With an absolute `--lock` the suite passes, and the
      test passes alone either way (measured 2026-12-07, three failing runs and their cause read
      from the inner hold's own queue files). Decide whether the scan should ignore a hold it
      cannot place, or the test should hide the process list.
- [ ] A sabotage arm in the lock tool's tests is a coin that sometimes lands the wrong way.
      `test_idle_lock`'s S1 removes the queue's ordering and expects first-in-first-out to break;
      the unordered queue admitted in order in 2 of 13 repeats of that test alone (one of them on
      the last commit, unchanged) and in 2 of 5 full runs (2026-12-07), which fails the arm with
      "AssertionError not raised". Make the arm force the out-of-order admission instead of
      waiting for it.
- [ ] The run log's handle-timing check, softened on 2026-12-04, failed once more in five full
      runs on 2026-12-07, in the run that shared the machine with a game launch.
- [ ] Two sessions that share one MO2 instance. `launch()` refuses while a Mod Organizer is already
      running, and since 2026-12-04 it also leases the instance, so a second driver's `launch()`
      refuses for as long as the first one's Mod Organizer runs or its process has not torn down.
      Still open: the lease is cooperative, so a tool that starts that instance's Mod Organizer
      without asking is not stopped; the profile-editing helpers do not consult it; and it has not
      been exercised around a real Mod Organizer.

## Follow-ups transferred on 2026-12-05

These six unfinished investigations now belong to this project. Moving them here does not
mark them implemented or live-validated. Historical source packets and private evidence are
indexed in the local handoff; the public requirements below stand on their own.

<a id="release-checks"></a>

- [ ] **DevBench release checks and runtime follow-ups.** Continue the established weekly release
      check, verify release identity and current installation, and adopt only after the applicable
      smoke/retests and restoration checks. Carry the idle-camera guard experiment (at least
      150 seconds with `disableVanityCamera:false`), tick-rate wait sweep, base-scripted
      `GetFormFromFile`, and omitted `Enable`/`Disable` arguments in reused drivers. Reconcile the
      earlier screenshot-skill proposals and unused-version cleanup separately. Version 1.39.0
      had a November smoke; that does not establish a production switch. Use SUPPORT.md for
      measured support, and check the current release at execution time.

<a id="vr-feasibility"></a>

- [x] **VR feasibility.** Read the SkyrimVR Devkit/null-driver interfaces and current DevBench VR
      actions; determine how the harness could launch, drive, capture and restore a VR session.
      After the operator chooses a scratch instance and approves reversible SteamVR changes,
      run one unattended smoke or record the specific block. (2026-12-07: SteamVR's own null driver
      is enough. Skyrim VR 1.4.15 was launched, driven by DevBench 1.39.0, captured, torn down and
      SteamVR's settings restored, 18 launches in all; a third-party null driver changed nothing
      and the OpenComposite route failed after starting a session. Results in
      [SUPPORT.md](SUPPORT.md#skyrim-vr-with-no-headset-2026-12-07).)

<a id="vr-next"></a>

- [ ] **VR: what the 2026-12-07 runs left open.** The runtime selector (`configure(runtime="vr")`)
      and the headless SteamVR session (`steamvr_headless_begin`, `steamvr_headless_end`,
      `steamvr_stop`) are in the harness with offline tests and three live launches.
      - Run `selftest.py` against a VR game and record which checks assume the flat runtime.
      - Exercise live what was only tested offline: `steamvr_stop()` on a running SteamVR, the
        refusals, ending a session from a second process.
      - Carry the VR findings into the skills' protocol findings and the API reference (the
        headset starts at floor height; `camera get` angles do not track the headset; `game save`
        is absent; a capture is one eye; an overlay menu is drawn only in the desktop window and
        is operated through `input device=mouse`). Neither file was edited with the draft.
      - A window capture and a mouse helper in the harness, each with a postcondition, if a
        second driver needs them. Today both live in a private run script.
      - The compositor's one crash during an exterior load: its likely cause is now recorded (the
        GPU driver, just after the desktop display re-enumerated). Still open: a check that
        `vrcompositor.exe` is alive wherever a driver reads a frame rate, and a way to keep the
        display from re-enumerating during an unattended session.
      - The game's exit that followed was DevBench 1.39.0 throwing a JSON type error it did not
        catch while stopping a node recording with the compositor gone. Prepare an upstream
        reproduction; the operator decides whether to file.
      - `reach` not converging and an injected trigger that does not swing: decide whether to
        reproduce for upstream. The operator decides whether to file.
      - Frame pacing follows the desktop monitor on SteamVR's null driver. OpenComposite
        Unleashed 5.0.6 on OpenXR-Simulator 1.7.1 paced at the simulator's rate (72.0 and 90.0
        measured) with the simulator's preview off. That route lives in a private run script:
        give the harness calls for it (put the files in and take them out by hash, write the
        simulator's settings to a folder of its own, name the runtime for the game process only),
        each with a postcondition, as the SteamVR session has.
      - On that route: Community Shaders 1.3.6 kills the game at startup (2 of 2), cause
        unknown; Open Shaders 2.26.0 and CSX 3.21.0 start (2026-12-07, with Engine Fixes VR).
        The simulator's preview and its screenshot each crash the game. It has no hidden-area
        mask and no profile for a headset outside its ten, and stops at 4096 a side.
      - A shader mod can register its own DevBench tools. Open Shaders 2.26.0 does: feature
        get and set, a per-pass profiler, and a capture provider that saves both eyes. Carry
        that into the skills (prefer a registered tool over the mouse-driven overlay menu;
        check `inspect kind=registrants` before assuming a mod is active; a provider capture
        on VR is both eyes side by side). Untested: the provider's bursts, `record replay`
        checkpoints and goldens on VR.
      - Mod Organizer's overwrite folder carries one shader mod's compiled cache and settings
        into the next mod's launch. A driver that compares two has to empty or swap it between
        them; today that is a private script.
      - The profile ini helpers name `skyrim.ini` where a VR profile has `skyrimvr.ini`, and the
        OBS capture source's default executable does not follow the runtime. Make both follow
        `runtime()`, with tests.
      - OBS recording and a minimized launch on VR are unmeasured.

<a id="second-exterior-coc"></a>

- [ ] **Second exterior `coc` crash.** Investigate the November cases at `+0658012` / `+0FEE6A6`,
      including one with free camera read back off. One `coc` per launch was a successful
      workaround in nine launches, not a diagnosis. Carry that qualification into protocol
      findings; compare a wait, intervening interior travel and marker movement in a bounded
      scratch-instance study. Keep this distinct from the `+154BC2B` item above.

<a id="inspect-null-base"></a>

- [ ] **Missing-base inspection crash.** DevBench 1.36.0 `inspect refs` crashed on missing-base
      REFR, ACHR, PGRE and PHZD references in the November study. Check the current release
      before reproducing. Record the hazard in protocol findings, guard affected driver use,
      and prepare an upstream reproduction if still relevant; the operator decides whether to file it.

<a id="dead-game-waits"></a>

- [ ] **End waits after game exit.** Consolidate `wait_ready` waiting its full 420 seconds after
      exit with `goto_cell` waiting three cell-load timeouts (8.6 minutes on December 4).
      Use the harness's process check, stop promptly with a stated game-exit result, and preserve
      normal timeouts for a game that is still alive. A successful teardown after a crash is not
      proof that the preceding run succeeded. Verify both wait paths with known-answer controls.

<a id="nested-hold-cleanup"></a>

- [ ] **Nested-hold cleanup.** When an outer hold reaches its maximum and stops its process tree,
      release the locks owned by that tree's nested holds, using their shared slot identity.
      Record each release. Reproduce with an outer timeout and nested hold, and prove unrelated
      locks remain intact. The old failure left a stale lock blocking subsequent work for hours.
