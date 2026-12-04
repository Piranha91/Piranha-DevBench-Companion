# Support: what was verified, and where

**Class:** LIVING. This page separates three kinds of claim. Keep them separate when updating it.

1. **Offline tests** run from this repository with no game. They show that the code parses real reply
   shapes, refuses what it should, and edits fixture files correctly.
2. **Live validation from this repository**: a game launched and driven by the harness as it is here.
3. **Live observations carried over from the source**: measured with the harness before it was moved
   here, at the dates given. They are the reason the procedures say what they say. They are not a
   validation of this repository's copy.

## Offline tests (verified 2026-12-04)

`python tools/run_offline_tests.py` on Windows 11 with CPython 3.15.2:

- 64 unit tests in `test_*.py`: pass.
- `selftest.py --offline-only`: 40 checks, 40 pass, 0 fail, 0 skip, from the checkout and from an
  installed copy, with no Mod Organizer or game running. While either is running, the five checks
  that write to a fixture MO2 profile skip themselves and the tally is 35 pass, 5 skip. (The write
  helpers themselves are narrower: they ignore a Mod Organizer that belongs to another portable
  instance.)
- No file under a houseCARL or SkyWright checkout was opened by the test processes. On 2026-12-03
  the same held from a copy installed outside any checkout, with this repository's checkout
  forbidden too (62 tests then; two were added on 2026-12-04 with the launch guard).

Not covered offline: anything that needs a running game, a real MO2 instance, OBS, or ffmpeg. The
offline selftest reads the machine's process list (to decide the five checks above) and one unit test
starts and stops a hidden `powershell Start-Sleep` through WMI. Nothing else outside temporary folders
is touched.

Other Python versions and other Windows versions have not been run from this repository. The harness
uses only the standard library.

## Live validation from this repository

**Done on one configuration, 2026-12-04:** Skyrim Special Edition `SkyrimSE.exe` 1.7.104 (Steam),
DevBench 1.36.0, Mod Organizer 2.5.2 (a portable instance, launched through its SKSE shortcut), OBS
Studio 32.1.1 with obs-websocket 5.7.3, Windows 11, CPython 3.15.2; a 3840x2160 borderless game with
`bAlwaysActive=1`, launched minimized by the harness. Nothing else is covered:
see the next section for Skyrim VR, other game builds and other OBS versions.

The harness here differs from the last live-validated source in four places: the settings names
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

## Carried over from the source (not re-measured here)

| Component | What the source records | Status here |
|---|---|---|
| **Operating system** | Windows only. Launch goes through WMI and PowerShell; process and window handling use Windows APIs | Offline tests run on Windows 11 |
| **Skyrim Special Edition** (flat) | Every dated measurement names `SkyrimSE.exe` 1.7.104 | Carried over; 1.7.104 (Steam) live-validated here 2026-12-04 |
| **Anniversary Edition, GOG** | DevBench treats SE and AE as one flat runtime on port 8920. The source records no measurement that names an AE or GOG build | **Unverified** |
| **Skyrim VR** | Not established. `health_check(expect_vr=)` can assert the runtime and the process lists include `SkyrimVR.exe`, but the defaults assume flat: executable `SkyrimSE.exe`, DevBench's `se` runtime-file mirror, port 8920. DevBench's VR-only features are marked untested in the API reference, and the minimize-on-launch finding excludes VR | **Unsupported until validated**; pass the port, executable and `expect_vr` explicitly if you try |
| **Skyrim LE** | Not supported by DevBench as documented | Unsupported |
| **DevBench** | API reference transcribed and measured at 1.16.1 (2026-09-05), re-checked at 1.32.0 (2026-10-28); checked in depth at 1.36.0 (2026-11-13); 1.39.0 passed a smoke (2026-11-23). The `actor` node, run-in-place calls and per-frame node recording added in 1.34–1.39 are untested. Port discovery from the `%LOCALAPPDATA%` mirror needs 1.18.1+ | Carried over; 1.36.0 live-validated here 2026-12-04. `GET /api/tools` on the installed version is the authority |
| **Mod Organizer 2** | Profile helpers written against 2.5.2 behaviour (it re-enables a disabled plugin that an enabled plugin needs). Launch is through an MO2 shortcut (`.lnk`), started outside the caller's job object | Carried over; launch, profile selection and its restoration live-validated here on 2.5.2, 2026-12-04 |
| **SKSE** | Required by DevBench; no version recorded in the source | Unrecorded |
| **OBS Studio** | Written against OBS 32.1.1 and obs-websocket 5.7.3 (read 2026-09-03). obs-websocket 5 is bundled with OBS 28 and later; no version other than 32.1.1 is recorded as run | Live-validated here on 32.1.1 with obs-websocket 5.7.3, 2026-12-04; other versions unverified |
| **FFmpeg** | Required to read frames and verify marks; no version recorded | Unrecorded |
| **Capture hardware** | Defaults suit one machine: a 3840x2160 game encoded at 1920x1080 with `nvenc_hevc` (NVIDIA). `x264` is the encoder that works anywhere | Set `video.canvas` and `video.rec_encoder` for your machine |

## Known limitations

- **Live validation covers one configuration**, as above: three game launches on one day, one of
  which ended in a game crash that is recorded but not explained.
- **A dead game is noticed slowly in one place.** After that crash `goto_cell` waited through three
  full cell-load timeouts, 8.6 minutes, before failing; see [FOLLOW-UP.md](FOLLOW-UP.md).
- **A launch needs every Mod Organizer closed**, including one that belongs to another instance.
  `launch()` refuses otherwise; see the autopilot skill's protocol findings. Two sessions that
  share one instance still have to take turns: nothing here stops a second one from starting that
  instance's Mod Organizer while the first one's game is running.
- **Windows only**, and written for the flat SE runtime.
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
- **An adapter that fails to load is silent by default.** Run logging then stays off; call
  `runlog_status()` when a run's timing record is required.
- **The harness is not a package.** Drivers import `dbharness.py` by path from the skill's `scripts`
  folder. There is no versioned API beyond `scripts/consumer_surface.json`.
