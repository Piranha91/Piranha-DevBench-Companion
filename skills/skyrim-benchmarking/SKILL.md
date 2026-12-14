---
name: skyrim-benchmarking
description: "Compare Skyrim performance between runs — frame rate, frame time, GPU and CPU cost — on the flat game or Skyrim VR: a mod on and off, two shader sets, one setting changed, a mod list before and after. Covers what to hold fixed (cell, pose, hour, weather, AI, render size, upscaler, frame pacing), which numbers to take and with what, how to make two arms equivalent, how to verify that a switch took hold, and how to tell a difference from noise. Use when a task asks how fast something runs, what a feature costs, or which of two setups is cheaper. Load before taking the first number: a frame cap, a low-latency mode, dynamic resolution or an upscaler default makes two runs incomparable without anything erroring."
---

# Skyrim Benchmarking

## Overview

A benchmark here is a comparison: the same scene, run under two or more arms that differ in one
stated thing. This skill is the method. It has no code; it assumes `skyrim-autopilot` for launch
and teardown, `devbench-in-game-testing` for driving the game, and `devbench-screenshots` for
pictures. What a difference means for a particular mod list is the reader's to decide.

Loading this skill authorizes nothing. Launching a game, changing a profile and taking the
machine for a benchmark each need the operator's go-ahead in the task.

Every rule below carries one of three standings, and a report should keep them apart:

- **Measured**: observed through this repository's harness, with versions, in
  [protocol findings](references/protocol-findings.md). Skyrim VR only so far.
- **Published**: stated by a source that was read, listed in
  [published practice](references/published-practice.md).
- **Practice**: sensible, applied or not, with neither of the above behind it.

## Workflow

### 1. State the question and the contexts

Write down what is compared, in which scene, and where the answer is meant to apply: flat or VR,
display or per-eye size, refresh rate, the mod list it will be used in. Decide whether the figure
should describe rendering cost (AI off, static scene) or play (AI on, movement). They are
different questions and one run does not answer both.

### 2. Hold the scene fixed

- Enter by a fresh `coc` to a named cell or marker, never a save, and set the pose explicitly.
- Set the hour and weather by console and slow the clock with `set gamehour to N`, `fw <formID>`,
  `set timescale to 1`. This is real time. Record the initial timescale and restore it afterwards.
  Check that `gameHour` advances, record drift across each pair and reapply weather after travel.
  Define how much drift the comparison can tolerate in advance. (Practice.)
- Turn AI off with `tai`, nothing selected, for a rendering comparison. It is a toggle: log it
  and set it back. Add an AI-on arm when the figure is meant to describe play.
- Do not sample with the console or a menu open, or under `tfc 1`: the world is frozen and the
  load is not the game's.
- Wait for shader compilation and streaming to finish before the first sample.

### 3. Find out what paces the frames

A capped frame rate is a statement about the cap. Before measuring, find every limiter and
either remove it or set it the same in all arms:

- **Flat:** the engine's 60 fps lock (`bLockFrameRate`), vsync (`iVSyncPresentInterval`), a
  display-tweaks plugin's frame limit, the driver's limiter, a shader mod's low-latency mode.
  Physics follows `fMaxTime`; above 60 fps without a timestep fix the game misbehaves, so an
  uncapped flat run needs that fix in every arm. (Published.)
- **VR:** the runtime paces the game to the headset. See the VR section.
- **Read the rate in effect back** from the runtime or the game. A requested rate that was
  refused looks exactly like one that was honoured. (Measured.)

### 4. Choose the numbers and the instrument

| Question | Take | With |
|---|---|---|
| Is the cap met, and how badly is it missed | frame-time median and 95th or 99th percentile, over a window | DevBench `inspect kind=draws`; a frame-capture tool |
| What does it cost when the cap is met | GPU utilisation and power over a window; GPU busy time where a tool reports it | the GPU vendor's sampler; a frame-capture tool |
| Is it CPU or GPU bound | frame time against GPU busy time; or lower the render size and see whether frame time moves | frame-capture tool; a second arm |
| Where does the time go | per-pass GPU and CPU time, median of twenty or more snapshots | a shader mod's profiler |

Report frame times, and say how any "1% low" was computed: tools use three definitions that give
different numbers from the same data. GPU utilisation is the share of a sampling period in which
anything ran on the GPU, not a share of its capacity; treat "utilisation times frame period" as
an approximation. (Published.) Check that an instrument moves on a change known to be real
before relying on it: Open Shaders 2.26.0's profiler total stayed flat through a switch that
utilisation, power and its own per-pass timers all showed. A mod's own cost figures need the
same check: CSX 3.21.0's per-feature timers read near zero for two features whose on/off cost
was among the largest, and its on/off comparison needs frame timing that one VR route did not
supply. (Measured.) A frame-capture tool such
as PresentMon has not been run through this harness: unverified here, flat or VR.

### 5. Make the arms equivalent

- Render size and upscaler first; read the actual render-target size from the game.
- Match arms by the size read back, never by a setting's number: the same key is numbered
  differently in two shader mods. (Measured.)
- Dynamic resolution off. Any setting that needs a restart gets a launch per arm: apply, save,
  relaunch, read back. A run-time switch stands in for a relaunch only where it round-trips:
  a size readback, and a return to the starting state. (Measured.)
- Equal feature lists are not equal tuning. Say which was done. A cost ranking does not carry
  from one mod to another: screen each one. (Measured.)
- One arm's generated files must not reach the next: Mod Organizer's overwrite folder outranks
  every mod.

### 6. Verify every switch

A reply of `ok` or `queued` is not evidence. Use the strongest available and report which:
state readback, a before / before / off / on-again picture set scored on static regions, or the
mod's own log. A readback of "on again" is not restoration: measure the untouched state again
and compare a picture with the one taken before. A feature the scene cannot show stays
"readback only". A booted game does not
show that a mod is active: read `inspect kind=registrants` or its log. The rule and its
thresholds are in [protocol findings](references/protocol-findings.md#verify-every-switch).

### 7. Measure the noise before the difference

- Before sampling, specify the number and duration of windows, warm-up, order of arms,
  number of independent launches and smallest effect worth reporting. For a switch within
  a launch, pair A and B in that launch and vary which comes first across launches. For a
  restart-only change, pair equivalent A and B launches and repeat those pairs. (Practice.)
- Summarize each arm's windows with the same statistic, then report the paired differences
  and their spread. More windows in one launch cannot estimate variation across launches.
  Call the result inconclusive when the paired differences disagree in direction or the
  effect cannot be distinguished from baseline drift at the declared scale. (Practice.)
- Run one arm twice with nothing changed, within a launch and across two. A difference inside
  that spread is not a finding. (Measured.)
- Compare switches within one launch, and measure the untouched state again every few switches.
  Identical launches have differed by more than any single feature, so an arm that needs its own
  launch needs repeat launches. Record the untouched state of every launch, and repeat the
  largest findings in a second launch before reporting them. (Measured.)
- Discard the first launch after any change to which shaders load; it may be compiling.
- Several windows per arm; report the range. Interleave arm order when a run is long enough for
  heat or background work to drift. (Practice: no source was found that states a number of
  repeats or a run length.)
- Take the machine lock's exclusive class for the benchmark itself, and only for it
  ([the machine lock](../devbench-in-game-testing/references/machine-lock.md)).

### 8. Report

State: game edition and runtime version, DevBench version, the mods that differ with the version
and build of each (a finding holds for the version it was measured on); cell, pose,
hour, weather, AI state; display size, render size, upscaler; the rate in effect and what paced
it; the instrument for each number; the noise floor; how each switch was verified; and what was
not verified. Keep measured, published and practice apart.

## VR

- **Frames per second is the headset's rate or a fraction of it.** The runtime throttles the
  game's frame loop to the display; under reprojection, motion smoothing or spacewarp the game
  is held to half rate while the runtime fills in. Report application GPU and CPU time against
  the frame period, and count dropped and reprojected frames. (Published.)
- **Turn reprojection, motion smoothing and spacewarp off for the primary arm, and record their
  state either way.** Verify from the runtime's own per-frame statistics, not from the setting.
  (Published.)
- **Hold fixed:** refresh rate; per-eye render size, at both the runtime's supersampling and the
  game's (`fRenderTargetSizeMultiplier`, dynamic resolution, the shader mod's upscaler);
  foveation; the runtime and any translation layer, with versions; the mirror window; for a
  streamed headset, encode resolution and bitrate.
- **A headless route is an instrument with limits.** A null driver or a simulator gives a fixed
  head pose and a repeatable run. It does not carry the compositor's distortion pass, tracking
  or stream encoding, all of which take GPU time from the game on a real headset. Say which
  route produced a number. (Measured for what the routes do; reasoning for what they omit.)
- **The pacing differs by route.** With SteamVR's null driver the desktop monitor paced the
  game; with an OpenXR simulator the simulator's rate did, up to a ceiling. (Measured.)
- **Physics timestep.** The VR ini's default `fMaxTime` is the 60 fps value. How the game
  reconciles it with a 90 Hz headset was not found in a source and is not measured here.

## Skyrim

- **Limits that ship with the game:** a 60 fps lock and vsync, both ini settings; physics tied
  to `fMaxTime`. (Published.)
- **Dynamic resolution is on by default in VR** with a floor of 0.7 on each axis. Left on, the
  game changes the pixel count under load and two arms are no longer drawing the same thing.
- **Toggles that isolate a category:** `tg` grass, `tt` trees, `tll` distant LOD, `ts` sky,
  `tws` water. They bracket what a category costs in a scene without touching the mod list.
  (Commands: published. As a costing instrument: not measured here.)
- **`pcb` purges cached cells.** Use it in every arm or in none.
- **What bounds a modded game** is usually described as draw calls on one thread in cities and
  dense exteriors. No source that measured it was found. Establish it per scene (step 4).
- **Stress scenes.** Community choices (city exteriors, forests) are lore; none was found with a
  measurement behind it. Choose scenes by what the comparison changes: one scene per feature.

## References

| Read | For |
|---|---|
| [published practice](references/published-practice.md) | The sources behind every "published" rule, with what each says and what was not found |
| [protocol findings](references/protocol-findings.md) | What was measured here, on which versions, and what is not solved |
