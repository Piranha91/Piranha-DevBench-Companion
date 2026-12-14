# Screenshot protocol findings

**Class:** LIVING evidence guide. Search before modifying camera/capture protocols. Current
operations are in `../SKILL.md` and [camera and capture](camera-and-capture.md). Exact local
measurements and original frames remain in the project's dated research; prior wording is in git.

## Camera and subject identity

- Correct separation and scene-state logs accompanied a frame of exterior masonry: a guessed
  camera was inside geometry on the wrong storey. This motivates planning plus an opened baseline.
- Driven angles matched registered game/render frames, while Euler readback changed sign by
  bearing and collapsed pitch at some yaws. A single sign correction did not work. The free
  camera remained static during the idle control, so vanity did not explain that discrepancy.
  **Resolved 2026-09-09 from source.** The bearing-dependent sign is a branch in the engine's own
  approximate arctangent, and the collapsed pitch is the yaw-90 case of the same decomposition.
  Commands are applied faithfully; the readback is a different parameterization of the same
  orientation, and it is predictable exactly. The conventions and the predictor are in
  [the command/readback contract](camera-and-capture.md#the-commandreadback-contract).
- Papyrus player `SetAngle` returned valid void success while a first-person view stayed put, in
  one run. **Not reproduced.** Three later launches turned the player with it -- from a never-aimed
  player, after a teleport, and with the same argument shape -- the reference angle and the camera
  both landing on the prediction. The original run's first call also commanded yaw 0 to a player
  already at yaw 0. Two properties DID reproduce: the player ignores the call's pitch argument
  (only yaw applies; the console form sets pitch), and a STAT reference did not turn at all. Treat
  the original observation as unexplained, not as a property of the call, and keep verifying the
  effect: a void return is not a postcondition and a console `queued:true` is not either.
- A distant player body left a correctly framed interior unlit and ambient subtitles absent.
  Moving the body restored lighting. Body and camera positions must be recorded independently.
- A matched first-person/freecam test suppressed ambient subtitles under freecam. This is
  evidence about ambient lines on the measured setup, not all dialogue or every rendering system.
- Player-camera vanity and mouse input during freecam have moved the view away from the test.
  Re-park when needed; filming the player's back did not document the obstacle arms.
- Package-free NPCs left with AI on wandered a small interior and turned to face the player, so
  portraits aimed at their recorded position and angle caught backs and empty corners
  (2026-10-28, face-swap test). Operating note: `tai` with nothing selected stops
  travel but not idle motion; `tai` on a selected NPC stops all its motion. Decide AI state before
  every actor capture.
- A save made while DevBench's free camera was on restored a free camera on load that DevBench
  refused to adopt (HTTP 409, "free camera was not activated by devbench"); every later drive
  missed and the frames were uniform (2026-10-28, all reload and fresh-load passes of one test).
  Release the free camera before a save or cell change; after a load that returns 409, toggle the
  restored camera off with `tfc` once and take it again. A near-uniform frame is a failed capture.

- Actor facing and head pose for portraits (2026-11-24, NPC2 bench, four vanilla NPCs spawned in
  QASmoke, five launches). Head direction
  was read as the world yaw of `NPC Head [Head]` -> `NPCEyeBone`; a frozen, re-enabled subject reads
  0.0 against its body, so the reading needs no offset. Under the global `tai` alone the head kept
  moving (+13 to -8 degrees across three readings, the same on two subjects, so an idle animation
  rather than tracking). With that actor's AI off (`Actor.EnableAI(false)` or `"<formid>".tai`) it
  held 0.0. `SetAngle` on an AI-off actor changed `GetAngleZ` but not the body until the 3D was
  rebuilt: one subject read heading 0.0 while its head bones read -138.5, and the frame showed the
  back of its head. One NPC (Alvor) came back from every Disable/Enable at heading 221.527, frozen
  or not; cause unknown. Whether an NPC head-tracks the player under the global `tai` was NOT
  assessed: `protect_body` turns detection off, and with it off an unfrozen head did not follow the
  player at 200-320 u in either AI state.

## Planning limitations

- A no-INI FOV fallback differed from the queried live setting. Separately, planner profile-read
  arguments were not forwarded to its renderer, which read another configured instance. Actual
  child arguments and runtime settings distinguished these from geometry failures. Keep fallback
  assumptions explicit and verify the producer/consumer target, not just the front-end options.

- A portrait distance was computed from an ASSUMED setting of 65 on a profile whose INIs name no FOV
  (2026-11-24, NPC2 bench, a second MO2 instance, SE, 3840x2160). The planned frame was
  48.8 u tall at 68 u; the rule at the real setting of 80 gives 64.2 u, and the frames ran from
  mid-chest, not the collarbone. Checked afterwards three ways, all agreeing with
  [the projection rule](camera-and-capture.md#the-projection-rule): no FOV key in any profile INI;
  `getini "fDefaultWorldFOV:Display"` through captured console answered `80.00` (DevBench 1.39.0);
  and a pinned-camera rotation fit gave 79.9 deg horizontal (5 and 10 deg yaw) and 50.53 deg
  vertical (5 deg pitch) against the rule's 80.000 and 50.524 (launch 4). The rule was right and already written
  down; the failure was computing before reading it. The repeating stone wall of QASmoke gave
  false patch matches at the frame edges, which the per-patch agreement check exposed.

- A square planning render and the game's wide frame differed enough to crop a subject.
  Derive FOV/aspect from the active INIs and check the actual frame. A calibration is scoped
  to the measured setup; do not turn a fitted angle into a universal default.
- Even with the queried live FOV value, a planner's horizontal-at-base-aspect model produced
  a wider vertical view. A single-view edge/scale fit favoured horizontal FOV at the actual
  widescreen aspect. **That fit was itself wrong, and the way it was wrong is the lesson.** It
  matched every 16:9 frame to 0.005 deg and failed the moment the output aspect changed: the
  vertical angle turned out not to move with the aspect at all. A single output aspect cannot
  identify the base aspect, exactly as a single assumed setting could not identify it the first
  time. Two aspects settled it; the rule and its evidence are in
  [the projection rule](camera-and-capture.md#the-projection-rule).
- A raster count belongs to the projection and resolution that produced it, whether or not the
  subject stayed hidden. Rerender at the qualified projection before a matched pixel comparison.
- Open doors blocked rays that passed their stored closed pose. Low cameras sat inside
  furniture missing from the planning arm's records. Plan against the arm's own state and
  validate runtime doors, eye clearance and storey.
- Physics moved unsupported items before ordinary station setup began. Plan movable subjects
  from load-time runtime positions, not their edited placement record.
- Depth probes omit alpha-blended geometry that does not write depth. `HasLOS` measures actor
  awareness and has disagreed with raster depth; neither is a substitute for the other.
- Parallax made a raised object appear floor-supported. An explicit aim-height marker and
  additional view distinguished it. Dark thumbnails have likewise hidden visible actors.

## Image scoring and footage

- Flat fog backdrop (DevBench 1.39.0, Skyrim SE 1.7.104, a vanilla interior test cell that is not
  sky-lit, 2026-12-09/10): a hue key for five saturated marker colours picked up a yellow-green stone
  wall at saturation 150 and moved one marker's centre by about 11 units; a tighter key fixed that
  frame only because the wall was less saturated than the markers. With `SetFogColor` grey 128 and `SetFogPlanes(100, 160)`
  the whole empty frame was one colour (every pixel within 12 levels of the median), the subject and
  markers at 42 to 70 units kept their own colours, and 84 scored frames measured marker centres
  repeatably to 0.01 unit. The rendered grey was (86, 92, 86), not 128: a check against the set value
  read 0 % and was wrong.

- A bright subtitle-band statistic tracked room lighting instead of dialogue. Two later clips
  passed brightness checks while showing desktop applications. Inspect content before naming it.
- Native captures carry HUD and degradation metadata. Their built-in comparison verdict is not
  a validated subject-contribution measurement. Golden/region features require a known-answer check.
- Missing subject/occluder combinations, mismatched shape references, local drift hidden by an
  overall average, and equal counts with different masks have produced false occlusion answers.
  Preserve per-scope validity and a healthy hidden-shape counterexample; see the DevBench skill's
  measurement contract. Rectangles alone do not identify each shape's visible pixels.
- Prior usable OBS game recordings establish a working precedent. A failed acquisition is a
  regression observation to compare with that precedent, not proof that capture cannot work.
- Timed native captures missed a particle burst that lasted a fraction of a second, while an
  observer watched it happen and the OBS recording showed it frame by frame. A native capture
  returns well after it is requested, and an on-screen capture notice adds a wait before the
  next clean frame, so a short effect can fall entirely between shots. Masks built from those
  stills then picked up glow and lighting, and read as "particles". Kinetic effects are measured
  from recording frames.
