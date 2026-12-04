# OBS game acquisition

**Class:** LIVING operational reference for `../scripts/dbharness.py`.

Use the harness-owned OBS profile and collection, with the configured game's executable.
Keep one recording owner and register cleanup before startup: an exception can follow creation
of OBS resources. Do not change a running user's collection or adopt unrelated output.

## Select and check the window

`video_start` now queries OBS's live `window` property list on every required-game start.
It ignores disabled/missing entries, other executables and the known `D3DProxyWindow` helper.
Exactly one eligible item must remain. Multiple candidates, including duplicate identical
selectors, refuse startup; the saved source title is never authority for choosing one.

If there are multiple legitimate game windows, inspect the retained inventory and pass the
exact chosen `itemValue` through `video_configure(window_match=...)` or `video.window_match`
in the local harness configuration. The choice must still be present, enabled and unique at
the next start. An empty string clears an explicit choice. Do not guess a title or synthesize
an OBS selector: its title, class and executable components have their own escaping.

The helper disables capture while selecting, applies window mode and executable priority,
copies the exact live selector, and reads every changed setting back before enabling capture.
It waits for the disabled source's dimensions to reach zero before changing settings, then
requires three seconds of continuously positive dimensions within the configured hook allowance.
This separates source shutdown and startup; transient acquisition is not accepted as stable.
It still does not prove usable content or guarantee that capture continues afterward.
Compatibility hooking (`anti_cheat_hook`) defaults to true, as in OBS. A project can explicitly
set `video_configure(anti_cheat_hook=False)` or the corresponding local configuration Boolean.
The helper does not alternate hook strategies or restart the game automatically.

Each attempt writes `video-acquisition.json` beside its output, including the inventory,
previous settings, requested settings, readback, shutdown/acquisition samples and any refusal. A subsequent
start in the same directory rotates the earlier acquisition record to a numbered file.
Use separate directories for smoke and research recordings to keep their evidence easy to join.
`DBH_OBS_VERBOSE=1` adds OBS's verbose logging flag when the helper launches it.

## Canvas, encode size and encoder

The defaults suit one machine: a 3840x2160 game, encoded at 1920x1080 with `nvenc_hevc`.
Set `video.canvas` to the game's resolution (`[2560, 1440]`), and on a machine without an
NVIDIA GPU set `video.rec_encoder` to an OBS simple-output encoder it has: `x264` works
anywhere, `amd_hevc` on AMD, `qsv` on Intel. `video.output` defaults to the canvas at most
1080 lines high with its aspect kept. Run `video_setup()` with OBS closed after any change.
OBS replaces an encoder the machine lacks with `x264` when it loads the profile; `video_start`
refuses that case by name rather than recording with an encoder nobody chose. A game that is
not the canvas size is scaled to fit inside it, aspect kept. Only the 4K NVIDIA defaults have
been recorded live; other canvases and encoders are covered by the offline tests only.

## Establish usable footage before measuring

1. Establish the experiment's game readiness independently: correct process/scene, completed
   main-thread query, advancing frames/time and an opened native baseline. Health fields must
   come from the endpoint that actually supplies them; a synthetic fake is not API documentation.
2. Start a short recording with `video_start(..., allow_display=False, require_capture=True)`.
   These are also the defaults. Keep the tested area in view and capture a small, identifiable
   transition using the existing camera/subject protocol. Mark each observed state.
3. Stop the recording. Read the marks with `video_marks_from_log`, verify them from the actual
   file using `video_verify_marks`, map observation times with the calibrated offset through
   `video_ms_at`, then extract frames with `video_frame`.
4. Open the decoded frames: identify the game, test area and actual transition. Source dimensions,
   successful decoding and brightness do not prove content. Do not start dependent measurements
   until this review passes. Preserve the native pictures separately from the video witness.
5. Continue in the same game and recording-owner process, using a separate research output
   directory. Stop/verify each recording, close owned applications, restore the user's OBS
   selection and the experiment's profile/config snapshots. Required exact scene-file restoration
   belongs to the driver's snapshot/cleanup contract; `obs_close` restores the user's selection,
   not a byte-for-byte snapshot of the harness collection.

Explicit `allow_display=True` retains labelled desktop fallback after a selected game source
fails to produce a frame. It cannot bypass missing/ambiguous game-window selection. The existing
OBS-only test lane uses both `allow_display=True, require_capture=False`: it skips game selection
and reports `display` or `none`. Neither is evidence for a game experiment.

## Basis and limits

Executable matching does not mean one candidate: a game process can own both a rendering window
and a proxy. A stale saved title can steer selection toward the proxy because executable priority
still ranks titles. Exact live selection recovered recording in a local investigation. Neither
that recovery nor compatibility hooking identifies a universal failure cause. Store exact local
settings, recordings and subsequent contrary findings in the project's protocol-history index.
Search that experience before changing this protocol.

Source contracts: [OBS window selection and escaping](https://github.com/obsproject/obs-studio/blob/32.1.1/libobs/util/windows/window-helpers.c),
[game-capture settings and defaults](https://github.com/obsproject/obs-studio/blob/32.1.1/plugins/win-capture/game-capture.c),
[obs-websocket request/response schema](https://github.com/obsproject/obs-websocket/blob/5.7.3/docs/generated/protocol.md).

Run `python -m unittest -v test_obs_capture` in the skill's scripts directory. These tests drive
the real startup code with OBS/network/time boundaries replaced. They cover wrong/ambiguous
selection, silent settings failures, missing frames and retained evidence. Live hardware
validation still requires an authorized smoke recording; offline success grants no launch.
