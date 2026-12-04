# DevBench — full API surface

Transcribed from the project documentation (`github.com/alandtse/devbench`), then corrected against
**DevBench 1.16.1 on a running SkyrimSE 1.7.104 (2026-09-05)** where a line says "measured", and
checked against **1.32.0 (2026-10-28)** and **1.36.0 (2026-11-13)** where a line names it. **`GET /api/tools` returns the
authoritative schema for the version actually installed** — prefer it whenever it disagrees with this file.

**Unknown request keys (1.24+).** A request carrying a key the tool does not declare still answers HTTP 200,
with a top-level `warnings` array added to the reply (`"unknown key(s) bogus; accepted: …"`, measured
1.32.0) and a warn line in `devbench.log`. Config `strictToolArgs:true` turns it into a 400. Read
`warnings` when a call seems to ignore an argument: a misspelt key is otherwise silent (still so on 1.36.0).

**Stringified arguments are coerced (1.35+).** A string such as `"true"` or `"20000"` is converted to the type the tool's
schema declares: `game setAlwaysActive {"enabled":"true"}` answered 200 on 1.36.0 (a 400 on 1.32.0), and
`wait {"hours":"1"}` waited one hour. The upstream note also lists `formId` as an alias for Papyrus form arguments; for
`self` it is not one: `self:{"formId":"0x14"}` is a 400 on 1.36.0 (“self must be "selected" or { "form": … }”).

**Blocking menus (1.34+).** While a menu that blocks play is open, every tool reply (not `GET /api/health`) carries
`blockedBy:[{name, hint}]`, the hint being the next call to make. Measured 1.36.0: at the main menu `inspect state` and
`menu list` carry `{name:"Main Menu", hint:"the game is at the main menu; load a save with game action=load or
loadLast"}`; in game with only the HUD open it is absent. `noNotices:true` on a call leaves out `blockedBy` and `notices`.

## Endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/mcp` | POST | MCP JSON-RPC 2.0 (streamable HTTP) |
| `/api/health` | GET | off-thread liveness — `{ ok, lastLifecycle, frame, lastTaskFrame, pendingTasks, pid, port, exe, vr }` |
| `/api/tools` | GET | **an object** `{ tools: [ { name, description, inputSchema, readOnly } … ], mcp_bridge: { exePath, args, mcpJsonSnippet, installCommand, note } }` — since 1.16 (a bare array before; measured 1.16.1) |
| `/api/tool/<name>` | POST | invoke a tool; body is tool-specific JSON |
| `/api/events` | GET | event stream; `?since=N` for polling, or SSE |

Bind address is always `127.0.0.1`. Port defaults: **SE/AE 8920, VR 8921**. On a busy port the
server takes the next free one and writes it to `Data/SKSE/Plugins/devbench/runtime.json` as
`{ "port": N }`. Since 1.16 it also writes `mcp-bridge.json` beside it at server start — the same
object `mcp_bridge` / `mcp_bridge_setup` return (measured 1.16.1). Under Mod Organizer 2 both files
land in the instance's `overwrite/SKSE/Plugins/devbench/` through the VFS, not in the game folder.
Since **1.18.1** the server also writes both files to `%LOCALAPPDATA%\devbench\<se|vr>\`, which a mod
manager's VFS does not redirect; `dbharness.base_url()` reads that mirror when no port is configured. The
mirror holds the *last* server's port until a new server rewrites it at start.

Handlers run on the listener thread and marshal to the main game thread via `MainThread::RunAndWait`
when they need game state, returning synchronously.

## `ping`

Self-test. Returns `{ "pong": true, "echo": <the args you sent> }` — measured 1.16.1 (the code is
older than 1.16; an earlier transcription here said `{ ok: true }`, which it never was).

## `mcp_bridge_setup` (1.16+, read-only)

Returns `{ exePath, args, mcpJsonSnippet, installCommand, note }` for `devbench-bridge`, a stdio MCP
proxy an MCP client spawns so the connection survives the game process restarting (a direct `/mcp`
connection dies with the process). The same object is `mcp_bridge` on `GET /api/tools` and the
`mcp-bridge.json` file. On 1.16.x the archive did not ship the exe and the bridge could not find
`runtime.json` under MO2. Both changed in **1.18.1**: the archive ships
`SKSE/Plugins/devbench/devbench-bridge.exe`, and the bridge also reads the `%LOCALAPPDATA%` mirror
(upstream `bridge/README.md`). The DLL never starts the bridge; only an MCP client does. Under a VFS the
`exePath` it advertises is reachable only by processes the manager launched, so a client needs an
on-disk copy. The harness does not use the bridge: it drives REST and re-reads the port per launch.

## `wait` / `sleep` (1.16+)

One argument, `hours`: an integer 1..100000 (a float, zero or a negative is a 400). Synchronous, no
menu UI: the handler checks the engine's own gate (`Actor::CanSleepWait`) and returns HTTP 200
`{ completed: false, reason: "blocked (see the in-game HUD message just shown)" }` when it refuses
(combat, trespassing, mid-air, hostiles nearby, guard pursuit) — the reason text is on the HUD,
not in the response, and it draws about a second later (measured 1.16.1). Otherwise
`StartWaiting` / `StartSleeping`, then `hours × 3600 / iSecondsToSleepPerUpdate + 1` ticks of
`AdvanceSleepWaitTick` inside one main-thread task (more than 20,000 ticks is a 400), returning
`{ completed: true, hours }`. `bSaveOnWait` / `bSaveOnRest` are forced off for the call, so no
autosave is written. The clock lands one tick past the request (+0.25 h at the engine default of
900 s/tick). Both tools leave the vanilla `Well Rested` spell on the player, bed or no bed.

**Since 1.35.0 `wait` also takes `ms`** (a real-time pause, 0–25,000) **or `until`** (one of `playerLoaded`, `noModal`,
`noMenu`, `noBlockingMenu`, `weaponDrawn`, `handsReady`, `castingArtLeft`, `castingArtRight`, with `timeoutMs` ≤ 25,000;
`{completed:false, reason:"timeout"}` when it does not hold). `hours` is an integer ≥ 1. Measured 1.36.0: `wait {ms:2000}`
returned `{completed:true, waitedMs:2000}` after 2.0 s, the clock advancing 0.011 h; **`wait {hours:24}` in a fresh game
returned `completed:true` in 1.6 s, `daysPassed` +24.08 h, and the game lived** (watched 12 s, frames advancing).

**Since 1.29.0 the engine advances the wait** (one tick per frame through `PlayerCharacter::Update`, as
with the Wait menu open; the handler polls until the sleeping flag clears). The call blocks for a few
seconds, the +1-tick overshoot is gone, and a new **504** "wait still running after N polls" means the
wait is still going: never retry it. `completed:true` says only that the flag cleared; read the clock
afterwards. **Measured 1.32.0 on SkyrimSE 1.7.104 (2026-10-28): `wait {hours:8}` in a fresh game returned
`completed:true` in 3.9 s, the clock went 8.11 → 16.22 h, and the process lived** (watched 12 s, frames
advancing; clean `qqq` exit). The crash record below holds for 1.16.1–1.28 only.

**Measured 1.16.1 on SkyrimSE 1.7.104 (2026-09-05): `hours` of 8 or more kills the game process
within seconds of `completed: true`** — exit code `0xC0000005`, no crash log from Crash Logger (8, 24,
72 h, six of six, separate fresh games; 1, 2, 4, 6, 7 h were fine). **Unchanged in 1.22.0** (the handler is
byte-identical; retested 2026-09-28), and the tick count matters too: with `iSecondsToSleepPerUpdate`
changed at runtime, 7 h at 57 ticks also crashed, 8 h at 17 ticks crashed, while 7 h at 29 ticks and 3 h
at 25 ticks were fine. Keep waits short at the default rate (7 h or less, which never crashed), or skip the
clock with `set gamehour` / `game advanceTime` (1.17.0+; 8 h survived on 1.22.0) when no simulated time
is needed.
Never retry a `wait` that returns a 504 — the ticks keep running on the main thread and a retry
queues a second full wait — but on this exe the crash line, not the 5,000 ms budget, is the limit:
289 ticks took under 0.1 s.

## `inspect` — read live state

One parameter, `kind`:

| kind | returns |
|---|---|
| `state` | engine / plugin info |
| `health` | `frame`, `lastTaskFrame`, `pendingTasks`, `pid`, `port`, `exe`, `vr` |
| `vm` | Papyrus VM metrics |
| `scene` | player context — cell, worldspace, position, weather |
| `mods` | active load order with indices |
| `player` | name, level, stats, equipped |
| `inventory` | items held; filters `formType`, `limit` |
| `quests` | journal with objectives |
| `effects` | active magic effects |
| `refs` | by `formId`, or `selected=true`, or enumerate loaded refs with `formType` / `radius` / `limit` |
| `registrants` | who registered what: `{ capabilities: { capture, inspect, menu }, consumers, registrations: [ { kind, name, atFrame, atEpoch, replaced } ] }` (measured 1.16.1) |
| `screenshots` | the game's own `ScreenShotN.png` files: `{ count, dirs, returned, screenshots: [ { file, path, bytes, mtimeEpoch } ] }`, newest first, 50 returned (measured 1.16.1) |
| `extensions` | consumer-registered extension kinds |

Thirteen kinds on 1.16.1. An unknown kind is a 400 whose message lists twelve of them — it omits `health`,
which still answers (measured 1.16.1). `state` carries `{ exe, pid, port, vr, frame, playerLoaded,
plugin, version }` — `version` is the running DevBench's, the cheap way to log which build measured a
run. Since 1.32.0 `state` adds `windowFocused`, `alwaysActive` and, when the window is in the background
with `alwaysActive` off, a `warning` that the engine is paused (measured 1.32.0).

**At the main menu `state` can answer 504** "main-thread task did not start within 5000ms … main thread
busy" for several seconds after `dataLoaded` (twice per launch on 1.32.0, about 37 frames in 5 s). Nothing
ran, so a read-only call may be retried; `health_check()` does, for up to 30 s. Since 1.35 the text continues "… and the
game frame counter has not advanced -- the game is paused, loading or hung; check blockedBy …" when the frame counter is
stuck (measured 1.36.0, on a game paused in the background); it still contains "did not start". On 1.36.0 the first
state read after `dataLoaded` answered 200 at once on every launch.

Later additions (upstream release notes and source, 1.23–1.32; those marked measured were seen live):
- `refs` (1.23+): enumerate by `model` (substring of the base's mesh path; statics and furniture). Each ref
  now carries `model`, `rotation`, `cell`, `bounds` (measured 1.32.0). An actor's `actor` block adds
  `alive`, `loaded3D` (1.25), `stamina`, `staminaMax`, `attackState` (1.28) — measured 1.32.0 on the player
  and a spawned guard, agreeing with `Actor.IsDead` and `Is3DLoaded`. A form that is not loaded returns
  `count:0`, not an error.
- `lights` (1.26+): lights in a ref or the scene, with a `coverage` budget; `player` adds a `hands` block
  (weapon/caster state, held lights).
- `draws` (1.30+): per-frame draw counts by pass and shader and GPU times. The first call installs renderer
  hooks and returns an empty window; do not call it inside a measurement without a control.

## `console` — run commands, capture output

- `action='exec'` — queue the command on the main thread.
  - `capture=true` fences it between markers. On 1.16.1 exec returns `{ queued:true }` at once and a
    read must wait for the command to run. Since **1.19.0** exec with capture returns only once the
    output has landed, as `{ queued:false, completed }` (`completed:false`: the end marker never came,
    lines may be incomplete). **504**: the begin marker never appeared and the command was **not run**.
    **409**: another capture is running. Never read after a refused exec: the read returns the
    previous capture's lines.
- `action='read'` — slice the fenced region out. Returns `{ markersFound, lines:[…] }`; since 1.19.0
  also `source` and `lossPossible`. `source:'buffer'` is complete. `source:'sampler'` (used when the
  game has stopped filling the buffer, as it does once the Console menu exists) keeps one line per
  frame, so a command printing several lines in one frame keeps only the last (`lossPossible:true`);
  `getav`, `getgs` and `getpos` are exact. Before 1.19.0 that state returned no markers at all.
- Since **1.22.0** `console exec "save <name>"` / `"load <name>"` are rerouted to `game` and return
  `{ redirected:'game' }`.
- Since **1.24.0** a hook on the console's print function collects every printed line between the markers:
  `read` reports `source:"print"` and `lossPossible:false` unless lines were dropped (more than 20,000 lines
  or 4 MiB; `diag.printDropped` counts them, 1.26). `buffer`/`sampler` remain only as fallbacks when
  `diag.printHooked` is false. The capture holds **any** plugin's prints between the markers, not only the
  command's. Since **1.28.0** exec with capture returns `lines` and `lossPossible` itself (no `source`, no
  `markersFound`); `maxLines` (default 200) bounds both. **Measured 1.32.0:** `getgs fJumpHeightMin` →
  exec `{queued:false, capturing:true, completed:true, lines:["GameSetting fJumpHeightMin >> 76.00"],
  lossPossible:false}` in 0.66 s; `help fJump 0` returned all its lines (1.22.0 in the same lab got the
  sampler and one line). `exec_read()` uses the exec's lines when present.

Documented as intended for `getav`, `getpos`, `help`.

**`markersFound: 0` means the fence was not found — that is missing data, not an empty answer.**

## `game` — saves

`action` one of `list`, `loadLast`, `load` (+`name`), `save` (+`name`), and since 1.17.0
`advanceTime` (+`hours`), since 1.22.0 `getTimeScale` / `setTimeScale`, since 1.29.0 `getDifficulty` /
`setDifficulty` (`level` 0–5 or `name`), since 1.32.0 `getAlwaysActive` / `setAlwaysActive`, since 1.33.0 `delete`
(+`name`).

- `delete { name }` (1.33.0+, SE/AE): removes a save through the engine's own Delete. Measured 1.36.0: `save hc136test`,
  `list` showed it (under MO2 the directory is `My Games/…/__MO_Saves/`), `delete` → `{deleted:true}`, gone from `list`, a
  second delete → 404.

Save/load/loadLast are **fire-and-forget**; watch the `lifecycle` events for completion. Since 1.22.0
`save` is queued through SKSE as `Game.SaveGame` (a synchronous save could deadlock), and `load` of an
unknown name is a **404** instead of a silent no-op.

- `advanceTime { hours }` (1.17.0+): non-zero, within ±100000. Writes the calendar globals
  (`GameHour`, `GameDaysPassed`, day/month/year) on the main thread and returns them. **Nothing is
  simulated** — no AI, no respawn timers. It is the day-rollover-safe form of `set gamehour`, not a
  substitute for `wait`. Within one day the response's `daysPassed` is the pre-jump value; the engine
  recomputes the fraction on the next frame, so read the clock again rather than trust it (measured 1.22.0).
- `setTimeScale { scale | freeze, holdMs, allowHigh }` / `getTimeScale` (1.22.0+): the engine's global
  time multiplier (the console's `sgtm`), 0.1–3 (10 with `allowHigh`), `freeze:true` = 0. It is a
  **lease** owned by the caller, 60 s by default (max 1 h), after which the game returns to 1. It
  returned once the engine ran at the requested speed on 1.22; since **1.26** it returns after `waitMs`
  (default 2000) with `{applied, effective, reached, state, note, …}` even while the engine is still ramping
  (measured 1.32.0: 0.5 requested, `effective` 0.709, `reached:false`, `state:"written"`); pass
  `requireReached:true` for the old 504, or poll `getTimeScale`. It is refused (409) while a recording or
  capture is in flight, and while it is not 1 `capture` is refused (409) unless `allowTimeScale:true`.
  **It is not the console `timescale` global** (game hours per real second) that `unpause()` and
  `assert_running()` watch through `gameHour`: a freeze stops `gameHour` and trips those guards.

- `getAlwaysActive` / `setAlwaysActive { enabled }` (1.32.0+): read or write the **live**
  `bAlwaysActive:General` (the INI is not edited). `enabled` had to be a JSON boolean on 1.32.0 (`"true"` a 400); 1.35+
  coerces the string. Both answer `{ alwaysActive, windowFocused }` (measured 1.32.0 with the window in front, round trip
  true → false → true). With it off the engine pauses when the window loses focus; config `alwaysActive:true` forces it
  on at data load.
  **Never set it false while the window is in the background or minimized** (the harness minimizes it by default).
  Measured 1.36.0: with the window minimized, `setAlwaysActive false` answered `{alwaysActive:false}` and the engine
  paused at once; every later main-thread call, including `setAlwaysActive true`, answered 504 "… the game frame counter
  has not advanced", so the game could not be set back remotely and the launch ended in a forced teardown.

## `menu`

`list` (`{ openMenus, messageBoxOpen }`), `describe` (active MessageBoxMenu body + buttons),
`accept` (answer by button index), `open name=…`, `close name=…`, `invoke name=<handlerName>`
(consumer-registered; `list` gives `registered` names, `describe` gives the descriptor).

`open`/`close` go through the UI queue and work for hub menus (TweenMenu, Journal Menu, MagicMenu).

## `camera`

`get` (POV, freeCam, position, angles), `setPov` (first/third/vanity), `freecam { on }`,
`drive { x, y, z, pitch, yaw }` (position is exact), since 1.24.0 `orbit` (hold the gameplay
third-person camera round the player, no free camera; `on:false` ends it), and since 1.25.0 `frame { formId,
side, aroundDeg, distance, eyeHeight, pitchDeg }` (aim an already-on free camera at a placed reference from
one of its sides).

**Since 1.25.0, while DevBench owns the free camera, `get` reports the driven angles exactly**, with
`camAngles:"freeCameraState"`; in any other state it reports the Euler decomposition below with
`camAngles:"worldEuler"`. Measured 1.32.0: drive yaw 2.3562, pitch 0.5236 → `camYaw` 2.3562, `camPitch`
0.5236, error 0 (position error 0/0/0 u). So check `camAngles` first: compare a `freeCameraState` readback
with the command, and a `worldEuler` (or keyless, ≤ 1.24) readback with the prediction below.

On 1.16.1 `freecam` is fire-and-forget (`queued:true`); poll `get` until `freeCam` matches. Since
**1.21.0** `freecam` and `drive` complete on the main thread before returning (`queued:false`; allow a
rendered frame before a capture), `get` adds `freeCamOwned`, `stateId` and `freeCamBackend`, and
`freecam`/`drive` **refuse (409) a free camera DevBench did not enable** (for example one entered
with console `tfc`). A poll written for 1.16.1 still works: it sees the flag on the first read.

`drive` angles are RADIANS and are applied faithfully. In the `worldEuler` case `get`'s `camYaw`/`camPitch` are two angles
of an XYZ Euler decomposition of the camera node's world matrix and are NOT the driven angles:
`camPitch` is zero at yaw 90 for every pitch, the reported yaw sign flips either side of an odd
multiple of 45 degrees, and near yaw and pitch both at a quarter turn the two keys are **absent
from the response** rather than zero. Compare a readback against a prediction of the readback --
`shotplan.py`'s `predict_readback`, or the expected values `shotplan.py devbench` prints per
shot (`shotplan.py` is an optional SkyWright tool; without it, derive the prediction from the contract below). Full contract, with the source it is derived from:
[command/readback](../../devbench-screenshots/references/camera-and-capture.md#the-commandreadback-contract).

## `record` — trajectories

- `action='start' intervalMs=<ms>` — pose + POV capture (config minimum 10 ms)
- `action='stop'` — writes `Data/SKSE/Plugins/devbench/recordings/recording_<stamp>.json`
- `action='status'`
- `action='replay' path=<file> restoreScene=<bool> coupling=<tier> force=<bool>`

Format `devbench-recording-2`, one step per line:

```json
{ "pose": [x, y, z, yawDeg, pitchDeg], "wait": 16 }
```

`meta.runtime.compat` (e.g. `["se","ae"]`, `["vr"]`) gates replay; `force` overrides a mismatch.

Since 1.19.0 (upstream, not exercised by this harness): `status` works before any recording; a second
replay while one runs is refused with 409 naming the active `runId`; the record/replay hotkeys and
console typing are dropped from recordings and filtered from old ones; `closeMenus` also applies after
a scene restore; the pose is interpolated every frame. Since 1.21.0 replay drives the recorded camera
exactly on flat runtimes too. VR input capture/replay (1.18.0) is VR-only and untested here.
`meta.coupling` may carry `{ "tier": "anchored" }` or `{ "anchorMs": N, "cellMs": N }`.

Coupling tiers: `anchored` (restore entry + time/weather), `cell` (restore entry),
`worldspace` (skip restore, assert worldspace only).

Ships with `GuardianStonesToWhiterun.json`. ~7× more compact than an all-console form and still
diffable.

## `papyrus` — call into the VM

- `list filter=<str> limit=<int>` — loaded script class names
- `describe script=<className>` — functions and properties with types
- `call { script, function, args?, self?, timeoutMs? }` — synchronous; returns
  `{ called, returned, returnedType }`

`self` is `{ "form": "0x14 | editorId" }` or `"selected"` (console/crosshair ref). Globals and
natives need no `self`. Accepts bool / number / string, `{ "form": … }` references, and scalar
arrays; since 1.28.0 a JSON `null` is None for an object or array parameter.

**Omitted arguments (1.25.0+): pass every argument.** An omitted trailing parameter is filled only from
DevBench's table of known vanilla defaults (reported under `filledArgs`, `source:"table"`); any other
omitted parameter makes the call a **400 that is not run**. Measured 1.32.0: `ObjectReference.Enable` with
no args → 400 "omitted argument(s) param1 (bool) have no known default … the call was not run"; with
`[false]` it ran. Parameters are named `param1`…`paramN` in the message. `fillNeutral:true` restores the
old padding (None/0/false/""), listing each fill and adding a top-level `warning`. Where the table does
match, the value is the real Papyrus default, which can differ from 1.22's neutral padding:
`PlaceAtMe aiCount` = 1 (was 0), `MoveTo abMatchRotation` = true (was false). Before 1.25 every omitted
parameter was padded with a neutral value, so a driver written then that omits an argument now fails with
a 400 instead of running.

**Forms behind custom scripts (1.28.0+).** A returned object whose script is a custom one now resolves to
its form, so the reply carries `formId` beside `scriptType` (on 1.22 `GetFormFromFile` on a script-bound ref returned
only `scriptType`). `PlaceAtMe` of a guard base returned `formId` on 1.32.0 and 1.36.0. **Measured 1.36.0:**
`Game.GetFormFromFile(0x060343, "Skyrim.esm")` on a loaded bench in the Bannered Mare whose own script is
`defaultBlockActivation` → `{formId:"0x00060343", formType:"61", scriptType:"defaultBlockActivation"}`. So it is
fixed for a ref whose own script is on the reference (measured 1.36.0). The original 1.22 failure was a different
shape, a ref whose **base** carries the script (Ustengrav's statue, `085CFD`, `dunUstengravStatueScript`); a
base-scripted ref is not re-tested. Keep `dbharness.runtime_formids` for identity.

Validate against the verified function signature. A successful void call such as
`ObjectReference.SetAngle` returns `{"called":true,"returned":null,"returnedType":"none"}`.
`sessionguard.require_result(..., required=["returned"])` deliberately rejects null;
it is the wrong validator for a void return. Use
`require_papyrus_call(response, "SetAngle", returns_void=True)`. This requires success,
the explicit return key and void metadata; it does not relax validation of errors or missing keys.
For a required value, `require_papyrus_call(response, label)` preserves false and zero but
rejects null. A legitimately nullable reference result needs explicit domain handling.
Successful invocation is separate from effect: verify the intended pose/state afterward.
`ObjectReference.SetAngle` on the player DOES aim him (yaw only -- the pitch argument is dropped;
the console `player.setangle x` form sets pitch), and it did NOT turn a STAT reference. One
earlier run saw it leave a first-person view unchanged and that has not reproduced. See
[the command/readback contract](../../devbench-screenshots/references/camera-and-capture.md#the-commandreadback-contract)
for the evidence, the angle conventions and the capture-time checks.

## Tools added in 1.31.0 (upstream; not exercised by this harness)

- `actor { action: listIdles | playIdle | stopIdle | status, formId, idle, loop, repeatMs, freezeAi }` —
  play an idle on a loaded NPC under a do-nothing package; 409 for the player or a dead/unloaded NPC.
- `forms { action: find | describe | headParts | plugins | asset }` — read-only search of loaded forms by
  type, name, model, plugin; every form carries `plugin` and `localId` (what `GetFormFromFile` takes).
- `capture { action: burst | status }` — a frame burst. It needs a registered capture provider; with
  `kind:"native"` it is a 400, so on a rig without a provider motion stays with the recording.
- VR only: `input device:vrTrackedSet action:reach`, HMD-driven replay.

## Tools added in 1.34–1.39.0

**1.36.1 (2026-11-21) adds no tool.** Its release notes list three fixes: the bridge bounds tool
deadlines and keeps uncertain outcomes (#182), task timeouts are reported without prescribing a
restart (#181), and injected VR grips raise button events (#187). That is the changelog, not a
measurement here.

**1.37.0–1.39.0 (2026-11-22/23), from the release notes only; not exercised here:** `actor` can run actors in
place (1.37.0, #190) and list and hide scene-graph nodes (1.38.0, #191); `record` records node transforms per frame
(1.39.0, #194). Read their call shapes from the installed `/api/tools` before use. **Smoked on 1.39.0 (2026-11-23):**
version reported, `blockedBy` at the main menu, two back-to-back `waitFor` steps in a scenario, console capture,
native capture and a free-camera `drive` (zero readback error) all behave as on 1.36.0.

- `map` (1.36.0): `get` → `{set, x, y, z, worldspace}`; `setWaypoint` at a Location's world marker (`location`,
  EditorID or FormID) or at `x, y, z` in a `worldspace` (default the player's), as a map click does, returning the
  waypoint and the previous one; `clearWaypoint`; `locate` reads a Location's marker position, worldspace and radius
  without changing anything (404 when the marker is not loaded). **Measured 1.36.0** from the Bannered Mare:
  `locate WhiterunLocation` → (21038.98, −7458.89, −3591.87) in `WhiterunWorld`, radius 0, exactly the position of
  `CenterMarkerWhiterun` in Skyrim.esm; set by location, get, clear, set by x/y/z in Tamriel and get all read back.
- `notice` (1.34.0): `post {key, text, severity info|warning|critical, source?, ttlMs?}` puts a `notices` array on every
  reply until `clear {key}` or expiry; `list`. Measured 1.36.0: posted, present on `inspect state`, absent with
  `noNotices:true`, gone after clear.
- `gfx` (1.35.0): `{op: get|set|call|batch, menu, path, …}` inside an open Scaleform menu. Measured 1.36.0: `get` on
  `HUD Menu` `_root` returned its members and the game ran on. Upstream warns a wrong `call` argument can crash the game.
- `input device:"mouse"` (1.34.0): `move`, `down`/`up`/`tap`/`click`, `status`. Measured 1.36.0 with the window minimized:
  `status` → `client {0,0}`, `windowFound:false`, menu cursor 3840×2160; clicks not tried.
- `menu readBook {formId}` and `menu autoDismiss {names}` (1.34.0): upstream; not exercised here.

## `scenario` — timed step lists, run server-side

Steps:

```json
{ "tool": "<name>", "args": { } }
{ "wait": 500 }
{ "waitFor": "postLoadGame", "timeoutMs": 30000 }
{ "waitUntil": "playerLoaded" }
```

- `waitFor` shorthands — lifecycle: `postLoadGame`, `saveGame`, `newGame`, `preLoadGame`,
  `dataLoaded`, `deleteGame`; menus: `{ "waitFor": "menuOpened", "name": "<menu>" }` and the same with
  `menuClosed`. General form: `{ "topic": "...", "match": { } }`. The spelling `"menuOpened/<menu>"` that this file
  used to give is a 400 "unknown waitFor shorthand" on 1.36.0 (whether an earlier version took it is not known).
  Measured 1.36.0: `coc`, then `menuOpened`/`menuClosed` with `name:"Loading Menu"` matched at 302 and 1,507 ms
  (`ok:true`). Since 1.33 a `waitFor` right after a `waitFor` resumes from the event the first one matched, so a load
  menu that opens and closes inside one poll is no longer missed (upstream; the pass above does not show the old race).
- `waitUntil` conditions — `playerLoaded`, `noModal`, `noMenu`, and (1.26+/1.34+) `noBlockingMenu`, `weaponDrawn`,
  `castingArtLeft`, `castingArtRight`, `handsReady`.
- Modifiers — `repeat` (≤1000), `continueOnError`, `async`. Since 1.35 `status` returns a step count plus the failed
  steps (`verbose`, or `from`/`limit`, for the transcript) and `action:"list"` lists retained runs.

Response: `{ ok, stepsRun, elapsedMs, results: [ { index, kind, ok, … } ] }`.

**Embedded tool errors fail the step (1.16, `ScenarioPolicy.h`).** A `tool` step whose HTTP-200
payload carries a top-level `error` that is non-null (and, if a string, non-empty), or `ok: false`,
is reported `ok: false`, keeps its full `result`, gains `errorCode` (the payload's, else 422) and
`error` (the payload's message, else "tool returned ok:false"), and aborts the run unless
`continueOnError`. Anything else — including a payload with no `ok` key at all — is `ok: true`.
Extension tools from other mods are the intended target; of the core tools, only a refused `wait` /
`sleep` (`{ completed: false, reason }`, no `ok` key) looks like a failure and is **not** caught.

## Events

Published on the shared `EventBus`; delivered as MCP `notifications` or REST `GET /api/events?since=N`.

- lifecycle — `postLoadGame`, `saveGame`, `newGame`, `preLoadGame`, `dataLoaded`, `deleteGame`
- UI — `menu`, `menuOpened`, `menuClosed`
- record — `record.started`, `record.stopped`
- scene — `scene.cellLoaded`
- health — `health.stalled`, `health.resumed`

## Configuration

`Data/SKSE/Plugins/devbench/config.json`, read at `kPostLoad`. All keys optional; missing file is
auto-created with defaults.

| key | meaning |
|---|---|
| `enabled` | start the server (default true) |
| `port` | SE/AE 8920, VR 8921 |
| `logLevel` | `trace` / `debug` / `info` / `warn` / `error` |
| `recordHotkey`, `replayHotkey` | DXScanCode ints; 0 disables |
| `recordIntervalMs` | pose sample period, min 10 |
| `loadSettleMs` | delay after restore-load before replay runs |
| `couplingAnchorMs`, `couplingCellMs` | scene-coupling tier thresholds |
| `cleanTransition` | force a loading screen during `coc`/`cow` restores |
| `stallWatchdogMs` | watchdog timeout; 0 disables; publishes `health.stalled` |
| `strictToolArgs` | 1.24+: unknown request keys are a 400 instead of a `warnings` entry (default false) |
| `alwaysActive` | 1.32+: force `bAlwaysActive` on at data load (default false leaves the INI's value) |
| `disableVanityCamera` | 1.33+: keep the engine's idle auto-vanity camera from taking over (default true); upstream says the INI cannot hold it off. Not tested here (see the findings) |
| `autoDismissMenus` | 1.34+: menu names hidden the moment they open (default `[]`); a message box is never dismissed this way |

A config.json written by an older DevBench is rewritten at load with the missing keys added ("config
migrated" in `devbench.log`); under Mod Organizer 2 that write lands in `overwrite/`.

## Consumer C ABI

`include/DevBenchAPI.h` + `DevBenchAPI.cpp`, MIT. Either a vcpkg overlay
(`cmake/ports/devbench-api/`, then `target_link_libraries(… DevBench::API)`) or a direct copy of
the two files.

After `kPostLoad`:

```c
if (auto* dvb = DevBenchAPI::GetDevBenchInterface001()) {
    dvb->RegisterTool("yourmod.action",
                      R"({"description":"…","inputSchema":{…}})",
                      &YourHandler, yourCtx);
    dvb->EmitEvent("yourmod.event", R"({"data":…})");
}
```

Handlers are C function pointers taking JSON and returning JSON, and **run on the server thread** —
use the SKSE task interface before touching game state. Registered tools appear on both MCP
(`tools/list` / `tools/call`) and REST.

Extensions (1.5.0+):

- `RegisterToolExtension("inspect", "yourmod.kind", descriptor, handler, ctx)` → `inspect kind=yourmod.kind`
- `RegisterToolExtension("menu", "handler_name", descriptor, handler, ctx)` → a menu handler
  (pre-1.5.0: `RegisterMenuHandler`)

Extensions surface in the base tool's schema and emit `notifications/tools/list_changed`. A tool
registered without an `inputSchema` is published with `{"type":"object"}` (MCP-valid) since 1.16.1;
earlier builds published `{}`.

## Build (only if working on DevBench itself)

xmake, C++23, CommonLibSSE-NG as a submodule.

```
git submodule update --init --recursive
xmake
```

Setting `SkyrimPluginTargets` to semicolon-separated game data paths auto-deploys on build.
