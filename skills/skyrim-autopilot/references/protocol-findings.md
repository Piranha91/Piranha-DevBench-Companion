# Autopilot protocol findings

**Class:** LIVING evidence guide. Search before changing a lifecycle procedure. Current
operations are in `../SKILL.md` and [profile/process operations](profile-and-process.md).
Exact instance-specific evidence stays in the project's research corpus; earlier text is in git.

## Profiles and fresh state

- The SKSE loader exited before the first successful health read on Skyrim SE with
  DevBench 1.36.0 and MO2 2.5.2 (2026-12-14). Checking only live parents refused
  both readiness and shutdown. Observe the loader while it runs and read its creation
  and exit times on the same handle. A parent PID alone can be reused.
- MO2 has overwritten active-profile edits from memory and re-sorted both enabled and disabled
  entries on exit. Inspect all three list files after a launch; preserve the intended baseline.
- A newly added plugin omitted from `loadorder.txt` failed to participate. A disabled patch
  was re-enabled because enabled siblings named it as master. Disk appearance alone did not
  establish the running arm; dependent closure and a runtime positive control caught the error.
- A shortcut launch goes to whichever Mod Organizer is already running (read from the MO2 v2.5.2
  source, 2026-12-04; not provoked live). MO2 keeps one machine-wide single-process key, not one
  per install folder or instance. A second `ModOrganizer.exe` given `moshortcut://:<name>` sends
  that string to the first process and exits with code 0; the first runs the named program from
  its own loaded instance and profile, and for a shortcut it does not compare instance names. So
  with another instance's MO2 open, a launch "of the lab" would start that other instance's game
  and the caller would see only a process that exited at once. `launch()` therefore refuses
  before creating anything while any `ModOrganizer.exe` runs (refusal exercised 2026-12-04 with
  another portable instance's MO2 open). Profile edits are different: another portable
  instance's MO2 cannot rewrite this instance's files, so `select_profile` and `set_arm` ignore
  it and report it. MO2's `--multiple` switch disables the hand-over, but MO2 documents it as
  unsupported; the harness does not use it.
- A second session started the test instance's Mod Organizer while a first session held the
  machine's game-launch lock and was waiting for the machine to be idle before launching a game on
  that instance (2026-12-04, during live validation). It was not a game launch: the second session
  ran another program through that Mod Organizer, so the lock did not order the two, and the
  first session's idle wait started again and lasted until that Mod Organizer closed. Nothing was
  corrupted, but nothing would have stopped the reverse order either: a
  program started through an instance while another session's game is running on it. The
  refusal in `launch()` covers the moment of launch only. Hence the instance lease
  (`idle_lock.py`, added 2026-12-04): one user of an instance for as long as its Mod Organizer
  runs. It is cooperative and, as of that date, verified with stand-in processes only; a tool
  that never asks is not stopped by it.
- Save loads preserved positions and package anchors despite winning record edits. Cell reload,
  `resetai` and `recycleactor` did not restore the intended fresh-game baseline.
- Per-axis movement over a drop killed the player before the last coordinate applied. Cross-cell
  `setpos` bypassed streaming; death auto-loaded a save. Atomic movement and survival checks
  prevent an apparently plausible dataset from silently changing its world-state basis.

## Readiness and focus

- Startup bound the server before the game could answer main-thread work. A later failed
  `inspect state` was embedded in an otherwise successful health object. No single outer flag
  proves all prerequisites.
- MO2 took foreground after launch, pausing Skyrim while the HTTP server continued answering.
  Returning focus resumed progress; an appropriate `bAlwaysActive` setting prevented that
  measured pause. Earlier "idle hang" descriptions did not distinguish it from focus loss.
- Restoring a game window using `SW_RESTORE` changed the viewport. Foreground activation and
  minimising MO2 were separate operations; do not use resize/restore as a synonym for focus.
- A minimized game behaved normally (2026-10-29, vanilla SE with `bAlwaysActive=1`, borderless
  fullscreen, DevBench 1.32.0). The window was minimized a few seconds after it appeared and read back
  iconic at every sample. A front-window control ran the same script, and the two matched on: game-time
  rate, frame rate, NPCs moving under their own sandbox and travel packages, a dropped havok object
  falling, console and HTTP round trips, save then load, native captures (subject present vs absent at
  one camera, well above the absent-absent noise) and OBS game capture (live frames throughout).
  `SW_SHOWMINNOACTIVE` leaves a minimized window in the foreground, so the user's keystrokes still
  reach it; `SW_MINIMIZE` hands the foreground to the window below. Not covered: VR, exclusive
  fullscreen, and a run that restores the window partway (one accidental restore was simply
  re-minimized).
- With the window minimized, DevBench 1.36.0 `game setAlwaysActive false` paused the engine immediately; the
  following `setAlwaysActive true` and every other main-thread call answered 504 (frame counter not advancing),
  so the run lost all later steps and ended in a forced teardown (2026-11-13). A focused window was not tried;
  whether refocusing would have resumed it is untested.
- `blockedBy` (DevBench 1.34+) appeared on `inspect state` and `menu list` at the main menu and was absent in
  game with only the HUD open (1.36.0, 2026-11-13). `GET /api/health` does not carry it.
- Successful recordings predate later acquisition failures. Reboot or closing a concurrent
  program may change the environment, but a post-reboot success alone does not identify the
  interfering program. Capture configuration and actual window/frame state before assigning cause.

## Cleanup and accounting

- A game process lingered after apparent exit, with memory decreasing while shutdown unwound.
  An unsuccessful immediate kill did not establish that it was unkillable. Bound polling and
  verify the owned process disappears; do not repeatedly target the executable name.
- A crashed driver left OBS output active; the next start refused and close hit Active Outputs.
  Register cleanup when resources are acquired, including partial startup.
- A restoration check that kept only file hashes could say that three profile files differed
  from a snapshot taken four hours before the first launch, not how (2026-12-04, MO2 2.5.2,
  `SkyrimSE.exe` 1.7.104). Copies of the profile's top-level files taken at the start of each
  later launch reduced the difference to one line: the game raises `iScreenShotIndex` in the
  profile's `skyrimprefs.ini` once per native screenshot. `modlist.txt` and `plugins.txt` were
  rewritten when Mod Organizer and the game started in the first launch of the day and not
  again; what changed in them was never seen. Take the snapshot immediately before the launch,
  keep contents for the small text files, and expect the screenshot counter to move.
- A teardown logger raised before the first restoration, and a budget bound at import ignored
  the configured allowance. Real orchestration under stubs exposed both before a live launch.
- A new client does not reset attempts at the same unmet task. Count failed starts against startup,
  not tasks never reached. Preserve the selected per-task stop rule across sessions and keep any
  explicit total launch ceiling separate. Cleanup reserves and blocking-call timeouts still apply.
- Stale output files were mistaken for current results and a parser returned an empty table
  from the wrong response shape. Use unique run paths and raw, flushed observations with identifiers.
