# Published benchmarking practice

**Class:** source list. What published sources say that bears on benchmarking Skyrim, read
2026-12-07. Each entry is a claim the named page makes; none of it was measured through this
repository's harness unless it says so. What was looked for and not found is listed too, so that
a gap is not mistaken for agreement. What was measured here is in
[protocol findings](protocol-findings.md).

A rule in `../SKILL.md` marked "published" rests on an entry here. Before leaning on one, open
the page: tools and runtimes change, and several reviewers' methodology pages could not be read
at all (they refused automated fetches).

## General

### Metrics

- **"1% low" has three definitions.** CapFrameX describes a percentile (the 99th percentile of
  frame times), an average of the worst x% of frames, and an integral (the rate the run was
  below for x% of its time). They give different numbers from the same capture, and tools differ
  in which they use. Name the method with the number.
  <https://www.capframex.com/blog/post/Explanation%20of%20different%20performance%20metrics>
- **0.1% lows are unreliable on short captures** or with stray spikes. Same page.
- **The median resists a few large outliers.** Same page.
- **Overlays show a rate averaged over a polling window** (500 ms in CapFrameX's example), which
  hides spikes that per-frame values show. Read frame times, not an overlay's minimum.
  <https://www.capframex.com/blog/post/The%20challenge%20of%20displaying%20performance%20metrics%20as%20FPS>
- *Not found:* a page stating that frame rates must not be averaged directly. It follows from
  frame rate being the reciprocal of frame time, and is reasoning, not a citation.

### Separating CPU from GPU

- **PresentMon's console tool reports, per frame:** `MsCPUBusy` (CPU time working on the frame
  before presenting it), `MsCPUWait`, `MsGPUBusy` (time during which at least one GPU engine ran
  work from the target process), `MsGPUWait` (GPU idle while working on the frame), `MsGPUTime`,
  `MsBetweenPresents`, `DisplayLatency` and `DisplayedTime`. Column names differ between major
  versions (2.x has `FrameTime`, `CPUBusy`, `GPUBusy` without the prefix; `--v1_metrics` and
  `--v2_metrics` select the earlier sets): read the header of the capture in hand.
  <https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md>
  <https://github.com/GameTechDev/PresentMon/blob/v2.3.0/README-ConsoleApplication.md>
- **GPU busy time can include time the GPU waited on the CPU** between operations, which is why
  GPU wait is reported separately.
  <https://gamersnexus.net/gpus-cpus-deep-dive/fps-benchmarks-are-flawed-introducing-animation-error-engineering-discussion>
- **Hardware-accelerated GPU scheduling can inflate the GPU figures** by about half a
  millisecond when GPU-bound. <https://github.com/GameTechDev/PresentMon/blob/main/README.md>
- **PresentMon needs the "Performance Log Users" group**, or administrator rights for another
  account's processes. Same page.
- *Not found:* a stated rule for calling a run CPU-bound or GPU-bound. "GPU busy close to frame
  time means GPU-bound" is the usual reading and is reasoning here.

### What a GPU utilisation figure is

- **NVIDIA's management library defines GPU utilisation** as the percentage of the past sample
  period during which one or more kernels was executing, with a period between one second and a
  sixth of a second depending on the product. It is not a share of the GPU's capacity.
  <https://docs.nvidia.com/deploy/nvml-api/api/structnvmlUtilization__t.html>

### Scenes and runs

- **A non-interactive scene is what makes a benchmark repeatable** on an unchanged system, and
  one number is not enough: check several.
  <https://www.intel.com/content/www/us/en/gaming/resources/read-cpu-benchmarks.html>
- *Not found on a page that could be read:* how many repeats, how long a run, whether to discard
  the first run, whether to interleave arms, what to do about vsync, power plans, thermal steady
  state or shader caches. Reviewers describe such practices; their pages were not readable. The
  rules in `../SKILL.md` on these points are practice.
- *Not found:* the overhead of any capture tool.

## VR

### Why frame rate is the wrong number

- **OpenXR's `xrWaitFrame` throttles the application's frame loop** to the display and returns
  the predicted display time. An application's own frame rate is therefore the display's.
  <https://registry.khronos.org/OpenXR/specs/1.0/man/html/xrWaitFrame.html>
- **OpenVR reports per frame** (`Compositor_FrameTiming`): `m_flPreSubmitGpuMs`,
  `m_flPostSubmitGpuMs`, `m_flTotalRenderGpuMs`, `m_flCompositorRenderGpuMs`,
  `m_flCompositorRenderCpuMs`, `m_flClientFrameIntervalMs`, `m_nNumFramePresents`,
  `m_nNumMisPresented`, `m_nNumDroppedFrames` and `m_nReprojectionFlags`. Its cumulative
  statistics separate frames re-shown without reprojection from frames re-shown with it. The
  header has no field for the application's own CPU frame time.
  <https://github.com/ValveSoftware/openvr/blob/master/headers/openvr.h>
- **Meta's PC runtime reports** application GPU and CPU time, application and compositor dropped
  frames, compositor GPU time, and spacewarp presented and failed counts; compositor GPU time
  comes out of the application's. Its HUD also shows "unused performance" as a percentage.
  <https://developers.meta.com/vr/documentation/native/pc/dg-performance-stats/>
  <https://developers.meta.com/horizon/documentation/native/pc/dg-hud/>
- **XRFrameTools splits an OpenXR frame** into wait, begin, submit and render CPU time, with
  render GPU time on Direct3D 11 only, and notes that CPU time can include waiting on the GPU.
  <https://github.com/fredemmott/XRFrameTools>
- **Valve's own performance criteria** judge a title on frame time against a target derived from
  the display's refresh rate with headroom for the runtime, over a rolling window of frames, at
  the runtime's recommended render size.
  <https://partner.steamgames.com/doc/steamhardware/steamframe/compat/perf_criteria>

### Reprojection, motion smoothing, spacewarp

- **OpenVR's reprojection flags** say per frame why reprojection happened (CPU or GPU), whether
  asynchronous mode is active, and whether motion smoothing was used. Record them; do not infer.
  Same header.
- **Meta's spacewarp, once active, holds the application to half rate** and extrapolates every
  other frame. Its debug tool can disable it "to judge your app's performance". Reports that the
  setting does not always hold are anecdotal; check the HUD after setting it.
  <https://developers.meta.com/horizon/documentation/native/pc/dg-debug-tool/>
- **NVIDIA's FCAT VR guide** disables asynchronous reprojection for comparability, and defines a
  dropped frame (the application missed the interval), a warp miss (the runtime produced nothing
  for it) and a synthesized frame.
  <https://www.nvidia.com/en-us/geforce/news/fcat-vr-download-and-how-to-guide/>

### Headroom beyond the cap

- **FCAT VR's "unconstrained" rate** is estimated from how long each frame took to render: the
  rate that would be seen without the fixed interval. The tool dates from early runtimes (it
  lists OpenVR up to 0.19) and should be assumed stale for OpenXR. Same guide.
- **Meta's "unused performance"** is the same idea as a percentage. HUD page above.

### What to hold fixed

- **Supersampling exists at the runtime and per application:** SteamVR's `supersampleScale` and
  `supersampleManualOverride`; Meta's pixels-per-display-pixel override. The size to compare
  against is the runtime's recommended render-target size.
  Header and debug-tool page above.
- **A scale on pixel count is not a scale per axis:** Meta advises taking the square root of its
  performance scale before applying it to a render-target dimension. Performance-stats page.
- **A wired-streaming headset has an encode resolution** that overrides the stream size and
  needs a service restart. Debug-tool page.
- *Not found in a primary source:* guidance on refresh rate, field of view, foveation, whether
  the headset is worn, the mirror window, hidden-area masks, the cost of two eye views against
  one, or translation layers such as OpenComposite. Record them as fixed conditions regardless.
- *Not found:* an official description of SteamVR's null driver, of OpenXR simulators as a test
  instrument, or of what either leaves out. What they do here is in
  [protocol findings](protocol-findings.md).

## Skyrim

### Frame limits and physics

- **The game locks itself to 60 fps by default.** STEP's display guide removes the lock with
  `bLockFrameRate=0` (`Skyrim.ini`), sets `iVSyncPresentInterval=0` (`SkyrimPrefs.ini`,
  `[Display]`) for performance testing, and says vsync should be enabled in one place only.
  <https://stepmodifications.org/wiki/Guide:Skyrim_SE_Display_Settings>
- **The game's physics supports 60 fps only.** SSE Display Tweaks corrects the physics timestep
  (on by default) and carries its own frame limit; STEP gives `fMaxTime` as one over the frame
  limit and says a limit set anywhere else brings jittering actors and flying clutter.
  <https://stepmodifications.org/wiki/SkyrimSE:SSE_Display_Tweaks>
  Sources disagree on that plugin's default limits between versions: read the ini installed.
- **Stock `fMaxTime` is 0.0167**, in Skyrim VR's ini too.
  <https://stepmodifications.org/forum/topic/16196-skyrim-vr-default-values-for-all-valid-ini-settings/>
  *Not found:* how Skyrim VR reconciles that value with a headset's refresh rate.

### Settings that change the load

- **`uGridsToLoad` defaults to 5**; only odd values of 5 or more are valid and higher ones are
  described as unstable. <https://stepmodifications.org/wiki/Guide:Skyrim_INI/General>
- **`iMinGrassSize`: higher is sparser and cheaper.** Grass LOD is described as costing up to 20
  frames a second. <https://stepmodifications.org/wiki/SkyrimSE:Skyrim_SE_Grass_LOD_Guide>
- **More LOD models mean more to load and draw**; no figures are given.
  <https://dyndolod.info/Help/Performance>
- **Skyrim VR's defaults:** `fRenderTargetSizeMultiplier=1.0` (`[VR]`),
  `bEnableAutoDynamicResolution=1` with `fLowestDynamicWidthRatio` and
  `fLowestDynamicHeightRatio` at 0.7, `bUseTAA=1`. The list gives values without descriptions.
  Forum list above. That dynamic resolution must be off for a comparison is reasoning from those
  defaults.
- *Not found with a measurement behind it:* that draw calls on one thread bound a modded game,
  the cost of shadows, of scripts, or of NPC AI; and any community "stress scene". Lore.

### Console commands for a repeatable scene

All from <https://en.uesp.net/wiki/Skyrim:Console>. Those marked * were also run through DevBench
on Skyrim VR 2026-12-07.

| Command | What the page says |
|---|---|
| `coc <cell>` * | Moves to the centre of a named cell. `cow <worldspace> <x,y>` does the same by cell coordinates |
| `set gamehour to <n>` * | Time of day, 24-hour, fractional |
| `set timescale to <n>` * | Default 20; 1 is real time; 0 freezes the time of day. Below 1, NPCs cannot cross cell boundaries |
| `fw <formID>` * | Forces a weather at once. Temporary: it resets after some movement; `,1` after the id prolongs it. `sw` changes it gradually |
| `tai` * | Toggles AI processing; with no actor selected, for everyone |
| `tcai`, `tdetect` | Toggle combat AI, and AI detection |
| `tfc`, `tfc 1` | Free camera; with `1` the environment is frozen |
| `tm` | Hides every menu, the console included |
| `tg`, `tt`, `tll`, `ts`, `tws` | Toggle grass, trees, distant LOD, sky, water. The page notes a large performance gain from `tll` |
| `sgtm <n>` | Game-speed multiplier; affects movement and combat, unlike `timescale` |
| `pcb` | Purges cached cells; recently visited cells must load again |
| `fov <angle>` | Field of view; resets on restart |

One difference from that page, measured through this repository (screenshots skill): with
nothing selected `tai` stopped NPCs travelling but not their idle motion.
