# Benchmarking protocol findings

**Class:** LIVING evidence guide. Current rules live in `../SKILL.md`; this file is what was
measured through this repository's harness and what each rule rests on. Search it before
changing a rule. What published sources say is in [published practice](published-practice.md).

**Basis.** Worked out 2026-12-07 on Skyrim VR with DevBench 1.39.0, run headless through
OpenComposite Unleashed 5.0.6 on OpenXR-Simulator 1.7.1, comparing two shader mods (Open Shaders
2.26.0 and CSX 3.21.0). Nothing here has been run on the flat game. A step
marked *practice* was applied in every arm and never compared against its alternative.

## Hold the scene fixed

- **Same cell, same pose, fresh load.** Enter the cell by a fixed marker and set the pose
  explicitly in every arm. A saved game carries state the arms do not share.
- **Same hour and weather, set by console.** `set gamehour to N`, `fw <weather form>`, and
  `set timescale to 1` so the sun does not move during the samples. *Practice.*
- **AI off.** Console `tai` with nothing selected stops NPCs travelling, which removes a load
  that varies from run to run and keeps pictures comparable; idle motion continues (see the
  screenshots skill). It is a toggle: log it and set it back. *Practice.* AI off understates what
  a populated scene costs, so a figure meant to describe play needs a second arm with AI on.
- **Settle before sampling.** Wait for shader compilation and streaming to finish; where a shader
  mod offers `inspect kind=shadercache`, wait for it to report idle. Changing which features load
  can invalidate a prebuilt cache, and that arm then compiles while it is being measured.
- **Nothing else heavy on the machine.** A benchmark is the one job that takes the lock's
  exclusive class ([the machine lock](../../devbench-in-game-testing/references/machine-lock.md)). A figure taken without it only says
  other work may have run beside it.

## Know what paces the frames

- **Read the rate back; do not trust the request.** On the measured simulator a request for
  72 Hz was honoured and requests for 120, 240 and 500 Hz all ran at 90. The runtime's own status
  file gave the rate in effect. With SteamVR's null driver the desktop monitor paces the game.
- **At a frame cap, frames per second only says "met" or "missed".** Sample GPU utilisation and
  power over a window, and compare arms on those: utilisation times the frame period approximates
  GPU time per frame. Frames per second is a measure only below the cap.
- **Look for a limiter inside the thing under test.** One mod's default low-latency mode held it
  at 74 of 90 frames a second with the GPU at 63%; with the mode off it ran at the cap. The sign
  is a missed cap with GPU time to spare. Set such modes the same in every arm.
- **Read the 95th percentile, not only the mean.** The other mod missed the cap with a median
  frame near the period and a 95th percentile half as long again: long frames, not a full GPU.

## Make the arms equivalent

- **Upscaler and render size first.** Read the actual render-target size from the game; both
  mods upscaled by default, so their "defaults" rendered fewer pixels than the display size.
- **Settings that need a restart need a launch per arm.** Apply, save, relaunch, read back.
  Applied at run time they changed nothing that could be measured.
- **Equal feature lists.** Turn off what the other side has no counterpart for, and verify each
  switch (next section). Equal lists are not equal tuning: quality settings inside a shared
  feature still differ, and the report must say which of the two was done.
- **Keep each arm's generated files apart.** Mod Organizer's overwrite folder outranks every mod,
  so one mod's generated cache and settings reach the next unless they are moved out between arms.

## Verify every switch

A call that returns `ok` or `queued` is not evidence. Use the strongest of these that the mod
allows, and report which one each switch got.

1. **State readback.** Read the feature's state after the call (`list` or `get`). Of fourteen
   features switched off in one arm, one still read back as loaded.
2. **Pictures.** Capture before, before again, off, and on again, from a fixed crop. Average each
   image into small blocks, leave out the blocks that moved between the two "before" captures, and
   compare on the rest: "off" must stand at least three times above "on again". Use "on again" as
   the noise reference, because the mask was chosen from the other pair. Whole-image differences
   were dominated by smoke, fire and one walking NPC.
3. **The mod's log.** For a mod with no run-time surface, its own lines naming the feature as
   disabled, or the mode as accepted.

A feature the scene cannot show stays "readback only": a clear noon street showed nothing for
cloud shadows, terrain shadows, cubemaps or grass lighting. Verification needs a scene per
feature. A booted game and an answering DevBench do not show that a mod is active at all: read
`inspect kind=registrants` or the mod's log.

## Measure the noise before the difference

- **Run an arm twice with nothing changed**, within one launch and across two. On the measured
  setup GPU utilisation moved about 3 points within a session and about 1 between launches; a
  difference inside that is not a finding.
- **One profiler snapshot is noise.** A pass read 11.8, 5.8, 6.0 and 5.6 ms with nothing changed.
  Take the median of twenty or more snapshots per pass.
- **Several windows per arm**, and report the range, not one figure.

## What a result must state

Cell, pose, hour, weather and AI state; display size, render size and upscaler; the rate in
effect and what paced it; the noise floor; for every switch, how it was verified; and what was
not verified.

## Not solved

- A rate above 90 Hz on the simulator route.
- A steady capture from a mod with no capture provider: two native captures in one launch differed
  over most of the frame, so launches could not be compared by picture.
- A table of scenes, one per feature, for both verification and cost.
