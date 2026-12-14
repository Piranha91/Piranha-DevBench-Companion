# Support: what was verified, and where

**Class:** LIVING. This page separates three kinds of claim. Keep them separate when updating it.

1. **Offline tests** run from this repository with no game. They show that the code parses real reply
   shapes, refuses what it should, and edits fixture files correctly.
2. **Live validation from this repository**: a game launched and driven by the harness as it is here.
3. **Live observations carried over from the source**: measured with the harness before it was moved
   here, at the dates given. They are the reason the procedures say what they say. They are not a
   validation of this repository's copy.

## Offline tests (2026-12-14)

On Windows 11 with CPython 3.15.2, the installed package passed
`tools/run_offline_tests.py`. Of **248 unit tests, 241 passed and 7 skipped**.
Six require retired lock-tool copies and one requires a caller's queue script.
**All 40 offline self-checks passed.** The file guard recorded zero opens under
this checkout's skills, houseCARL, SkyWright or SkySteward. The hold took 10.37
minutes and peaked at 703 MB. Python reported resource warnings from the
process-tree fixtures, including an unclosed reader. None of the nine named
child processes remained after the suite.

These fixtures cover failures that would be disruptive to provoke on a live machine.
The [2026-12-14 validation](#session-safeguards-and-smoke-driver-2026-12-14)
exercised a subset of the safeguards on a disposable flat-game configuration.

| Area | What the fixtures exercise |
|---|---|
| Game ownership | Live parents, a verified loader lifetime, missing evidence, explicit PID, endpoint change, PID reuse, exit during waits and single-process shutdown. Disposable Python children exercise Windows handles. |
| OBS | Existing and competing processes, local websocket ownership, active streams, unowned recordings, close handshake, shutdown order and timeout recovery. The offline suite uses stand-ins. |
| State and evidence | Busy and unnamed scenes, rejected travel, wrong or changed cell, unreadable survival and landing, missing frame counts, ambiguous or closely spaced video marks. |
| Recovery | Startup hashes, interrupted profile edits, damaged backups, explicit recovery, a competing lease and a driver's lease held through restoration. |
| Driver and diagnostics | Successful orchestration, refusal before launch, missing version or positive control, failure during cleanup and failing optional adapter calls. |

### Previous offline run (2026-12-13)

On 2026-12-13, a fresh install on Windows 11 with CPython 3.15.2 passed
`tools/run_offline_tests.py`. Of **244 unit tests, 237 passed and 7 skipped**. Six skips
need retired lock-tool copies and one needs a caller's own queue script. **All 40 offline
self-checks passed.** The file guard reported zero opens under the source skills,
houseCARL, SkyWright and SkySteward. The hold took 11.34 minutes and peaked at 708 MB.
Some process-tree fixtures still emit Python resource warnings.

The standalone checks use a scratch working directory. Profile fixtures simulate an idle
process inventory. The queue tests resolve Git Bash for shell fixtures and independently
exercise the WSL refusal. R2 uses an isolated inventory, with legacy discovery covered
separately. S1 checks the decision for two ordered tickets on a free lane. A separate
integration check still runs the full queue. The run-log controller waits for acknowledgement
of both process handles before injecting a failure.

### Earlier offline results (2026-12-04 and 2026-12-07)

`python tools/run_offline_tests.py` on Windows 11 with CPython 3.15.2:

- 203 unit tests in `test_*.py`: 196 pass and 7 are skipped by design (six compare against two
  retired copies of the lock tool, one needs a caller's own queue-waiting script). There were 64
  before the lock tool, the run log and the instance lease were added that evening. The run takes
  about 12 minutes and peaks near 700 MB, nearly all of it the lock tool's tests.
- `selftest.py --offline-only`: 40 checks, 40 pass, 0 fail, 0 skip, from the checkout and from an
  installed copy, with no Mod Organizer or game running. While either is running, the five checks
  that write to a fixture MO2 profile skip themselves and the tally is 35 pass, 5 skip. (The write
  helpers themselves are narrower: they ignore a Mod Organizer that belongs to another portable
  instance.)
- No file under a houseCARL or SkyWright checkout was opened by the test processes, with the
  larger suite included. The same held from an installed copy with this repository's `skills`
  folder forbidden too.
- **One timing check failed once in five runs of the larger suite**, in the run log's own tests: a
  check that the test had taken a handle on a child process before the runner stopped it. The
  runner had stopped the tree correctly; the test's reader polled 20 ms too late. The test now
  pauses a quarter of a second before it injects the failure, and the run after that change
  passed. One clean run does not show the race is gone.

**2026-12-07, with the VR runtime selector and the headless-session calls added: no full run was
clean.** There were 216 unit tests then; the 13 new ones (`test_vr_runtime.py`) and every test that
loads the harness passed in all five runs, and `selftest.py --offline-only` passed 40 of 40 in the
four runs made with no game running. Each run failed one or two tests of the lock tool or the run
log, neither of which was changed:

- Runs 1 to 3 were started inside a hold whose lock file was named by a relative path. That makes
  one lock-tool test wait until its 120 s timeout (see [FOLLOW-UP.md](FOLLOW-UP.md), smaller
  items); it passed in both runs started with an absolute path. Run 1 also shared the machine with
  a game launch and failed the run log's timing check described above.
- Runs 4 and 5 failed a sabotage arm of the lock tool's queue-order test, which expects a queue
  with its ordering removed to admit out of order and sometimes sees it admit in order. Alone, it
  failed 1 of 5 repeats here and 1 of 8 on an unchanged export of the previous commit.
- That export passed in full once (203 tests, 40 checks), started with an absolute lock path.

A full run took 7.4 to 9.9 minutes and peaked near 700 MB.

Offline tests cannot validate a running game, a real MO2 instance, OBS or ffmpeg. One unit test
starts and stops a hidden `powershell Start-Sleep` through WMI. The lock tool's and the run log's
tests read the process list, start short-lived `python` and `bash` children and stop them, and one
allocates about 600 MB for a few seconds. The run log's store and the lock's shared folder are
pointed at temporary folders for the run, so the machine's own run history, lock queue, lock settings
and leases are not read or written. Nothing else outside temporary folders is touched.

### The machine lock, the run log and the instance lease (added 2026-12-04)

The left column is what the offline tests show. Each part has since had one evening's use on the
author's machine (2026-12-04); what that showed is in the right column and under the live
validation heading below.

| Part | What the offline tests show | What they do not show |
|---|---|---|
| Lock tool (`idle_lock.py`) | The tests it came with pass after the changes made here: executable-only matching, the queue and its order, the three lanes and `exclusive`, stale slots reclaimed, the small lane's memory cap stopping a real 600 MB child, the queue-time check, disk floors; each with a sabotage arm that turns its test red. New here: heavy programs and exempt paths come from the settings file and an unusable file refuses a hold before it queues; a lock file outside the shared folder is found through its reference | Long use as a machine's lock. On the author's machine it became the lock in use on 2026-12-04 and has carried three small holds and one game-launch hold, through its own path and through a forwarding stub at the old one. Not seen in real use: a heavy hold, a stop at the memory cap or the maximum, a pause during a wait. Seven of its tests are skipped here by design: they need two retired copies of the tool or a caller's own queue-waiting script |
| Run log (`runlog.py`) | The checks it came with pass (lifecycle, refusals, the process-tree runner's deadline stops against real child trees, the history line cap, an append that waits for the lock). New here: placement of the store, and `upkeep()` closing a dead writer's snapshot, removing old event files, compacting an oversized history, and running at most once a day | A store that is months old or shared by many processes for a long time. `upkeep()` was exercised on temporary stores only |
| Harness logging by default | With no setting, a harness wait leaves one record in a temporary store, a refused operation is recorded as a refusal, and `off` records nothing | Seen once against a running game (2026-12-04, below): `launch`, `wait_ready` and `teardown` each left one record with outcome Ok in the default store. A failed or refused wait against a running game has not been logged this way |
| Instance lease | `launch()` takes the lease before it starts anything, refuses under another running process's lease naming it, gives the lease back when the start is refused, adds the started process as an owner, and the lease ends when its owners have gone. With the lease step removed, the second driver is not refused (the test's sabotage arm) | Seen once around a real Mod Organizer (2026-12-04, below). Not seen live: `launch()` itself refusing under another driver's lease (the refusal seen was of `idle_lock.py lease take`), a driver that dies while its Mod Organizer runs, two real drivers racing |

Other Python versions and other Windows versions have not been run from this repository. The harness
uses only the standard library.

## Live validation from this repository

### Session safeguards and smoke driver (2026-12-14)

Windows 11, Skyrim SE 1.7.104 (Steam), SKSE64 2.3.1, DevBench 1.36.0,
portable MO2 2.5.2, OBS 32.1.1 with obs-websocket 5.7.3, FFmpeg
`n8.1.1-7-g3728de467d-20260519`. The installed [smoke driver](../skills/devbench-in-game-testing/scripts/smoke_driver.py)
ran visibly under the game lock. A validation wrapper added process observation,
game-only capture, profile snapshots and an interruption. The example itself
restores the MO2 selection. Callers still own recording and profile-file recovery.

**Two failures led to fixes.** On the first launch, SKSE exited before the health
reply. The harness could verify neither readiness nor shutdown with the parent missing. An independent
process trace identified the game for explicit attachment and shutdown. The
harness now observes an SKSE child of the launched MO2 and checks that the game
was created during the loader's recorded lifetime. On the next launch the
loader lived about 253 ms. Its game started about 36 ms before loader exit.

That second launch completed the world checks and recording, but OBS did not exit
within 45 seconds. Its log showed a websocket close timeout. Plugin shutdown
finished at driver exit. The saved selection was restored separately after exit. The harness now disconnects the checked websocket before asking OBS to
exit. A bounded wait for the peer's response was added after the normal run.

**The normal and interrupted checks both passed.** DevBench reported a Main Menu
block with no loaded player, then acknowledged fresh travel with `queued: true`.
The requested cell matched after settling, the player was alive, and both game
time and the frame counter advanced. The profile had no unique enabled
third-party plugin. The driver checked `Skyrim.esm` in a list of 80 plugins.
The wrapper checked the selected profile and DevBench version separately.

| Check | Normal run | Controlled interruption |
|---|---|---|
| End condition | Driver returned success | Wrapper raised `InterruptedError` during recording. Driver reported that error after cleanup |
| Game-only capture | 16.9 s, 3840×2160 source | 13.7 s, same source |
| File verification | Checked frames after 3 marks, confirmed both sides of 2 distinct transitions, skipped the final mark, +550 ms offset | Same checks and offset |
| Recovery | Game quit in 2 s without force. MO2 and OBS exited | Same result. OBS logged a normal websocket close (1000) |

The decoded frames showed the hall and stairs before the turn and wooden doors
afterwards. Both native screenshots agreed with the recording in each run.
No capture provider was registered. The native images included the HUD and
carried degradation flags. The recording ended at the final mark, so there was no frame to check after it.

The interrupted run also exercised a second process calling `select_profile`
without a write target. The lease guard refused before profile validation.
The first validation wrapper expected a fixture's lease purpose and reported
failure despite the correct refusal. A repeat checked the real purpose and
passed. No competing MO2 launch or abrupt process death was attempted.

After both runs the MO2 settings file matched the startup digest, no lease or
selection backup remained, and all four OBS selection keys matched. The wrapper
separately restored MO2's changes to disabled entries and Skyrim's screenshot
counter, verified all 19 profile file hashes and removed only byte-matched
duplicates of the new screenshots from overwrite. Three existing plugin files
had new timestamps with unchanged content. No save was requested.

### Earlier flat-game validation (2026-12-04)

**Done on one configuration, 2026-12-04:** Skyrim Special Edition `SkyrimSE.exe` 1.7.104 (Steam),
DevBench 1.36.0, Mod Organizer 2.5.2 (a portable instance, launched through its SKSE shortcut), OBS
Studio 32.1.1 with obs-websocket 5.7.3, Windows 11, CPython 3.15.2; a 3840x2160 borderless game with
`bAlwaysActive=1`, launched minimized by the harness. Skyrim VR was measured separately on
2026-12-07, with no headset; see [its own heading](#skyrim-vr-with-no-headset-2026-12-07). Other
game builds and other OBS versions are in the carried-over table.

**The harness has changed since that validation.** Later on 2026-12-04 `launch()` gained the
instance lease (one more PowerShell call, to read the shortcut before starting it), `teardown()`
gained the lease release, and run logging became on by default through the bundled run log. The
table below describes the harness as it was that morning. The evening check covered
launch and teardown. The December 14 checks above used the installed example driver.

**One launch on the changed harness, 2026-12-04 evening:** the same instance and profile, DevBench
1.36.0 (the game build was not read again), under a game-launch hold from the installed lock tool.
`launch()` leased the folder of the Mod Organizer its shortcut starts and added the started Mod
Organizer as an owner. A second process saw one live lease naming the driver and that Mod
Organizer, and its `lease take` was refused with exit 3, naming both. `wait_ready` and
`health_check` passed. `teardown()` reported the lease kept, because the Mod Organizer was still
running; 11 seconds later it had exited and the lease had no running owner. The lease file stays,
marked not live, until the next take reclaims it: a take and a release then succeeded and left no
lease. The selected profile and the profile's files were unchanged afterwards. No screenshot or
recording was made.

The harness validated then differed from the last live-validated source in four places: the settings names
(`DBH_CONFIG`, `DBH_RUNLOG_PY`, `DBH_OBS_VERBOSE`), how the optional run-logging adapter is found,
how `selftest.py` counts a skipped check, and a refusal in `launch()` while any Mod Organizer is
running (added 2026-12-04). The steps are in [FOLLOW-UP.md](FOLLOW-UP.md).

| Check | Versions | Result |
|---|---|---|
| OBS recording, no game: `selftest.py --video-only` from an installed copy, `DBH_CONFIG` set | OBS Studio 32.1.1, obs-websocket 5.7.3, Windows 11 | 13 of 13 recording checks pass: the two refusals, setup, start, three marks, a playable file, marks verified against the file (offset 550 ms, jitter 0 ms), clean close with no crash log. OBS's own profile and scene collection were the user's again afterwards. The recording was of the display (no game was running) and the self-test deletes it, so its picture was not looked at |
| `launch()` refusal while another instance's Mod Organizer is open | MO2 2.5.2 | Refused and created no process, naming the running one. Run against a stand-in shortcut, not a game shortcut |
| Run-logging adapter found through `DBH_RUNLOG_PY` | an existing logger that satisfies the interface | Loaded (`runlog_status()["loaded"]` true). The three launches below left `dbharness.launch`, `dbharness.wait_ready`, `dbharness.wait_loaded` and `dbharness.teardown` runs in its store, all with outcome Ok |
| Harness against a running game: `launch()`, `wait_ready()`, then `selftest.py --skip-danger --teardown` | the configuration above | **Passed on the second try:** 64 checks, 58 pass, 0 fail, 6 skip. The six skips are by design: five profile-write checks that refuse while a game is running, and the deliberate fall left out by `--skip-danger`. The game exited on request, Mod Organizer exited by itself, and no process the run started remained. **First try: the game crashed** 2 min 42 s after it started, in the travel back from the second cell, on the render thread at `SkyrimSE.exe+154BC2B`. That crash was already recorded for this game and DevBench version (see the in-game skill's protocol findings) and has no devbench frame on its call stack. 56 checks had passed; the two after the crash failed. It is not attributed to the harness, and it is not explained |
| Game capture, native screenshot, teardown and restoration | the configuration above | **Passed, one try.** `video_start(allow_display=False)` returned `mode=game` at 3840x2160. A 21 s recording, playable, with five marks verified against the file (offset 550 ms). Frames at two marks were looked at: the hall interior before a 180-degree turn and the doors after it, each carrying the right mark colour and label. One native screenshot, 3840x2160, shows the same view as the recorded frame beside it; DevBench labelled it `nativeFallback`, `formatFromIni`, `hudNotSuppressed`, and the HUD is indeed in the picture. Teardown was clean (4.3 s, not forced); OBS closed with no crash log and with the user's profile and scene collection selected again |
| Restoration after each launch | the configuration above | Mod Organizer's selected profile and its settings file were byte-identical to before each run. With a copy of the profile's files kept at the start of a launch, one line differed afterwards: the game's own screenshot counter in `skyrimprefs.ini`. **Not fully accounted for:** two list files (`modlist.txt`, `plugins.txt`) differed from a hash-only snapshot taken four hours before the first launch. They were rewritten when Mod Organizer and the game started in that launch; no copy of the earlier content existed, so what changed is unknown. The two later launches did not change them |

### Skyrim VR with no headset (2026-12-07)

**One configuration:** Skyrim VR `SkyrimVR.exe` 1.4.15 with SKSEVR 2.0.12, started from a private
copy of the game folder through a portable Mod Organizer 2.5.2 instance's SKSE shortcut; DevBench
1.39.0 with VR Address Library 0.314.0; SteamVR 2.19.6 forced to its own null driver; Windows 11,
CPython 3.15.2, one NVIDIA GPU, a 3840x2160 desktop at 60 Hz. Nobody wore a headset and no picture
was sent to one.

**Two kinds of run, kept apart in the table.** *Night*: a private run script drove the installed
harness as it was on 2026-12-04, passing the port and the executable by hand and editing SteamVR's
settings itself (15 launches). *Day*: three launches through this repository's harness with the
runtime selector and the headless-session calls added that day. The text in the working tree
differs from the text that was launched in comments and docstrings only.

| Check | Run | Result |
|---|---|---|
| `configure(runtime="vr")`, then `launch()`, `health_check()` and `teardown()` with no port, executable or `watch` argument | day, 3 launches | **Passed 3 of 3.** The port came from DevBench's `vr` mirror, the health check confirmed `SkyrimVR.exe` and `vr: true`, the window was left up, and teardown was clean in under 6 s the two times the game was still running. Mod Organizer exited by itself |
| `steamvr_headless_begin()` before the launch, `steamvr_headless_end()` after teardown | day, 3 sessions | **Passed 3 of 3.** The game started SteamVR on the null driver and reached the main menu within a minute; SteamVR exited by itself after the game; the settings file was byte-identical to before each time and the state file was gone. Not exercised live: any refusal, `steamvr_stop()`, ending a session from another process |
| `render=(4028, 3380)`, `refresh=72` | day, 1 session | The null driver logged that render target and 72 Hz, SteamVR named 4028x3380 as the recommended size for the application, and a native capture was 4028x3380 (one eye). GPU utilisation in the same exterior cell at the same frame rate was 41%, against 16% at the driver's own 1512x1680. **The frame rate did not follow `refresh`:** 60.0 frames a second with the driver reporting 90 Hz and reporting 72 Hz, on a 60 Hz desktop |
| A new game by `coc` into an interior test cell, then `coc` to an exterior city cell | day, 3 sessions | Loaded each time and `inspect scene` named the worldspace; 60 frames a second in two sessions. **In the first session SteamVR's compositor ended with an access violation four seconds into the exterior load.** The game went on at about 5 frames a second and, five minutes later, exited without a crash log as a node recording was stopped. The same steps did not repeat either event in the next session. **Causes, read afterwards from Windows' event log and the two crash dumps.** The compositor faulted inside the GPU vendor's Direct3D 11 driver (NVIDIA `nvwgf2umx.dll` 32.0.16.1088, a write through a null pointer), one second after its own log shows the desktop display's audio endpoint leaving and returning three times; Windows had logged a monitor power transition when SteamVR started. The two sessions without a crash have neither line. Likely a display that woke and re-enumerated; one occurrence, so not proven. The game's exit was an abort: the dump holds a C++ exception thrown from `devbench.dll` whose type is `nlohmann::json type_error`, so DevBench 1.39.0 raised a JSON type error it did not catch while stopping a node recording with the compositor gone. The same call succeeded twice in a healthy session |
| Actor reads in the exterior cell | day, 2 sessions | `actor_census()` was complete with `formType` `ACHR` and with `Actor` (69 to 72 actors, the player listed, `count` and `truncated` present). A 12-sample position series per actor through `inspect refs`, Papyrus reads on an NPC (combat and sit state, level, package, an actor value, location, equipped weapon, distance), `inspect nodes`, `inspect inventory` and `actor listIdles` all answered |
| Per-frame node recording (`record start` with `nodes`) | day, 1 session | 187 frames for the player and 201 for an NPC in 3 s each, written to the `.nodes.ndjson` file; the game was unaffected. See the row above for the one exit |
| DevBench's mouse device on a mod's overlay menu (Community Shaders 1.3.6) | day, 1 session | `input device=mouse` `move` with `focusWindow`, then `click`: checkboxes toggled, a feature's panel opened, the menu's save button wrote the changed value to the mod's settings file (and the value put back). A `down`, `move`, `up` drag moved a slider. The menu is drawn only in the desktop window, so reading it took a window capture made outside the harness. **Not shown:** the toggle's effect on the rendered picture. Two captures with one setting differed as much as two with different settings, because a native capture carries the HUD and the scene is animated |
| `inspect draws` | day, 3 sessions | Frames, frame time and object counts per pass answered. With that shader mod loaded, the main pass carried no GPU time and no objects were attributed to the eye's render target |
| The harness's client calls against the VR game: console with captured output, Papyrus calls, a scenario, `wait`, keyboard injection, native captures | night | Passed on the stock null driver. The player walked under an injected key; captures were one eye at 1512x1680 |
| Headset and free camera | night | Pose sequences through `input device=vrTrackedSet` turned and moved the view (35.0 units for 0.5 m on each axis); the free camera drove to a position with zero error. **Not passes:** `camera get` angles did not track the headset (30 degrees of pitch read back as 5.6); `reach` did not converge (38 and 62 units from its target); an injected trigger press reached the game's input events and did not change the player's attack state; the null driver reports the headset at floor height until a sequence sets a pose |
| Saves and bursts | night | `game save` answers 404 on VR (no `SaveGame` on `Game`). `capture burst` is a 404 without a capture provider, as on the flat runtime |
| Other builds | night | DevBench 1.16.1 through 1.39.0 stopped at a message box with VR Address Library 0.195.0 (id 525008 not found); 0.314.0 fixed 1.39.0 and the older builds were not retried. Community Shaders 0.8.7, 1.2.0 and 1.3.6 loaded beside DevBench with every check unchanged; an unofficial build from 2025-09-09 crashed at the main menu with and without DevBench |
| Other runtimes | night | A third-party null driver that adds two controller devices gave the same result on every check (2 launches). OpenComposite with an OpenXR simulator as the runtime started a session, then its compositor lost the D3D device (1 launch, not pursued; the next section has the route that worked) |

**Not covered on VR:** `selftest.py` against the running game, OBS recording, a minimized launch,
a real headset, controllers on the stock null driver (it reports the headset only), a full mod
list, loading a save.

### Skyrim VR through OpenComposite Unleashed and an OpenXR simulator (2026-12-07)

**One configuration:** the game, DevBench, Mod Organizer and machine of the section above, with
OpenComposite Unleashed 5.0.6 (its `openvr_api.dll` and companion files beside the private game
copy's executable, its SKSE plugin and interface files as a mod) and no SteamVR session. Seven
launches, driven by a private run script through this repository's harness with
`configure(runtime="vr")`. **The harness has no call for this route:** putting the files in,
writing the simulator's settings, naming the runtime for the game process and taking it all out
again were the script's. The machine's implicit OpenXR API layers were turned off for the game
process in every run; the route was not tried with them on.

| Check | Launches | Result |
|---|---|---|
| OpenXR runtime: SteamVR's own, with SteamVR on its null driver | 1 | **Failed.** OpenComposite Unleashed created its OpenXR instance, then stopped at its own error box creating the Direct3D device (`createDeviceRes`, 0x80070057). SteamVR had logged that reading the display's identity timed out: with no display it names a graphics adapter that cannot be found |
| OpenXR runtime: OpenXR-Simulator 1.7.1 (`XR_RUNTIME_JSON` for the game process only), its defaults | 1 | **Failed.** The session reached focus and ran 82 frames, then the game crashed creating a texture: the crash the older OpenComposite build gave in the section above. The simulator logged a failure to create the render target for its desktop preview on every frame |
| The simulator with its desktop preview off (`preview_fps` 0 and `SIMXR_AUTOMATION_ONLY=1`) | 3 | **Worked.** Main menu in 18 s, DevBench ready, the headset and both controllers reported, an interior test cell and an exterior city cell loaded, the actor reads of the section above answered, a head pose written to the simulator's command file was read back by DevBench, teardown was clean. 90.0 frames a second at the simulator's default rate, on a 60 Hz desktop; captures were one eye at the simulator's 1280x1400. **One of the three ended early:** the script asked the simulator for a screenshot and the game aborted in that frame. The script no longer asks |
| A headset's size and rate: 4028x3380 an eye, `OPENXR_SIM_REFRESH_HZ=72`, a symmetric 104-degree field of view | 1 of those 3 | 72.0 frames a second in the exterior city cell, a 13.889 ms frame period in OpenComposite Unleashed's log, captures 4028x3380, GPU utilisation 22% with no shader mod loaded |
| The same with Community Shaders 1.3.6 enabled | 2 | **Failed twice.** The game process died at startup, before the main menu. That shader mod alone and OpenComposite Unleashed alone both start |
| Restoration | 7 | After every launch the game copy's `openvr_api.dll` was the stock file by hash, the files the package added were gone, and the Mod Organizer settings file was as before |

**Not covered on this route:** a field of view that matches a particular headset (the simulator
offers ten built-in profiles or a symmetric angle), a hidden-area mask (the simulator does not
implement the visibility-mask call), lens distortion and reprojection, a render size above 4096
a side (the simulator's limit), and OpenComposite Unleashed's own configuration tools, which
were not run. Two shader mods that do start on it are in the next section.

### Two shader mods on both VR routes (2026-12-07)

**One configuration:** the game, DevBench, Mod Organizer and machine of the two sections above,
with Engine Fixes VR 1.26 (its SKSE plugin as a mod and its three root files, the `d3dx9_42.dll`
preloader, `tbbmalloc.dll` and `tbb12.dll`, beside the private game copy's executable) and one
shader mod at a time: Open Shaders 2.26.0 or CSX 3.21.0, each installed as its installer does
for Skyrim VR with its prebuilt VR shader cache. Six launches, driven by a private run script
through this repository's harness. Each mod's generated files were kept out of the other's way
by emptying Mod Organizer's overwrite folder between them.

| Check | Launches | Result |
|---|---|---|
| Open Shaders without Engine Fixes VR, SteamVR's null driver | 2 | **The game ran and the mod did not.** Its log names the missing plugin; DevBench listed no tools from it. The second launch had the plugin but only two of its three root files, and the plugin failed to load (Windows error 126). A booted game and an answering DevBench say nothing about whether a shader mod is active: read `inspect kind=registrants` or the mod's log |
| Open Shaders, SteamVR's null driver | 1 | **Worked.** The mod found DevBench 1.39.0 and registered 22 tools and extensions: `openshaders.feature`, `openshaders.settings`, `openshaders.profiler` and others, the `inspect` kinds `profiler` and `shadercache`, and the capture providers `openshaders` and `openshaders.native`. `openshaders.feature list` gave 57 features, 56 loaded, none marked as lacking VR support. `set` with `Enabled` false and then true on one feature was read back by `get` each time. `inspect kind=profiler` gave frame times (average, p95, p99) and GPU and CPU times per pass. The prebuilt cache was used (3894 hits, no failures). `capture` went through the provider: 3024x1680, both eyes side by side, lossless, HUD included and marked degraded for it |
| CSX, SteamVR's null driver | 1 | **Worked.** No errors in its log; 60.0 frames a second in an interior test cell. It registered nothing with DevBench: its release build has its DevBench bridge compiled out, as its build manifest says. With no provider, `capture` is a 404 unless `allowNative` is passed |
| Open Shaders, OpenComposite Unleashed 5.0.6 on OpenXR-Simulator 1.7.1 (preview off) | 1 | **Worked.** The same tools registered; 89.9 frames a second in an exterior city cell at the simulator's 90 Hz; the profiler answered; a provider capture was 2560x1400 (both eyes); teardown clean |
| CSX, the same route | 1 | **Worked.** 90.0 frames a second in the same cell, no errors in its log, a native capture, teardown clean |

**What these do not say.** Every frame rate above is the pacing limit of its route, so none
ranks the two mods. Both upscale by default (each rendered 852x932 an eye for a 1280x1400
display), so a comparison must set the upscaler first. Why Community Shaders 1.3.6 died on the
simulator route earlier the same day is still unknown: these launches differ from that one in
the shader build and in having Engine Fixes VR, and neither was isolated. CSX rewrote two files
of its prebuilt cache inside its own mod folder during these launches.

## Carried over from the source (not re-measured here)

| Component | What the source records | Status here |
|---|---|---|
| **Operating system** | Windows only. Launch goes through WMI and PowerShell; process and window handling use Windows APIs | Offline tests run on Windows 11 |
| **Skyrim Special Edition** (flat) | Every dated measurement names `SkyrimSE.exe` 1.7.104 | Carried over; 1.7.104 (Steam) live-validated here 2026-12-04 and 2026-12-14 |
| **Anniversary Edition, GOG** | DevBench treats SE and AE as one flat runtime on port 8920. The source records no measurement that names an AE or GOG build | **Unverified** |
| **Skyrim VR** | Not established in the source: its defaults assumed the flat game, and the minimize-on-launch finding excludes VR | **Headless only, one configuration** (1.4.15 on SteamVR 2.19.6's null driver, 2026-12-07, above): select it with `configure(runtime="vr")`. The same game also ran through OpenComposite Unleashed 5.0.6 on an OpenXR simulator, set up outside the harness (above). A session with a real headset, OBS recording and `selftest.py` on VR are unmeasured |
| **Skyrim LE** | Not supported by DevBench as documented | Unsupported |
| **DevBench** | API reference transcribed and measured at 1.16.1 (2026-09-05), re-checked at 1.32.0 (2026-10-28); checked in depth at 1.36.0 (2026-11-13); 1.39.0 passed a smoke (2026-11-23). Per-frame node recording was exercised on VR with 1.39.0 (2026-12-07); the `actor` node and run-in-place calls added in 1.34–1.39 are untested. Port discovery from the `%LOCALAPPDATA%` mirror needs 1.18.1+ | Carried over; 1.36.0 live-validated here 2026-12-04 and 2026-12-14. `GET /api/tools` on the installed version is the authority |
| **Mod Organizer 2** | Profile helpers written against 2.5.2 behaviour (it re-enables a disabled plugin that an enabled plugin needs). Launch is through an MO2 shortcut (`.lnk`), started outside the caller's job object | Carried over; launch, profile selection and its restoration live-validated here on 2.5.2, 2026-12-04 and 2026-12-14 |
| **SKSE** | Required by DevBench | SKSE64 2.3.1 on Skyrim SE (2026-12-14) |
| **OBS Studio** | Written against OBS 32.1.1 and obs-websocket 5.7.3 (read 2026-09-03). obs-websocket 5 is bundled with OBS 28 and later; no version other than 32.1.1 is recorded as run | Live-validated here on 32.1.1 with obs-websocket 5.7.3, 2026-12-04 and 2026-12-14. Other versions unverified |
| **FFmpeg** | Required to read frames and verify marks | `n8.1.1-7-g3728de467d-20260519` (2026-12-14) |
| **Capture hardware** | Defaults suit one machine: a 3840x2160 game encoded at 1920x1080 with `nvenc_hevc` (NVIDIA). `x264` is the encoder that works anywhere | Set `video.canvas` and `video.rec_encoder` for your machine |

## Known limitations

- **Live coverage is version-specific.** Flat-game and headless VR observations are recorded
  separately. One flat-game launch crashed during cross-cell travel. The cause remains open.
- **A driver can only follow an observable process chain.** If a loader exits before the
  first observation, verify the game independently before any approved attachment. A wait
  can end early on a recorded process exit. Before identification, the deadline still applies.
- **OBS control is local to one driver.** The current ownership check uses the process handle
  and a local IPv4 TCP connection. Recovery after driver exit is manual.
- **A launch needs every Mod Organizer closed**, including one that belongs to another instance.
  `launch()` refuses otherwise; see the autopilot skill's protocol findings.
- **The instance lease is cooperative.** A second process's profile request was
  refused during a live session. Other programs can bypass the lease. Racing launches
  and a driver dying while MO2 runs still need live validation.
- **The machine lock orders only the sessions that call it**, and only those that call the same
  copy's queue: every copy of `idle_lock.py` from this collection shares one per-user folder, but an
  older copy kept elsewhere with its own queue folder is a separate queue until it is replaced.
- **The run log's store grows until its upkeep runs**, which happens when a run finishes and a day
  has passed since the last upkeep. A machine where no run ever finishes cleanly is not bounded.
- **Windows only.** Written for the flat SE runtime; the VR runtime has a selector and a headless
  session, measured on one configuration.
- **A headless VR session measures the renderer, not a headset.** On SteamVR's null driver the
  frame rate is paced by the desktop monitor, whatever refresh rate the driver reports. Through
  OpenComposite Unleashed on an OpenXR simulator it followed the simulator's clock (72.0 and 90.0
  measured), but the harness does not set that route up, it crashed with the simulator's preview
  or screenshot in use, and it did not start with Community Shaders 1.3.6 loaded (Open Shaders
  2.26.0 and CSX 3.21.0 did). Neither route
  has lens distortion or a hidden-area mask, and neither has a particular headset's field of
  view, so the pixel count per eye can match a headset's while the visible scene and the
  compositor's work do not. A capture is one eye.
- **Some helpers still assume the flat game on VR.** The profile ini helpers (popup preflight and
  quieting) look for `skyrim.ini`, and a VR profile's file is `skyrimvr.ini`; the OBS capture
  source matches `SkyrimSE.exe` unless `exe_match` is set. Found by reading, 2026-12-07; neither
  was run on VR.
- **A headless VR session edits a file that belongs to the user**: SteamVR's settings. It is
  restored byte for byte by `steamvr_headless_end()`; a driver that dies in between leaves the
  state file from which a later process can restore it.
- **SteamVR's compositor crashed once in three headless sessions**, in the GPU vendor's Direct3D
  driver just after the desktop display re-enumerated (the likely cause; one occurrence). The
  game does not stop when it does. Have the display awake before an unattended session, and
  check `steamvr_running()` for `vrcompositor.exe` before trusting a frame rate.
- **The camera readback prediction tool is not here.** The screenshot skill mentions `shotplan.py`, a
  SkyWright tool that predicts a camera readback per shot. Without it, compute the prediction from the
  contract in `skills/devbench-screenshots/references/camera-and-capture.md`.
- **Two skills the documents point to are not in this collection**: `visual-test-designer` (designing
  image comparisons) and a Papyrus signature reference. The procedures say what to do without them.
- **`skills/devbench-screenshots/evals/eval_set.json` has never been run.** It is an archived trigger
  evaluation set; its recall and specificity are unmeasured.
- **Findings cite measurements whose evidence is not published.** Each finding states what was measured
  and when; the frames, recordings and run folders behind it are the author's private material.
- **One state file is shared machine-wide**: `%LOCALAPPDATA%\dbharness\obs-session.json`. Two copies of
  the harness on one machine (this one and an older in-fork copy) read and write the same file. Give
  OBS one owner at a time.
- **A run log that fails to load is silent by default.** Run logging then stays off; call
  `runlog_status()` when a run's timing record is required.
- **The harness is not a package.** Drivers import `dbharness.py` by path from the skill's `scripts`
  folder. There is no versioned API beyond `scripts/consumer_surface.json`.
