# DevBench protocol findings

**Class:** LIVING evidence guide. Current rules live in `../SKILL.md`; this file explains
their basis and limits. Search the relevant topic before changing a rule. Installation-specific
run logs, frames and exact measurements belong in the project's research corpus, not this skill.
The earlier entry document is recoverable in git history; local projects may also retain snapshots.

## Search map

| Topic | Relevant findings |
|---|---|
| Health, startup, pause, main thread | Readiness is several observations |
| OBS, capture, focus, recording ownership | Recording and capture |
| Partial, shape, crop, contrast, drift, background, repeat | Measurement validity |
| Parser, refusal, tests, mutation, cleanup | Instrument tests |
| Walking, dialogue, time, describe, unloaded references | Domain findings |
| Driver, smoke launch, timescale, settle, guard scope, exterior, shadow | Unattended drivers |
| New DevBench version, what changed and what was re-tested | Version adoption |

## Readiness is several observations

- The server has answered while the game was still loading. A lifecycle milestone did not
  guarantee that a required main-thread command completed. Preserve both observations and the
  command's error; do not promote an outer `ok` into success of an embedded failed query.
- A modal, tutorial menu or lost focus has frozen game time while queries still responded.
  Repeated positions in that interval described a paused world. Menus and foreground state are
  diagnostic observations, not proof of a particular cause until a controlled change restores progress.
- A single health snapshot, even if logged repeatedly, says nothing about health throughout a
  later capture-acquisition window. Time-stamped checks and actual frames are required for that claim.
- Fresh-game prisoners have died during unattended setup, followed by an automatic save load.
  Later queries were plausible but the experiment no longer had fresh state. This motivates
  player protection and explicit death/state guards, with exceptions for combat experiments.
- On DevBench 1.32.0 the first `inspect state` after `dataLoaded` answered 504 "did not start …
  main thread busy" on every launch (four of four, about 37 frames in 5 s), where 1.22.0 had answered
  at once. A version check made right after `wait_ready` refused the whole run until `health_check`
  retried that one read-only case (2026-10-28).

## Version adoption: DevBench 1.22.0 → 1.32.0 (2026-10-28)

One fresh-game arm and one acceptance launch on a minimal profile, SkyrimSE 1.7.104. Changes were read
from the upstream diff first; each claim below was then seen live. What the source says but no run
tested is marked as such in `api.md`.
- The 8-hour `wait` that killed the game on 1.16.1–1.22.0 completed and the game lived (clock +8.1 h,
  3.9 s). One arm only; 24 h and changed tick rates are not re-tested.
- Omitted Papyrus arguments: 400 and not run, unless DevBench knows the default (1.25 change). This
  breaks drivers written for older versions that call `Enable`/`Disable` with no argument; they need
  the argument passed.
- The free-camera readback equals the command while DevBench owns the camera (`camAngles`), so the
  prediction method in the screenshot skill applies only to the `worldEuler` case.
- Console capture switched to the print hook (`source:"print"`): multi-line output arrived complete in
  a lab where 1.22.0 kept only one line per frame.
- The harness's own live selftest passed with no unknown-key warnings (64 pass, 5 skips by design).

## Version adoption: DevBench 1.32.0 → 1.36.0 (2026-11-13)

Six lab launches on a minimal profile (vanilla plus Crash Logger, Address Library, the Survival-prompt fix), SkyrimSE
1.7.104, window minimized by the harness throughout; recorded, and the recordings read.
- The harness's live selftest passed with the 1.32.0 split (64 pass, 0 fail, 5 by-design skips) on its second run. On
  the first run **the game crashed** in the cross-cell arm (Bannered Mare → Dragonsreach), on the render thread
  (`SkyrimSE.exe+154BC2B`, a null light in a lighting pass); devbench.dll was not on the stack, and no earlier lab crash
  log shows that address. One crash in two runs: not attributed to 1.36.0, not ruled out. The crash stays unattributed; a second crash at
  `SkyrimSE.exe+154BC2B` on 1.36.0 reopens it as a possible regression.
- **Seen again 2026-12-04**, same game and DevBench versions, in the same arm (the travel back to Dragonsreach),
  2 min 42 s after the game started: an access violation on a null light in a lighting pass at `SkyrimSE.exe+154BC2B`,
  with no devbench frame on the probable call stack. It was the first of two selftest runs that day; the second passed
  (58 pass, 0 fail, 6 by-design skips, the count after the skip-accounting fix). Crash logs on the same machine show
  this address three more times in late November with DevBench 1.39 loaded, each naming a different mesh. So: two
  crashes in the four selftest runs recorded here on 1.36.0, and the address is not specific to 1.36.0. Still unattributed. After it,
  `goto_cell` spent 8.6 minutes on three full load waits before failing, because it does not check between tries
  that the game process still exists. A crash in the cross-cell arm is a reason to rerun once and to report it, not
  a self-test regression by itself.
- `wait {hours:24}` completed (+24.08 h, 1.6 s) and the game lived, the second rung after 1.32.0's 8 h. The crash every
  skill once warned about is gone for 8 h and 24 h on 1.29+; changed tick rates are still not re-tested.
- **`setAlwaysActive false` with the window minimized paused the engine at once, and the call to set it back never
  ran** (504 "frame counter has not advanced"); every later main-thread call failed until a forced teardown. On 1.32.0
  the same round trip passed with the window in front (before the harness minimized by default). A driver must never
  turn it off on a background window; the background-pause question is answered for this rig.
- `GetFormFromFile` on a loaded ref whose own reference carries a script returned `formId` with `scriptType` (1.28
  change seen live): fixed for that shape (measured 1.36.0). The 1.22 failure was a ref whose base carries the script
  (Ustengrav `085CFD`); a base-scripted ref is not re-tested, so keep `dbharness.runtime_formids` for identity.
- The scenario menu wait is `{"waitFor":"menuOpened","name":…}`; the `menuOpened/<name>` spelling this skill gave is
  refused on 1.36.0. A coc followed by two menu waits passed.
- New since 1.32: `blockedBy` on replies at a blocking menu (seen at the main menu), stringified-argument coercion,
  `wait ms`, `notice`, `map` (agreed with Skyrim.esm), save `delete`, `gfx get`. Details in `api.md`.
- **Idle auto-vanity is not settled.** `setgs fAutoVanityModeDelay 10` answers "NOT FOUND": the delay is an INI setting
  (`[Camera]`), not a game setting, so the 40 s idle of the planned test (with DevBench's `disableVanityCamera` off) ran
  under the engine's own delay and showed no orbit; it tested nothing. With both guards on (INI key and
  DevBench default) the camera held through a 150 s idle on the production profile, recording read. A fair test idles past the INI delay, or sets it
  in the profile INI, with the DevBench setting on and off.

## Recording and capture

- OBS game capture has produced usable recordings and verified marks in prior runs. A later
  acquisition failure does not establish permanent incompatibility. Compare the successful
  procedure, current settings, process/window state and concurrent software before redesigning it.
- Game-source acquisition has failed while display fallback recorded a different application.
  Those files decoded and had bright pixels. Neither property identified the game or the test.
  Required game footage therefore needs explicit source policy and inspected content.
- Window capture mode matched by executable has worked where OBS's "any fullscreen" selection
  followed the foreground application. The match includes the executable, not only the window
  title. Replacing it with fullscreen matching can reintroduce a known focus dependency.
- Switching OBS scene collections live has crashed during source cleanup. Launch directly into
  the harness collection, close there, then restore the user's last-used pair on disk.
- OBS layout reloads have put overlays off-canvas while rendering stats looked healthy. Reapply
  layout and inspect the first actual content. Output duration and frame time have differed;
  calibrate marks against the file rather than assuming a fixed offset.
- With OBS 32.1.1 and obs-websocket 5.7.3 on 2026-12-14, the recording finished
  but OBS timed out waiting for the websocket close handshake. Plugin shutdown
  finished only when the client process exited. After checking ownership and
  stopped outputs, disconnect the client before asking OBS to close. Restore
  the selection only after confirming process exit. Closing the socket immediately
  produced code 1006 (EOF) on a repeat. Waiting up to one second for the peer
  produced code 1000 and the application exited normally.
- A second client did not inherit the first client's in-memory recording/mark ownership.
  Keep one owner or implement an explicit, tested transfer; an attach is not a transfer.
- A driver crash has left OBS recording and prevented the next start. Cleanup must stop/preserve
  owned output on failure. Never stop a pre-existing user recording to make a test start.

## Measurement validity

- A binary whole-reference scorer called partial loss complete disappearance. A multi-shape
  object needs a partial state and evidence at the scope of the reported shape.
- Whole-object and per-shape scorers once selected different references inside the same function.
  Their apparently precise numbers contradicted each other. Share reference selection and test
  both levels against constructed ground truth.
- A culled rear shape may already be hidden behind a drawn front shape. Whole-reference visibility
  plus per-shape culling cannot establish missing visible pixels. The fixture must reject this
  healthy counterexample before claiming a visual defect.
- Comparing two states with the occluder active in both could not distinguish subject loss from
  a change in the background. The complete subject-present/absent × occluder-off/on comparison
  exposed the missing control. Preserve original frames; missing combinations cannot be reconstructed.
- Overall drift passed while drift in one shape's region failed. Apply reference validity at
  every reported scope. Low contrast, changing background and unstable repeats each require their
  own refusal; a elapsed wait alone is not reference validation.
- Equal pixel counts hid spatially different masks. Repeatability needs spatial agreement, not
  merely similar totals. Overlapping boxes still do not label individual shape pixels.
- A distance ladder reproduced historical coarse states, but an off-axis control refuted the
  distance-only predicate. Scope fitted terms to the tested geometry and retain lateral,
  near-eye, transformed-geometry and camera-mode limitations until discriminating controls exist.
- Early arming observations coincided with script boundaries and camera cycles. Later attempts
  failed under similar recipes, and subsequent readings were withdrawn because references were
  incomplete. Script ownership, camera mode, process state and environmental interference remain
  possible factors; no universal re-arm recipe follows from these observations.
- A body that the engine pushed out of an initial overlap at cell load read a wrong pose: several
  units low and turned most of a right angle, on two duplicate copies, while every frame showed it flat
  where expected. After a small impulse the same references read a sane pose. Check positions read
  at load against a frame or a post-disturbance read before scoring them.
- A level camera at a support's height cannot read a sink into that support: anything below the
  support's top plane hides behind its front edge, so a sunk body and a resting body show the same
  bottom line. Pitch the camera down until the support's top surface and the body's resting line are
  both visible, and compare the same feature against a reference showing the same face.

## Instrument tests

- A local driver rejected a successful void Papyrus return as missing data, after its fake
  sequencing tests passed. The actual payload included `called:true`, `returned:null` and
  `returnedType:none`. Validate against the declared signature and test the production response
  guard with recorded payloads; keep invocation success separate from observed mutation effect.
- A total launch counter stopped camera verification after an unrelated startup failure.
  Count retries by the same unmet outcome. A task not reached has not been attempted; changing
  scripts or methods does not renew attempts at the same outcome. Retain total launches as cost
  history, separately from the user-selected per-task retry limit.

- Printing per-shape results without assertions let contradictions pass the suite. A later
  refusal-reason assertion was unreachable; missing and incorrect reasons also passed.
  Exercise the actual assertion with incorrect values/reasons and demonstrate failure.
- A teardown logging call supplied the same keyword twice and raised before restoring anything.
  Drive the real orchestration under stubs; test failures in cleanup and logging as well as setup.
- A budget captured in a Python default argument ignored later changes to the configured value.
  Pass limits explicitly or resolve them at construction; use an injected clock for boundary checks.
- A timeout checked only between operations cannot stop a blocked external call. Cap that call's
  own timeout and preserve cleanup time. Do not describe a cooperative deadline as a hard process kill.
- Repeating the same class of contradiction while changing interpretations is a design signal.
  A smaller discriminating example is the next useful test; another growing survey is not evidence.

## Domain findings

See [domain protocols](domain-protocols.md) for the rules these observations support:

- Unloaded references have returned stored or misleading positions, and a path call has returned
  a clean false on an actor absent from the loaded world. `Is3DLoaded` separated those cases.
- Walking has returned true on early release and package-driven relocation, and false on partial
  progress. Scheduled clones have left the test cell. Prove a walker static per cell and use its
  trajectory/position, not the latent Boolean, as the arrival evidence.
- Targets beyond navmesh made commanded walkers stop at the edge regardless of the obstacle
  beyond it. Placing an actor inside a solid did not reliably push it out. Neither is a solidity test.
- Reference scale changed render/pace without establishing a proportional controller change;
  race height behaved differently. Measure the controller rather than deriving it from visual scale.
- `papyrus describe` has crashed both in loaded games and at the main menu, and returned empty
  lists before initialization. Earlier advice to prefer the main menu was superseded by the
  main-menu crash. A complete reference is safer than speculative discovery in a live experiment.
- A scene's action-completion flags tracked individual lines when indexed by record action Index.
  Voice recovery and dialogue target readings did not track ambient lines. Forcing content bypasses
  its normal trigger, so successful forcing is only a content control.
- Long native wait/sleep calls killed a tested runtime; refused waits could look successful inside
  scenario wrappers. Read each tool's own result and current version notes in the API reference.

- **An initially disabled placed actor enabled at runtime appeared away from its editor placement.** It landed on the same storey,
  several body widths to the side.
  - Observed several times in one exterior, across load orders that differed in the surrounding mods, including the actor's own mod
    alone.
  - A read before `Enable` returned the editor placement. The first read after `Enable` already showed the new position.
  - The recording showed the body fading in at the new spot rather than walking there.
  - The landing spot was not the same on a repeat launch.
  - The actor bases carried no AI packages, and the nearest navmesh lay close to the editor placement, so neither package travel nor a
    navmesh snap explains the move.
- **Consequences:**
  - A storey reading taken after `Enable` holds.
  - A look at the body is a look at where the engine put it, not at its editor placement. It cannot stand in for a test at the
    placement itself, such as a body-inside-a-mesh question.
  - Read the position before and after `Enable`, and report the horizontal offset beside the storey.
- **Cause unresolved.** Two tests would decide it:
  1. In one session, enable the reference, record where it lands, `Disable` it, `SetPosition` it back to the editor placement, and
     `Enable` it again. Compare the two landing points.
  2. Place a package-free clone (the player-base stand-in) at the same editor point, and compare where it settles.

  If the same reference lands at varying points but the clone stays put, the move belongs to enabling a placed actor rather than to
  the geometry.

## Unattended drivers

Observations from one campaign of two exterior stations (2026-09-19/20). Current rules are in
[writing an unattended driver](unattended-driver.md); exact figures stay in the project corpus.

- Four drivers written from a model of the harness were each refused at review and none
  launched; their defects were all return shapes and preconditions re-implemented from memory
  (a health field that does not exist, the response envelope taken for the value, an INI read
  without its section, no shot directory, the profile restored with Mod Organizer open, a
  created reference asserted visible while disabled, settles removed). A driver that subclassed
  one which had already run completed both stations; every failed launch before it was a guard
  refusing with a diagnosis.
- Stopping the clock (`timescale 0`) is incompatible with the harness: `unpause()` refused at
  once, and `assert_running()` inside the capture path would have refused every capture. Slowing
  it worked. At the default rate the hour advanced visibly between two captures of one pair.
- Freezing AI did not hold a post-load transient: one actor settled vertically between captures,
  then walked several units once the clock was slowed and the same transient took longer in real
  time. Sampling until two consecutive samples were still, then taking the baseline, held.
- A view-corridor intrusion guard much wider than the scored regions refused a healthy scene; a
  movement guard measured against the setup baseline refused a settle that lay between pairs and
  could enter no contrast; an actor guard that did not exclude the player refused on the player.
- The walkable mesh lay tens of units below the collision surface on a rocky shore; the landing
  postcondition refused, and a re-render from the settled eye was needed before any region cut
  from the offline render could be trusted.
- Run-time `Disable`/`Enable` of an occlusion primitive took effect within one session, in both
  directions, in an exterior; culling was also live at cell load with no toggle issued.
- An object hidden by occlusion culling **kept its sun shadow**. Outdoors a culled subject's
  pixel contribution therefore never fell to zero; what remained was a flat slab at its foot.
- Weather was left to the engine on a later town campaign (2026-09-20) and it rained: two captures
  of an unchanged scene differed over 4–10% of the frame at the registered threshold — the size of
  the effect — so whole-frame counts could not see a culling the frames showed plainly, and only
  masked regions could have. Nothing in the driver forced, held or recorded the weather or compared
  the hour across captures. Rule 5a of the driver page is the response; it is not yet exercised.
- One unattended campaign failed five times for five different reasons, two of them after most of
  its captures were taken (an actor entering a scored pair; a camera-state assertion). A scorer
  that refuses a partial set then labels nothing. A refusal inside one pair should cost that pair,
  retried, not the launch.
- A refusal's failure frame, captured before the plan was frozen, showed the feature-on state
  (the feature is live at load). It was left unopened until the plan's digest was recorded and
  then served as a witness of the untouched state.

## Source hierarchy

Use installed tool schemas for signatures and inspected source for helper behaviour. Use dated
game observations for empirical limits, scoped to their configuration; user decisions govern
authority. Keep new contrary evidence alongside its affected rule and supersede earlier claims
explicitly. Do not erase a failed approach's record or copy its instructions into current guidance.
