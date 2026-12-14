---
name: devbench-screenshots
description: "Take and read in-game screenshots through DevBench `capture` — providers vs native, the required `checkpointId`, freecam, RADIAN camera angles, and `golden`/SSIM instead of reading a 4K frame. Use when a test needs a picture, a frame shows the wrong thing, or you're about to drive `camera` or `capture`, and before trying to screenshot anything that moves (a burst, an animation, a fall): motion is read from the recording. Load before the first shot — a camera verified by its readback aims somewhere else."
---

# DevBench Screenshots

## What this skill does

Capture, compose and inspect game frames that can be joined to DevBench state observations.
Use `devbench-in-game-testing` for the experiment and `skyrim-autopilot` for lifecycle work.

The derivation of these protocols is in [protocol findings](references/protocol-findings.md).
Before modifying a protocol, **search that reference first** and read the applicable findings
and limitations. Detailed call shapes and planning arithmetic live in
[camera and capture](references/camera-and-capture.md); load the relevant section on demand.

## First step

Query `capture kind=providers` before choosing the capture path. Record which path is used:
a registered provider supports its advertised comparison features; an empty list requires the
explicit native path or an authorized fallback. Native frames are useful images, but carry HUD
and degradation metadata. Do not use their built-in `passed` as a measurement verdict.

## Workflow

### Set the evidence contract

For deciding what an image comparison can prove, use the `visual-test-designer` skill (separate,
not part of this collection) before choosing its region, masks or tolerances. Ordinary capture uses the procedure here.

Follow the project's capture/read/retention policy. Capture before/after an arm and during it
when needed; read the baseline, unexpected results and images supporting new engine claims.
Keep raw frames unchanged. A crop or brightened derivative is a reading aid and must be labelled.
High and top-down views flatten height: a ledge reads as a texture edge. A claim about where an
actor can walk, stand or be blocked needs at least one view taken at the subject's height. A failed
trial is read from its pictures before it is scored as noise (`devbench-in-game-testing`, "Diagnose
every failed trial from its pictures").
Pixel statistics can select frames for inspection; they cannot establish what application or
object the frame shows. Golden/region scores require a validated reference and an instrument
check on this capture path before they can decide anything.

For a test that compares or keys pixels, use a flat backdrop by default where the cell allows it
(cell fog behind the subject; [camera and capture](references/camera-and-capture.md#flat-backdrop)),
and say in the contract why when it is not used.

Join image and state by checkpoint, run, camera mode, subject identity and time/frame. Declare
which pixels can support a shape-level conclusion. Overlapping crop boxes are not independent
shape labels; an invisible rear shape behind a drawn front shape contributes no visible pixels.
Use matched references at every scored scope and refuse inadequate contrast, drift, changing
backgrounds or mismatched states. Retain PARTIAL and UNASSESSED outcomes when needed.

### Compose and drive the camera

- Plan from the arm's load order and current runtime subject positions. Use an existing shot
  planner's worklist where available; share the same poses between render and live capture.
- Check framing at the actual game's FOV/aspect, eye clearance and floor/storey. Depth probes miss
  alpha-blended surfaces; verify the baseline visually even when planning passed.
  `fDefaultWorldFOV` is the horizontal angle at a fixed 16:9 base, so the vertical angle follows
  from the setting alone: RECALCULATE for a changed setting or resolution rather than re-measuring.
  **The setting is 80 when no profile INI names it (Skyrim SE), not 65.** Read the profile's INIs, or
  query `getini "fDefaultWorldFOV:Display"`, before turning a framing into a camera distance: a
  portrait planned at an assumed 65 came out 31% taller than intended, mid-chest instead of
  collarbone (2026-11-24).
  The rule, its evidence and what still needs measuring are in
  [the projection rule](references/camera-and-capture.md#the-projection-rule).
- **A station chosen by rule is checked before it is rendered, not after.** Four defects of one
  offline station rule each produced views no player can have, and each is a one-line check on
  the pose file: a camera aimed at a tall subject's *centre* from close by looks at the ground
  (aim level — look-at height equal to eye height — and publish eye and look-at so pitch can be
  computed); walkable mesh covers riverbeds, so test the eye against the water surface; a cell
  that reports "no water height" while flagged as having water inherits its **worldspace's
  default** (the stored value is a no-value sentinel), so resolve that first and treat "could not
  determine" as a refusal, never as dry; and the walkable mesh is not the collision surface, so
  take the eye from the physical floor. When the live landing settles somewhere else, re-render
  from the settled eye before trusting any region cut from the offline render.
- Close doors needed for the planned view with a checked postcondition. Movable subjects can
  settle at load; plan those from live positions after the load-time measurement.
- **Before photographing actors, decide whether their AI should be off, and turn it off when it
  could move them out of the frame.** Console `tai` with nothing selected stops NPCs travelling
  through the world but keeps their idle motion; `tai` on one selected NPC (stateless form
  `"<formid>".tai`) stops all of that NPC's motion. Both are toggles, so log each one and restore it.
  Keep AI on, and say so, when the motion is the subject (an idle stance, an animation set).
- **Know which side of an actor the camera will see before the shot, from its head bones.** Take the
  world yaw of the vector from `NPC Head [Head]` to `NPCEyeBone` (`NetImmerse.GetNodeWorldPositionX/Y/Z`;
  0 faces +Y, clockwise, the camera-yaw convention), compare it with the camera's bearing, and record
  the predicted aspect with the frame. `ObjectReference.GetAngleZ` is not enough: an actor set to
  heading 0 and then disabled and enabled came back at 221.5 and was photographed from behind, and
  on an actor whose AI is off a later `SetAngle` changes what `GetAngleZ` returns WITHOUT turning the
  body, so the heading read 0.0 over the back of a head (2026-11-24, five launches). Refuse a shot
  whose bone yaw is off the planned side.
- **To hold a head still, turn that actor's AI off; the global `tai` does not.** `Actor.EnableAI(false)`
  (a set, readable with `IsAIEnabled`) and console `"<formid>".tai` both work and survive
  Disable/Enable. Frozen and then disabled and enabled, a subject's head read 0.0 degrees off its body
  at every reading; under the global `tai` alone two subjects' heads swung between +13 and -8 degrees
  across the readings of one portrait pair. Aim the actor BEFORE its AI goes off, or rebuild its 3D
  (Disable/Enable) after `SetAngle`: see the bullet above for what happens otherwise.
- Move the player body near the scene on a valid floor before flying the camera. Body location
  affects streaming, lighting and dialogue; record body position separately from the camera.
- Enable freecam and poll its `freeCam` flag before driving. Convert pitch/yaw to **radians**.
  Yaw zero is +Y, clockwise positive; positive pitch looks down. Use the schema's actual keys.
- Commands are applied faithfully. Read `camAngles` in the readback first: on DevBench 1.25+ a
  free camera DevBench owns reads back `"freeCameraState"`, the driven radians exactly; compare
  those with the command. A `"worldEuler"` readback (any other camera state, and every readback on
  1.24 or older) is a different parameterization of the same
  orientation, so compare it against a prediction of itself and never against the commanded
  angles. `camPitch` is zero at yaw 90 for every pitch, and both keys are absent near the
  singularity rather than zero. `shotplan.py devbench` prints the expected readback per shot
  (`shotplan.py` is an optional SkyWright tool; without it, compute the prediction from the contract linked below).
  See [the command/readback contract](references/camera-and-capture.md#the-commandreadback-contract).
- Still verify composition by what the image shows, and recheck the required pose components
  near capture time: a guard that passes is not pixel registration.
- Keep the subject in view throughout recording; re-drive after input or station changes.
  Disable player-camera vanity when filming with freecam off.
- For ambient NPC subtitles, use first-person footage with the body near the speakers.
  Freecam can suppress the subtitles. Hold camera mode/body position as explicit test factors
  when they could affect the phenomenon; do not assume freecam preserves occlusion state.

### Capture and inspect

**Motion comes from the recording, not from timed screenshots.** Particle bursts, animations,
falls, swings and anything else kinetic are documented and measured from the OBS recording's
frames (ffmpeg extracts them at the full frame rate). A native capture returns well after the
request, and its on-screen notice delays the next clean frame, so a short effect can happen
entirely between two shots
([finding](references/protocol-findings.md#image-scoring-and-footage)). Use native captures for
stills, silhouettes and poses at rest. Use them for motion only when the measurement needs
fidelity the recording cannot give, and say why. Write the frame-extraction method (frames,
mask, units, extent) before reading values from the video.

Use a unique run directory and `checkpointId` per observation. Preserve the JSON sidecar and
raw path, frame counter, cell, camera mode and state correlation. A missing/stalled frame or a
failed capture refuses dependent scoring; record the reason before teardown.

Read the sidecar first for scene mismatch, missing fields, timing and degradation. Then open the
baseline or surprising frame and check: correct application/cell; camera outside solid geometry;
subject visibly framed; appropriate lighting; no obstructing HUD/modal; actual actor pose.
Missing sidecar evidence is unknown, not an implicit successful check.

For video, use the confirmed project policy and DevBench's owned OBS lifecycle. Inspect actual
game content and a representative transition, verify marks from the file, and correlate it to
the checkpoint before delivering a clip. A nonzero source size, bright region or successful
decode cannot detect footage of another application. Keep earlier successful recordings as
baseline evidence when investigating a capture regression.

## Verification

- Evidence and telemetry describe the same run, subject, camera mode and state.
- The baseline was opened and its contents identified; the tested area remains in the clip.
- Native degradation is labelled; adjusted images are separate from scoring originals.
- Every quantitative interpretation has matched references and a demonstrated failure case.
- Missing content, contrast, correlation or required footage is reported as unassessable.

## Notes

Provider availability, output resolution, FOV and camera behaviour can depend on installation
and version. Recheck the relevant capability when the environment changes. The current
`/api/tools` schema takes precedence over the [API details](references/camera-and-capture.md).
