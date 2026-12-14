# Benchmarking protocol findings

**Class:** LIVING evidence guide. Current rules live in `../SKILL.md`; this file is what was
measured through this repository's harness and what each rule rests on. Search it before
changing a rule. What published sources say is in [published practice](published-practice.md).

**Basis.** Worked out 2026-12-07 and 2026-12-08 on Skyrim VR with DevBench 1.39.0, run headless
through OpenComposite Unleashed 5.0.6 on OpenXR-Simulator 1.7.1, comparing two shader mods.
Nothing here has been run on the flat game. A step marked *practice* was applied in every arm
and never compared against its alternative.

**Versions.** Every finding about a shader mod names the version it was measured on and holds
for that version only; check it again on another.

- **Open Shaders 2.26.0**, the release build. Its DevBench tools are in the release.
- **CSX 3.21.0**. The release build has its DevBench bridge compiled out; findings marked
  *bridge build* come from the same source tag built with the bridge option on. Findings about
  its settings file, its log and its in-game menu come from the release build.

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
  mod offers `inspect kind=shadercache` (Open Shaders 2.26.0 does), wait for it to report idle.
  Changing which features load can invalidate a prebuilt cache, and that arm then compiles while
  it is being measured.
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
- **Look for a limiter inside the thing under test.** CSX 3.21.0's low-latency mode, on by
  default, held it at 74 of 90 frames a second with the GPU at 63%; with the mode off it ran at
  the cap. Open Shaders 2.26.0 ships with the same mode off. The sign is a missed cap with GPU
  time to spare. Set such modes the same in every arm.
- **Read the 95th percentile, not only the mean.** Open Shaders 2.26.0 missed the cap with a
  median frame near the period and a 95th percentile half as long again: long frames, not a full
  GPU.

## Make the arms equivalent

- **Upscaler and render size first.** Read the actual render-target size from the game. Open
  Shaders 2.26.0 and CSX 3.21.0 both upscale by default, to the same render size, so their
  "defaults" rendered fewer pixels than the display size.
- **The same setting name can be numbered differently.** `qualityMode` 1 is the Quality preset
  in Open Shaders 2.26.0 and 3 is Quality in CSX 3.21.0, where Open Shaders' 3 is Performance.
  Match arms by the render size read back, never by the number.
- **Settings that need a restart need a launch per arm.** Apply, save, relaunch, read back. In
  Open Shaders 2.26.0 the upscaler settings applied at run time changed nothing that could be
  measured.
- **A run-time switch stands in for a relaunch only where it round-trips.** CSX 3.21.0 (bridge
  build) switched between render-scale presets at run time with a size readback, and the
  Performance preset then read the same as when set at boot. Switching to or from native
  anti-aliasing stuck three times in five, and the two times it completed gave different
  results. Check the size readback and a return to the starting state before using such an arm.
- **Equal feature lists.** Turn off what the other side has no counterpart for, and verify each
  switch (next section). Equal lists are not equal tuning: quality settings inside a shared
  feature still differ, and the report must say which of the two was done. Defaults differ too:
  screen-space global illumination is on by default in Open Shaders 2.26.0 and off in CSX 3.21.0.
- **A ranking does not carry from one mod to the other.** In one street scene the features that
  cost most were screen-space global illumination and screen-space shadows in Open Shaders
  2.26.0, and volumetric lighting and skylighting in CSX 3.21.0; the latter two cost nothing
  measurable in Open Shaders. Screen each mod's features on the scene of interest.
- **Keep each arm's generated files apart.** Mod Organizer's overwrite folder outranks every mod,
  so one mod's generated cache and settings reach the next unless they are moved out between arms.

## Verify every switch

A call that returns `ok` or `queued` is not evidence. Use the strongest of these that the mod
allows, and report which one each switch got.

1. **State readback.** Read the feature's state after the call (`list` or `get`). Of fourteen
   features switched off in one arm of Open Shaders 2.26.0, one still read back as loaded.
2. **Pictures.** Capture before, before again, off, and on again, from a fixed crop. Average each
   image into small blocks, leave out the blocks that moved between the two "before" captures, and
   compare on the rest: "off" must stand at least three times above "on again". Use "on again" as
   the noise reference, because the mask was chosen from the other pair. Whole-image differences
   were dominated by smoke, fire and one walking NPC.
3. **The mod's log.** For a mod with no run-time surface (the CSX 3.21.0 release build), its own
   lines naming the feature as disabled at boot, or the mode as accepted. The same mod's log
   records nothing for a run-time switch made through the bridge build.

**A readback of "on again" is not restoration.** In CSX 3.21.0 (bridge build), switching the
feature that syncs the sky off and on read back as enabled, but the picture stayed different and
GPU utilisation stayed 5 points higher for the rest of that launch; in a second launch the same
switch left no trace. Measure the untouched state again after switching back, and compare a
picture with the one taken before.

A feature the scene cannot show stays "readback only": a clear noon street showed nothing for
cloud shadows, terrain shadows, cubemaps or grass lighting. Verification needs a scene per
feature. A booted game and an answering DevBench do not show that a mod is active at all: read
`inspect kind=registrants` or the mod's log. A bridge may register late: CSX 3.21.0 (bridge
build) logged the DevBench host as absent at start-up and had registered its tools by the time
the world had loaded.

## Measure the noise before the difference

- **Run an arm twice with nothing changed**, within one launch and across two; a difference
  inside that spread is not a finding. Within one launch, with the untouched state measured again
  after every third switch, GPU utilisation had a standard deviation of 0.2 points over ten
  readings with Open Shaders 2.26.0, which resolved a 0.6-point effect across 26 feature switches
  in twenty minutes. With CSX 3.21.0 (bridge build) it was about 1 point, so with one reading per
  switch about 2 points was the smallest change worth believing. The floor belongs to the mod and
  the scene; measure it for each.
- **Identical launches can differ by more than any one switch.** With Open Shaders 2.26.0 the
  same settings gave 88.5 frames a second at 89% utilisation in one launch and 90.0 at 97% in
  another. With CSX 3.21.0 (bridge build) the untouched scene sat near 70% in three launches and
  near 77% in a fourth, and one launch moved from the lower state to the higher while it ran.
  Cause unknown. An earlier pair of identical launches had differed by 1 point, so one agreeing
  pair proves little. Compare switches within a launch, and record which state each launch was
  in. A comparison that needs a launch per arm (an upscale preset, one mod against another)
  needs repeat launches of each arm; one launch each is good to several points at best.
- **Repeat the largest findings in a second launch.** Of six CSX 3.21.0 (bridge build) features
  that cost 1.5 points or more in one launch, two repeated closely in the next, two repeated in
  sign, and two did not repeat at all.
- **One profiler snapshot is noise.** In Open Shaders 2.26.0 a pass read 11.8, 5.8, 6.0 and
  5.6 ms with nothing changed. Take the median of twenty or more snapshots per pass.
- **The profiler's total did not respond to a switch.** In Open Shaders 2.26.0, with one feature
  off, utilisation fell 4.5 points, power fell 25 W and the feature's own timers disappeared from
  the profiler, while the profiler's total GPU time moved by 0.05 ms. Per-pass timers show where
  time goes; utilisation and power size a change; the total did neither.
- **A feature's own timer is not its cost.** CSX 3.21.0's quick scan reports each feature's
  instrumented time with everything on. For two features it agreed in order with the on/off
  measurement (0.27 ms against about 0.5 ms; 0.18 against about 0.24). For two others it read
  0.006 and 0.002 ms where switching them off saved about 0.5 and 0.2 ms: their work runs outside
  their own timers, as the scan's own notes say. Use it to rank instrumented passes.
- **A mod's own on/off measurement may depend on the VR runtime.** CSX 3.21.0's feature
  comparison (its menu in the release build, the matching tool in the bridge build) takes its
  timing from OpenVR's frame-timing call. On the measured route that call returned nothing and
  every comparison stopped with "timing did not complete". Not tried on another runtime. Try one
  comparison before planning around the tool, and keep an outside instrument as the primary one.
- **Before relying on any instrument, check that it moves on a change known to be real.** A
  switch of upscale preset is a convenient one: it moved utilisation by 13 to 16 points in both
  mods.
- **Several windows per arm**, and report the range, not one figure.

## Driving a mod's own tools

- **Read the tool's schema before the first call.** Open Shaders 2.26.0's tools take a bare
  action. CSX 3.21.0's (bridge build) refuse a call without a contract version and a client
  identifier, and some want the build's identifier as well; the refusal names the missing field.
- **A refusal may come from a clock that has stopped.** After a failed measurement, CSX 3.21.0
  (bridge build) refused every new start with the same cooldown remaining: the cooldown counts
  on its menu's clock, which does not advance while the menu is closed. Opening the menu for a
  few seconds and closing it cleared it.
- **A mod's menu can be driven where it has no tools.** The CSX 3.21.0 release build's menu
  opened on a DevBench key tap and took mouse clicks, read back from a capture of the game's own
  window; its quick scan ran unattended that way.

## What a result must state

Cell, pose, hour, weather and AI state; display size, render size and upscaler; the version and
build of each mod under test; the rate in effect and what paced it; the noise floor; which state
each launch was in; for every switch, how it was verified; and what was not verified.

## Not solved

- A rate above 90 Hz on the simulator route.
- Why identical launches fall into two states several points apart. GPU clock and power state
  were read in one launch only, in the lower state, and were steady.
- A steady capture from a mod with no capture provider: two native captures in one launch differed
  over most of the frame, so launches could not be compared by picture.
- A table of scenes, one per feature, for both verification and cost. With CSX 3.21.0 only one
  feature passed the picture rule in the noon street; the rest are "readback only".
- An on/off cost from CSX 3.21.0's own tools on a route without OpenVR frame timing.
