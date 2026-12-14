# Writing an unattended driver

**Class:** LIVING guidance. Read this before writing any script that launches the game, runs a
whole schedule of captures or measurements with nobody watching, and shuts everything down.
Interactive use of the API is covered by `../SKILL.md`; this page is about the step from "I can
make the calls" to "a script makes them all, in order, and I trust what it wrote". Basis and
dated observations are in [protocol findings](protocol-findings.md) under *Unattended drivers*.

## Why this page exists

A driver reviewed only on paper fails in the first seconds of contact with the game, however
carefully it was reviewed. One campaign produced four such scripts in a row, each refused at
review for a different defect of the same kind, and none ever launched. The driver that then
completed was built the other way: it inherited from a driver that had already run, and its first
launch was a short smoke run. Every one of its failed launches was a guard refusing with a
diagnosis; none was a crash.

## One-launch example

[`smoke_driver.py`](../scripts/smoke_driver.py) is a starting point for a fresh installation.
It exercises a flat SE game, one named cell, one known-present plugin and an advancing game
clock. It runs once and records startup, launch, health, world and cleanup details in a new
output directory. It restores the selected profile. MO2 may rewrite profile files or the
overwrite folder, so use a prepared **disposable portable instance** and snapshot those
files separately. Choose a plugin specific to the intended profile as the positive control.
There is no save, planned capture or OBS recording. A failed assertion may request a
diagnostic frame.

Run only with approval for this specific instance, profile, launch, new game and shutdown.
From the installed skill's `scripts` directory, substitute the approved paths and values.
The lock's parent folder must exist. The output directory must be new.

```text
python idle_lock.py hold --lock "<run folder>/GAME-LOCK-smoke" --purpose "one authorized smoke" --max-min 25 --wait-timeout-min 30 --min-free-gb 8 -- python smoke_driver.py --execute --instance "<portable instance>" --shortcut "<SKSE shortcut.lnk>" --profile "<scratch profile>" --cell "<cell EditorID>" --plugin "<control plugin>" --out "<new output folder>"
```

The driver checks the inherited slot, reserves five minutes of a cooperative twenty-minute
budget for cleanup, and refuses to take over an existing session. Inspect `smoke.jsonl`
and the hold's output even on failure. If ancestry cannot be proved, inspect the remaining
processes before considering an [explicit attachment](harness-operations.md#readiness-and-state).
For interrupted restoration, preserve the startup SHA-256 and follow the
[recovery procedure](harness-operations.md#preflight-and-profile-helpers).

[The driver tests](../scripts/test_smoke_driver.py) exercise the real harness with temporary
profiles, fixture replies and simulated application boundaries. On 2026-12-14 the
installed example ran on Skyrim SE 1.7.104, DevBench 1.36.0 and MO2 2.5.2.
A validation wrapper added game capture, a controlled exception while recording
and separate restoration of changes to the profile's mod list and screenshot index.
The example alone does none of those three things. Add the camera, recording and
evidence checks your task calls for before relying on it for a measurement.

## The rules

**1. Prefer a driver that has completed against the real game.** If none exists for this
installation, start with the example above and validate it on the selected configuration.
When a proven driver exists, subclass it and write only what is new for this station (which references to find, what to place,
the schedule loop). Inherit unchanged: the launch and identity checks, the protection guard, the
response-unwrapping call helper (`ret()`), show/create with their settles, the landing and aim checks, the
capture with its holds, the recording, and the cleanup chain. A settle or an `Enable` that looks
redundant on paper is usually there because the game needed it.

**2. Never stand in for the harness with your own model of it.** A fake written from your own
assumptions cannot show that an assumption is wrong. Defects this has produced, all invisible
offline:

| Assumed | Actually |
|---|---|
| the health response has a `ready` field | it does not; read the fields the server really sends |
| `papyrus()` returns the function's value | it returns the **response envelope**; `ret()` returns the value, or `{CALL-FAILED: why}` — test with `failed(v)`, never truthiness (`False`, `0` and `None` are real values); `ret()` makes the call itself |
| an SKSE INI read takes the bare setting name | it takes `Name:Section`; a bare or absent name read back as 0 |
| `shot()` works once the game is up | it returns `CALL-FAILED` until `configure(shot_dir=...)` has run, and a driver that never inspects the result reports "completed" with no frames |
| the selected profile can be restored while Mod Organizer is open | Mod Organizer rewrites its INI from memory on exit; close it first — `select_profile` refuses otherwise |
| a created reference is visible once placed | it is created disabled; enable it, settle, then assert `Is3DLoaded` |

If offline tests are needed, drive the real harness module with only the transport replaced, and
replay **retained real responses**. Never invent a response shape.

**3. The first launch of a new driver is a smoke:** the shortest subset of the schedule that
exercises every moving part once — launch, arrival, placement, landing, aim, one state change,
one capture, recording, cleanup. It costs one launch and replaces rounds of paper review. Where
launches are gated by a reviewer, gate the *measurement*, not the smoke. A smoke frame that could
already show a scored answer is covered by rule 6.

**4. Expect guards to refuse, and treat each refusal as a measurement.** Diagnose from the run's
own artifacts — the raw call log, the progress file, the frames — before touching a guard. Narrow
it to the condition that can actually corrupt the measurement, show the changed guard still
refusing that condition, and record diagnosis, change and result for each try. Count tries toward
one outcome and stop at the attempt limit your project sets.

**5. The game clock is a dependency of the harness.** `unpause()` and `assert_running()` prove
the world is live by watching `gameHour` advance, and the capture path calls the latter. A driver
that wants a still sky must **slow the clock, never stop it**, and choose a rate at which the hour
still changes by several representable steps per frame. Assert the advance *within a scored
pair*, not against the setup hour. This is the console `timescale` global. DevBench 1.22.0's
`game setTimeScale` is a different control (the whole simulation's speed): a freeze stops `gameHour`
too, and `capture` refuses while it is not 1.

**5a. Frames that will be scored against each other share one weather and one hour — by
assertion, not by hope.** Outdoors the engine changes the weather on its own schedule, and rain,
snow or fog arriving between two captures is noise the size of the effect being measured. Before
the first scored capture of a block, force a clear weather and **hold** it: the console's
`fw <weather>` forces it at once but is not known to hold, so re-issue it on a short period (every
5–10 s) for the life of the block; or hold it from Papyrus with `Weather.ForceActive(abOverride =
true)` and end the block with `Weather.ReleaseOverride()`. Resolve the weather's FormID from the
records by EditorID rather than typing one. Whichever route is used, **read it back**: record
`Weather.GetCurrentWeather()` and `Weather.GetCurrentWeatherTransition()` with every capture, and
refuse a scored pair whose two frames differ in weather or whose transition is not complete.
Set the hour once at the start of the block (at the slowed rate of rule 5), record it with every
capture, and refuse a pair — or a comparison across launches — whose hours differ by more than an
increment stated in the plan: the sun's angle moves every shadow edge in the frame. How long a
forced weather holds has not been measured on this harness; that is what the read-back is for.

**6. Freeze what will be scored before scored frames exist.** Regions, thresholds, bands and the
scorer, each with a digest recorded in the run's ledger, composed mechanically from inputs that
were already frozen. A frame captured by a *refusal* before the plan is frozen may already show
the answer (a feature that is live at load is live in that frame): leave it unopened, say so, and
use it afterwards as a witness of the untouched state.

**7. Guards that protect a paired measurement should be scoped to what can enter a pair.**
- Freezing AI does not hold a post-load transient: an actor may still settle or walk for some
  seconds after the cell loads, and slowing the clock stretches that in real time. Sample every
  3D-loaded actor until two consecutive samples are still, then take the baseline.
- Assert movement *within* a scored pair; record movement between pairs. Refuse only an actor
  that can stand in front of a subject inside its region — one wholly behind the subject cancels
  out of a present/absent pair and its idle animation lands in that region's own floor.
- Exclude the player reference from actor guards. Read positions only of references that report
  `Is3DLoaded`; an unloaded reference returns a stored placement or garbage.

**8. Arrival and landing.**
- A cell with no EditorID cannot be reached by cell name. Arrive at a named neighbour, then move
  to a reference in the target cell, and assert the cell by **form id**, not by comparing
  stringified structures.
- The walkable mesh is not the collision surface. On uneven ground the body can settle tens of
  units from a height taken from the walkable mesh; `move_within_cell` refuses, correctly. Request
  the physical floor plus a small clearance, and if an offline render chose the pose, **re-render
  from the settled eye** before trusting any region cut from that render. Never hold the body at
  the render's height by other means when the claim is about what a player sees.
- A placed control object must be shown visible from the station *before* the launch that depends
  on it, and must not be a physics object left in mid-air. Inverting an existing render's depth
  buffer to find open sightlines is cheaper than guessing coordinates.

**9. Prove the instance is restored after every launch, including failed ones:** the selected
profile and the INI's digest, no game / Mod Organizer / recorder process left, and the recorder
back on the user's own profile and collection.

**10. Run a launch as a background process writing to a log file** — no `tee`, which masks the
exit code — and read it through its artifacts. A long path can silently yield nothing on Windows;
make "copied zero files" an error.

**11. A walking station is reviewed before launch and photographed where it fails.** The rest of
the skill's "Diagnose every failed trial from its pictures" depends on these pictures existing.
- **Check the route offline before launch.** Sample the walkable mesh along each route, from each
  marker outwards: a navmesh query tool at points every 10-20 u, or a trace built on the
  records. Refuse a start or target that lies on the edge of a navmesh triangle with no
  neighbour beyond it, or next to a gap or a rise above the measured step limit (refused at 76 u
  above the feet, measured). Put markers well inside a triangle.
- **Low views at every marker.** Besides any high cameras, give every start and target marker at
  least two cameras with the eye 50-120 u above the ground, perpendicular to the route from
  opposite sides. Check each eye is in open air (not inside rock or a wall) before the launch.
- **The confirm pause is a station review.** The confirmation file carries a `STATION:` line naming
  what the stills show at the start and the target, e.g. "start at the foot of an ~80 u rock face;
  route detours west". A confirmation without it is refused. The clothed check stays as it is.
- **Capture at the failure.** When a move call returns failure or a trial times out, take two stills
  at once, before the next trial: a low side view and a high view, both centred on the actor's
  position. Record the paths in that trial's row.

## What the driver's own result must let a reader check

Per launch: the driver's digest, the schedule's digest, where it stopped and why, and the restore
evidence. Per capture: the asserted state of every switched reference, the drift of each subject,
actor movement, the clock's advance inside the pair, and the frame's path. A reader should be
able to tell a completed run from a refused one, and a refusal's reason, without opening a frame.
Per failed trial: the paths of its stop-point stills and the one-line diagnosis written after reading
them, or UNDIAGNOSED with what was checked.
