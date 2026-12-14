# Camera and capture reference

**Class:** LIVING operational detail. Inspect installed `/api/tools` for version-specific schemas.
Read only the operation needed; search [protocol findings](protocol-findings.md) before changing it.

## Capture fields

| Field | Purpose |
|---|---|
| `checkpointId` | Required file stem and state-correlation key; unique per observation |
| `outDir`, `recording`, `variant` | Output layout `<outDir>/<recording>/<variant>/<checkpointId>.png` |
| `kind` | `providers`, `auto`, or `native`; probe provider availability first |
| `allowNative` | Explicit fallback when requested; preserve degradation metadata |
| `cleanup` | Remove the game's source screenshot after copying; sidecar names `sourcePath` |
| `golden`, `threshold` | Documented comparison against a reference; validate before using as a verdict |
| `regions` | Documented regional comparison; validate references at the scored scope |
| `subrect` | Provider-only region capture; native capture is whole-frame |

Read `sceneMismatch`, `frame`, `gameHour`, cell identity, `degraded`, `inconclusive`, `uiExcluded`,
`readyBy`, `captureElapsedMs` and `bytes` where provided. Require the fields needed by the test;
do not default a missing mismatch field to false. Native screenshots may ignore `excludeUi`
and inherit format/resolution from the game's settings. Keep the native label in the result.

## Camera calls

| Action | Relevant fields |
|---|---|
| `camera freecam` | `on`; 1.16.1: asynchronous, poll `get` until `freeCam` matches. 1.21.0+: done before return; refuses (409) a free camera it did not enable |
| `camera drive` | `x`, `y`, `z`, `yaw`, `pitch`; angles in radians |
| `camera get` | `camX`, `camY`, `camZ`, `camYaw`, `camPitch`, `freeCam`, `pov` |
| `camera setPov` | Consult installed schema for the requested player view |

For `camera drive` commands, yaw zero is north (+Y), positive clockwise; positive pitch looks
down. Convert the planner's degrees with `math.radians`. These command conventions do not establish
the Euler readback convention. Keep commanded pose and observed image alongside raw readback;
the latter alone does not prove composition.

### The command/readback contract

**This section is the authoritative statement of the camera conventions.** Other documents link
here rather than restate it. Established 2026-09-09 from DevBench's and CommonLibSSE-NG's own
source and checked against 26 retained observations plus 63 held-out live poses across three
configurations; worst error 0.0007 deg, which is float32 quantization of the reported value.

**DevBench 1.25+ changes which case applies.** `camera get` now names its parameterization in
`camAngles`. While DevBench owns the free camera it is `"freeCameraState"` and `camYaw`/`camPitch`
are the driven radians exactly: compare them with the command (measured 1.32.0, 2026-10-28: yaw 2.3562,
pitch 0.5236 read back with zero error). Everywhere else it is `"worldEuler"`, and so is every
readback from 1.24 or older (no `camAngles` key). For those, everything below holds.

**Commands are applied faithfully.** `camera drive` takes RADIANS, yaw 0 at +Y (north) increasing
clockwise, positive pitch looking DOWN, and it produces the orientation it was asked for. So does
console `player.setangle z/x <degrees>` for the normal player camera. A frame that looks wrong is
a wrong plan or a wrong scene, not a camera that ignored its instruction.

**The readback is a different parameterization of the same orientation.** `camera get` reports
`camPitch` and `camYaw` from `cameraRoot->world.rotate.ToEulerAnglesXYZ`, which CommonLibSSE-NG
computes with `NiFastATan2` -- a polynomial approximation that is **not** `atan2`: it equals
`-atan2` while |y| <= |x| and `+atan2` otherwise, and CommonLib negates the result. For the yaw
argument pair that branch test is `|sin(yaw) cos(pitch)| > |cos(yaw)|`, i.e.
**`|tan(yaw) cos(pitch)| > 1`** -- it carries the PITCH, and reduces to `|tan(yaw)| > 1` only at
pitch zero. So the switch is not fixed at the odd multiples of 45 degrees: at yaw 47 a pitch
change from 0 to 40 degrees moves it across the branch and swings the reported yaw from 47.0 to
320.6 degrees with the commanded yaw unchanged. That is the whole of the older reading that the
convention "changes with bearing"; there is nothing further to discover in it.

Consequences a caller has to hold:

- **`camPitch` is not the driven pitch.** It is zero at yaw 90 and 270 for *every* pitch, and
  equals minus the commanded pitch only at yaw 0. Comparing it to the command calls a correct
  pose 30 degrees wrong.
- **"Readback = minus the command, modulo a full turn"** holds only on the `|tan(yaw)| <= 1`
  branch. It is a special case, not the rule.
- **The reported yaw moves when only the pitch changes** -- at yaw 149.9 it runs from 210.1 deg
  at pitch 0 to 196.2 deg at pitch 60.
- **At yaw and pitch both near a quarter turn the two keys are ABSENT from the response**, because
  the Euler extraction returns false and DevBench writes neither. Treat them as missing, never
  as zero.
- The pair does not determine the aim: it is two angles of a three-angle decomposition with the
  third dropped.

**So compare a readback against a PREDICTION of it, never against the commanded angles.**
`shotplan.py`'s `predict_readback(yaw_deg, pitch_deg)` is that prediction and returns `None`
where the keys will be absent; `shotplan.py devbench <worklist>` prints the expected `camYaw` and
`camPitch` beside each shot's drive command. (`shotplan.py` is an optional SkyWright tool; without it, compute the
prediction from the decomposition above.) Assert the prediction after aiming and again as
close to the capture as practical, choose the tolerance from the framing requirement rather than
from a no-op check, and keep the image review even when the guard passes.

**Papyrus `ObjectReference.SetAngle` on the player DOES aim him.** Measured 2026-09-09 across
three launches: the reference angle and the camera both moved to the commanded yaw, with the
readback matching the prediction to 0.02 deg, from a never-aimed player, after a teleport, and
with a non-zero pitch argument alongside the yaw. Two details:

- The **pitch argument is dropped** for the player -- `GetAngleX` stays 0 and only the yaw applies.
  Console `player.setangle x <deg>` does set it.
- It did **not** turn a STAT reference (angle unchanged across two launches), so do not
  generalise the player result to every ObjectReference.

An earlier reading here said SetAngle answers correctly and leaves the player unmoved. Its first
call commanded yaw 0 to a player already at yaw 0 and could not have shown anything; its second
used arguments that work reproducibly now. That observation is **unreproduced**, not a property
of the call. A void return is still not a world-state postcondition, and a console `queued:true`
reply still needs a checked postcondition -- verify the effect either way.

## Planning from records

Use a shot planner when one is available (a tool that reads the load order's records and writes a
worklist of camera poses, such as SkyWright's `shotplan.py`; your project's own instructions say
which one it uses, if any). Plan into the existing
worklist and emit the camera arguments it gives. Feed it
runtime actor/movable-subject positions and the arm's own profile. Use its placement-tested
`feet` through `worklist_shots` / `shot_spot`; eye height is not a body landing point.

The planner's clearance method casts depth rays from each subject, intersects viable viewpoints,
then checks framing geometrically. Validate chosen rays from the actual eye and a compatible
floor/storey. Probe a seated subject near the head to avoid the chair; composition aim is a
separate choice. Depth-write-free alpha geometry and runtime changes still require visual review.

Read the active profile's `settings.ini` `LocalSettings` before choosing the INIs. `--from-profile`
uses the same instance/profile flags as the renderer; `shotplan.py frame ... --explain` explains
resolution and FOV (without the planner, read the profile's INIs directly). `getini` through captured console has failed to return markers; that does
not mean a key is unset. Use the file or a verified live setting query.
An absent INI entry does not establish the engine's effective default. Record fallback provenance
and use a verified runtime query when available before claiming a matching camera. Do not turn a
previously measured value into a universal default. Check both the planner's profile read and
its actual renderer command: in the current CLI, forward the renderer's instance/profile/game
arguments after `--`; profile-reading flags alone do not target that subprocess. Recheck this
behaviour against the current CLI/source if the planner changes.

Worklist door entries allow `close_doors` to establish the planned leaf state. `--inside-at`
checks enclosure around the eye; `--subject-from-game` supplies loaded movable-subject positions.
A records-side depth ray predicts raster visibility of modeled geometry, not engine actor LOS.

### The projection rule

**This is the authoritative statement; other documents link here.** `fDefaultWorldFOV` is the
horizontal angle at a fixed **16:9 base**, so the vertical angle is fixed by the setting alone
and a wider output gets more horizontal view:

```
vertical   = 2 * atan( tan(setting/2) / (16/9) )        # independent of the output aspect
horizontal = 2 * atan( tan(vertical/2) * width/height ) # equals the setting only at 16:9
half-span at distance d = d * tan(vertical/2)
```

**Reuse it; do not re-measure it.** A changed setting or resolution is a RECALCULATION. What
needs a fresh measurement is a different runtime (VR is not established), or a mod that takes the
projection over. Routine pose verification is a separate, per-shot job and is not this.

Measured 2026-09-09 on Skyrim SE 1.7.104, free camera / normal player camera, by rotating a
position-pinned camera through known angles and fitting the frustum under which the two frames
register -- a measurement that depends on no renderer and on no knowledge of the scene:

| setting | output | vertical | horizontal |
|---|---|---|---|
| 80 | 3840x2160 | 50.524 / 50.539 | 79.998 / 80.005 |
| 100 | 3840x2160 | 67.684 / 67.698 | 99.999 / 99.997 |
| 65 (console `fov`) | 3840x2160 | 39.420 | 64.993 |
| 80 | 1600x1200 | 50.546 / 50.546 | 64.372 / 64.373 |

**The vertical angle is the same at both output aspects.** That is the finding, and it is what a
single-aspect campaign cannot see. Two earlier readings died on exactly that, and both are
history rather than alternatives:

- *Horizontal at a fixed 4:3 base.* It matched a 2026-09-01 measurement of ~50.5 deg vertical to
  half a degree, but only because it was paired with a WRONG setting -- 65 assumed where the game
  held 80, two errors cancelling. At setting 80 it predicts 64.37 vertical against 50.53.
- *Horizontal at the frame's own aspect.* It fits every 16:9 frame to 0.005 deg and is refuted the
  moment the output stops being 16:9: at 1600x1200 it predicts 64.37 vertical and 80.00
  horizontal against 50.55 and 64.37 measured.

**Where the setting comes from, and when it takes effect.** Read it from the profile's inis or
query it live; `shotplan.py frame --explain` does the resolution when that planner is available. Three measured facts:

- **The engine default with the key absent is 80** on SE 1.7.104 -- not the widely repeated 65,
  which is LE's. VR is not established. Record the provenance rather than treating it as read.
  Re-confirmed 2026-11-24 on a second MO2 instance with no FOV key in its profile INIs:
  `getini "fDefaultWorldFOV:Display"` through captured console returned `80.00` on DevBench 1.39.0
  (the marker failure noted under "Planning from records" did not recur), and a rotation fit gave
  79.9 horizontal / 50.53 vertical. A distance computed from an assumed 65 was 31% short of the
  frame it actually got ([finding](protocol-findings.md#planning-limitations)).
- **With the key set in more than one file the precedence is
  `skyrimcustom.ini` > `skyrim.ini` > `skyrimprefs.ini`.** Two measured pairs: custom's 110 beat
  skyrim's 95, and skyrim's 100 beat prefs' 110. State this as its own order, not as "the first
  file in a list" -- `INI_LOAD_ORDER` puts `skyrim.ini` first, and encoding precedence as a
  position in that list silently selected the wrong value by 14.5 deg of vertical angle until a
  review caught it. `custom` against `prefs` directly is untested; so is any other key.
- **A runtime `Utility.SetINIFloat` does NOT reach the active camera.** The query changes and the
  frustum does not, and a first/third POV cycle does not apply it either. The value is taken at
  initialization. The console `fov <deg>` command *does* change the active camera immediately and
  follows the same rule (measured at 65), but it is a different path from the ini.

An ini write, a setting query and a rendered frustum are three different things. When a claim
depends on the projection, check the captured frame's own pixel dimensions against the ini as
well -- a stretched or letterboxed output is not the aspect that was configured.

**To measure it on a runtime where it is not established**, do not crop a render against a game
frame. Pin the camera's position, rotate it by a known angle about its own up axis for the
horizontal angle and its own right axis for the vertical one, and find the frustum under which
the two frames register: with the position identical there is no parallax at any depth, so
`atan(n1*t) = atan(n0*t) + delta` holds exactly with `t = tan(fov/2)`. Fit each patch separately
and require them to agree -- a patch that fits at the edge of the search range is what two frames
with no rotation between them look like, and a patch containing a screen-space overlay cannot be
explained by any frustum. Record runtime, POV, effective settings, output dimensions and the
rotation magnitudes, and repeat at two magnitudes so a systematic error shows.

Rerender at the qualified projection and scoring resolution before transferring masks or pixel
counts into a matched comparison. Counts depend on FOV, crop and raster resolution even when a
subject stays fully hidden. A mismatched planning render can still support explicitly limited
identity or ordinary-occlusion observations; keep that evidence separate from matched pixel claims.

## Flat backdrop

Default for a test that compares or keys pixels, wherever the subject can be placed in an interior
cell that is not sky-lit: make everything behind the subject one flat colour with the cell's fog,
so the background cannot leak into a colour key or a difference mask. Stone, wood and foliage share
hues with skin, hair and coloured test markers; a flat background removes that confound instead of
tuning thresholds around it, and the frames are plainer for a person to read.

- Calls (vanilla `Cell`, interior non-sky-lit cells only): `SetFogColor(nearR, nearG, nearB, farR,
  farG, farB)` and `SetFogPlanes(near, far)`, called with the cell as `self` (`{"form": <cell
  formId>}`, from `inspect scene`). Check first that `GetParentCell` of the player is that cell and
  `IsInterior` returns true. Papyrus has no fog getter.
- Planes: `near` beyond the deepest part of the subject that must keep its own colours (back of
  the head, a quiver), measured from the camera; `far` nearer than the nearest background pixel in
  frame (usually the floor at the frame's bottom edge: camera height over the floor divided by
  `tan(vfov/2)`). Record both and the geometry they rest on.
- Choose a colour outside the scoring mask. Mid grey (128,128,128) is a starting point for
  hue or saturation keys. Lighting and tonemapping can shift the rendered channels. Run the
  **actual scoring mask** on the empty reference in the same crop, record the false-positive
  area and reject the setup if it exceeds the trial's declared tolerance. Use a saturated
  backdrop only when it is distinct from every subject and marker.
- Take the empty-subject reference frame under the same fog, so a presence or difference check
  compares like with like, and record the share of that frame within a few levels of its own median
  colour as the backdrop's own check. Check against the median, not the value set: the cell's lighting
  and tonemapping change it (grey 128 rendered as about (86, 92, 86)). Wait a few frames after the calls before the first capture; there is no
  readback that says the new fog is drawn.
- Restoring: the original values come from the cell record's lighting (XCLL) or its lighting
  template, read offline. A launch that never saves and quits the game needs no restore; one that
  continues or saves must restore and show it with a frame matching the pre-fog reference.
- Not feasible: exteriors and sky-lit interiors (the setters do not apply), tests where the
  background itself is measured (occlusion, lighting, fog, sky), and subjects that extend past the
  nearest background. Say in the run's contract why the backdrop is not used.

## Reading and derivatives

Keep raw files for scoring. Crop at native resolution and adjust brightness only in labelled
reading copies when a dark thumbnail is ambiguous. Inspect application, room, geometry, subject,
HUD/menu and actor pose before interpreting the test. For clips, verify actual transition content
and mark timing using the DevBench recording helpers; pixel statistics only prioritize inspection.
