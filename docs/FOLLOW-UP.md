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
      "unverified" until someone runs the same three launches on them.

## B. Consumer cutover

Do this after part A passes, so a consumer never moves onto an unvalidated copy.

**The author's machine**

- [x] Set the user environment variable `DBH_CONFIG` to the machine file that
      `HOUSECARL_HARNESS_CONFIG` names today. Keep `HOUSECARL_HARNESS_CONFIG`: other fork tools (the
      local tool index, the probes' instance settings) still read it. (2026-12-04: set; a new
      process reads the video policy through it and `renamed_settings()` is `[]`. Sessions already
      running keep their old environment until restarted.)
- [ ] If run logging is wanted for harness waits, set `DBH_RUNLOG_PY` to the `runlog.py` in use.
      Without it the harness's waits are no longer logged; nothing else changes. (2026-12-04: not
      set, so harness waits are unlogged on the author's machine from the install onwards. The
      operator decided the same day that this project should own the run log; see "Run-log
      ownership" below.)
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

## Run-log ownership (operator decision, 2026-12-04; design not started)

The operator decided that this project should own the run log, because it is now what manages the
automation. That reverses the scope sentence in [README.md](../README.md) ("an optional adapter the
harness is pointed at, not a bundled logger") and the "not migrated, on purpose" row for the logging
platform in [MIGRATION-INVENTORY.md](MIGRATION-INVENTORY.md). Nothing has been built.

- [ ] Decide how far ownership goes: a bundled logger for the harness's own operations only, or
      the whole platform (store, estimator, the monitored runner other tools use) with the fork and
      SkyWright as consumers. Two diverged copies of that platform exist today, one in each.
- [ ] Until then harness waits are unlogged wherever `DBH_RUNLOG_PY` is unset.
- [ ] Update the README sentence, the inventory row and
      `skills/devbench-in-game-testing/references/run-logging-adapter.md` with whatever is built.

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
- [ ] `goto_cell` does not check between tries that the game process still exists. After a game crash
      on 2026-12-04 it waited through three full cell-load timeouts, 8.6 minutes, before failing. A
      process check between tries would end it in seconds. Inherited. The self-test's `teardown`
      check then passed, because no game process was left: true, but it does not say the game
      had crashed.
- [ ] The render-thread crash at `SkyrimSE.exe+154BC2B` in the self-test's cross-cell arm has now
      been seen twice on DevBench 1.36.0 and is unexplained (in-game skill's protocol findings).
      Deciding whether it is the game, the load order or DevBench needs runs designed for that.
- [ ] Two sessions that share one MO2 instance are not kept apart by `launch()`: it refuses while a
      Mod Organizer is already running, but a second session can still start that instance's Mod
      Organizer while the first one's game is up, and its shortcut then runs under the first one's
      profile. On the author's machine the shared lock tool is what keeps game launches in turn;
      a tool run through MO2 that is not a game launch is not covered by it.
