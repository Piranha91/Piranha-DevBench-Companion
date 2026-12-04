# DevBench domain protocols

**Class:** LIVING operational reference. Read only the section used by the experiment.
Before changing these procedures, search [protocol findings](protocol-findings.md).
Call shapes and version-specific limits remain in [api.md](api.md).

## Parsing and console

- `scenario run` carries `results` at top level; `scenario status` nests the completed run under
  `result`. Assert that the expected samples exist. Do not score an empty parse.
- `inspect mods` separates `plugins` and `lightPlugins`; concatenate both. Prove the query with
  a known-present plugin before concluding another absent. Resolve runtime FormIDs from the actual
  loaded indices, including light plugins, rather than the disk order.
- `inspect refs` positions are arrays. Enumeration is capped; resolve a known FormID directly
  rather than treating absence from a proximity list as absence from the world.
- Console execution is queued. Use `exec_read` to collect the fenced output; it returns CALL-FAILED
  for a refused capture (504: the command was not run; 409: another capture running) and, with
  `multiline=True`, for a read that may have dropped lines. `markersFound:false` is missing evidence. Prefer structured `inspect` and stateless prefixed commands.
- Do not use batch files for stateful selection or cell travel. A queued write needs a checked
  postcondition; a successful HTTP response does not establish the command's world effect.

## Actor placement and movement

- Gate an actor measurement on `Is3DLoaded`. A readable position does not prove loaded 3D.
- Use placed references, not base NPC records, for member calls. An unloaded or wrong target can
  produce a misleading "no such member" error. Check target identity before diagnosing the API.
- Move the player into a distant cell before spawning a new walker there. An unloaded reference's
  `SetPosition` can do nothing. After a move, verify position again after settling; the engine can
  relocate a body after the immediate postcondition passed.
- `PlaceAtMe` can return a script binding without `formId` for a scripted reference. Diff loaded
  references before/after and validate the spawned identity instead of reporting spawn failure.
- Prefer a package-free base; prove it static in the test cell before use. A scheduled clone can
  sandbox, leave or fast-travel despite commands. Clock setting alone does not remove packages.
- `PathToReference` takes a fraction, not a percentage. Its Boolean is neither an arrival nor a
  reachability verdict. Track positions, progress and package relocation with explicit 2-D/3-D
  distance. Predeclare tolerances and bounded re-issues in the experiment.
- The `map` tool's waypoint (1.36.0+) is the player's custom map marker, not a route: setting one
  computes no path and says nothing about whether the spot is reachable. Navmesh connectivity is
  still a walker's tracked positions. `map locate` is useful for choosing walk endpoints, since it
  reads a Location's world-marker position and worldspace without changing anything.
- `afWalkRunPercent` 1.0 is a package-free clone's ordinary walk, and `SpeedMult` sets its pace.
  0.0 does not move it at all: it stands where it is and the call does not return. That held on
  DevBench 1.16.1 and 1.32.0, in a vanilla cave and on a city-overhaul order. `path_async` refuses
  0.0 unless `allow_zero=True`, and it waits for or refuses a walker's previous unreturned call.
- Verify where a walker lands before each walk. A MoveTo right after a walk can drop the actor
  next to the marker instead of on it. `place_walker` checks the landing and re-issues the MoveTo.
- Put both ends of an obstacle-crossing test on valid navmesh, with the route crossing the spot.
  An off-mesh target tests the mesh edge; a target inside the obstacle cannot distinguish that.
- Actor `GetScale` includes race height. Calibrate readback at reference scale one. Do not assume
  runtime `SetScale` rescales the controller; reference scale, race height and pace are separate.
- For physics at cell load, read immediately when loaded using `read_at_load`, before navigation,
  menu polling or camera preparation delays. Movable objects can already have settled by then.

## Dialogue and scenes

- Verify signatures from the bundled Papyrus reference/current source. `describe` omits inherited
  functions and has crashed; an empty member list cannot prove absence. Avoid it when references suffice.
- Check the owning quest's running state before forcing a scene. Event-filled aliases may require
  the engine's own initiating event, so `Quest.Start` false / `ForceStart` no-op is not a content defect.
- For scene progress, poll `Scene.IsActionComplete` using the action's record Index, not its list
  position. Correlate with observed audio/subtitles. Use first-person frames for ambient subtitles.
- Do not use `GetVoiceRecoveryTime` or `GetDialogueTarget` as ambient-line instruments; they have
  failed known-speaking controls. An NPC greeting triggered by a nearby player can confound the test.
- `Say` of a Scene-subtype topic has been inert outside its scene. Use an appropriate generic topic
  as a content control. `Activate(player)` on an NPC can greet without opening the dialogue menu.
- For a repeated event, first observe the current occurrence end. Otherwise the same still-running
  event can be counted twice. Forcing establishes playable content, not a working natural trigger.

## Time skips

Use `set gamehour` for ordinary clock selection, while keeping AI state confounds explicit. On
DevBench 1.17.0+ `game advanceTime` is the multi-day form (it keeps `GameDaysPassed` and the date
consistent); like `set gamehour`, it simulates nothing.
Use native wait/sleep only when their own gate, bonus or hooks are the question. Consult the
API reference's tested duration limits before calling them; a large schema maximum is not a
proven safe duration. Read `completed` and `reason` inside each scenario step; an outer success
can wrap a refused wait. Verify clock movement and subsequent process health. Native wait/sleep
may grant rest bonuses without a bed and does not guarantee absent actors are re-anchored.
