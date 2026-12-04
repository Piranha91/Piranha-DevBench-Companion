# Harness operations

**Class:** LIVING operational reference. `scripts/dbharness.py` is the callable implementation;
inspect its signature before adding a call. Search [protocol findings](protocol-findings.md)
before altering an established procedure. Instance paths and confirmed policies come from
the machine's own configuration file (`DBH_CONFIG`; see [configuration](configuration.md)), not
from this reference.

## Preflight and profile helpers

| Helper | Use / postcondition |
|---|---|
| `popup_preflight(instance, profile)` | Read-only missing prompts/settings and warnings |
| `quiet_popups(instance, profile, consent=...)` | Apply authorized prompt fixes, read back correct INI and script winner |
| `vanity_preflight` / `quiet_vanity(..., consent=...)` | Check/disable player-camera orbit before filming with freecam off |
| `profile_inis` | Resolve actual INI ownership using `LocalSettings`; refuse an unknown owner |
| `arm_closure` / `set_arm` | Inspect/remove a plugin and transitive enabled dependents |
| `select_profile` / `select_profile(..., restore=True)` | Select with MO2 closed; restore the saved selection |
| `assert_arm(present=[...], absent=[...])` | Verify loaded plugins, with a known-present control |
| `restore_plugins` / `restore_loadorder` | Restore the specified baseline and report the change |

`bShowTutorials` and `bDisableAutoVanityMode` belong in `skyrim.ini` under their respective
sections, not a same-named section in `skyrimprefs.ini`. DevBench 1.33+ also blocks the idle auto-vanity
camera itself (config `disableVanityCamera`, default true; upstream says the INI cannot hold it off). With both on, the
player camera held still through a 150 s idle on 1.36.0 (2026-11-13, read from the recording); which of the
two does it is not tested yet, so keep both. `fAutoVanityModeDelay` is an INI setting:
`setgs` reports it NOT FOUND (1.36.0), so a runtime shortcut for the delay does not exist. INI collections are not a generic
"later file wins" chain. `quiet_popups` also verifies an installed Survival prompt replacement
by metadata and loose-script priority. It does not download a missing mod or reorder competing
providers without consent. Do not substitute blanket message-box suppression: it has not been
established to remove the game's modal wait. Confirm prompt removal in game on a new setup.

## Readiness and state

`configure` chooses port/runtime discovery and shot directory. `wait_ready` polls lifecycle;
`health_check` checks process identity but can include a failed `devbenchVersion` query.
Inspect that field explicitly. Use loaded-state and advancing-clock/frame checks for the stage
being measured; avoid treating main-menu limitations as proof of a broken loaded-game API.

Before a helper whose first action needs the main thread, wait for a successful harmless
main-thread query at the required stage. For a fresh game, `inspect kind=scene` must answer
successfully with no loaded cell before `new_game_at_cell`; an HTTP 504 is not that answer.
During this bounded startup barrier only, preserve transient busy/timeout responses and poll
within a deadline. Do not convert them to empty scene data, load an old save, or apply automatic
retries to mutation calls. A completed lifecycle wait alone does not pass this barrier.

`new_game_at_cell` / `new_game_at_ref` require main-menu state. `goto_cell` crosses cells;
`move_within_cell` uses an atomic marker move with a postcondition. `unpause` clears permitted
menus and proves clock movement; `assert_running` detects rather than changes state.
`protect_body` logs protective toggles. A returned failure marker from a measurement helper
must become a refusal in the caller, never a false negative.

## Bounded orchestration

`scripts/sessionguard.py` supplies hardware-independent building blocks:

- `Deadline(budget, reserve, clock=...)`: explicit monotonic allowance, cleanup reserve, capped
  waits. It is cooperative; set an external API/subprocess timeout at each blocking boundary.
- `AttemptBudget(limit, used=0)`: one declared task's allowance; restore `used` from its ledger.
  It can also enforce a total launch ceiling when the user explicitly asks for that separate limit.
- `ProcessOwner`: refuse accidental recording use by a different driver PID. It does not
  establish ownership of an external application or authorize adopting an existing output.
- `require_result`, `require_game_capture`, `require_frame`: reject explicit/missing evidence;
  return valid raw responses without inventing a verdict. Pixel meaning still requires inspection.
- `require_papyrus_call(..., returns_void=False)`: require successful invocation and a value,
  or an explicitly declared void return; see the API reference for nullable domain results.
- `CleanupSteps`: record each cleanup result and continue after an action or logger fails.

These primitives do not launch, kill, change profiles, infer process ownership or set experiment
thresholds. Drivers register cleanup for acquired resources and verify ownership themselves.
Their offline tests exercise actual failure paths. Run from the skill's `scripts` directory:

```text
python -m unittest -v test_sessionguard
python selftest.py --offline-only
```

When the project has a [run-logging adapter](run-logging-adapter.md), use it in a runnable
driver. Importing a pure helper is not a run.
Keep test output and live validation separate in the session record. A new driver still needs
its own stubbed orchestration check and an authorized live attempt for hardware claims.

### Attempt accounting

Define an attempt by the concrete outcome still being pursued, such as establishing a usable
fresh-game endpoint, verifying the nominated camera, or acquiring its required native baseline.
When the policy is three attempts, this means the first try plus at most two diagnosed retries
of that same task. A failure before a later task is reached does not consume the later task's
allowance. A launch is a resource event; it may encounter different tasks over its lifetime.

Keep task identity, success criterion, attempt number, observed failure, correction and result
in the run's persistent ledger. Consume before executing the task, save the updated count, and
record completion only after its postcondition passes. Use one `AttemptBudget` per unmet task,
initialized with its retained `used` count. Verified completion closes that retry sequence;
required revalidation on a later launch does not spend another task's allowance. If it fails,
record the reopened prerequisite and its evidence explicitly.

Changing the method, exception text, driver, filename or client does not create a new task or
reset its count. Do not split one unsuccessful outcome into command-sized tasks to renew retries.
Bounded readiness polls belong to one readiness attempt, not one attempt per HTTP poll.
After the third unsuccessful attempt, stop that task and its dependents, preserve the smallest
reproducible failure, and continue useful independent work. Diagnose earlier when evidence
already identifies a blocker; the allowance is not a requirement to repeat an unchanged failure.

Keep elapsed-time limits and cleanup reserves separate. Do not invent a session-wide launch cap
from this per-task rule. Existing authorization covers necessary diagnosed retries within scope;
ask only when changing scope, exceeding an explicit remaining limit, or requiring unavailable
authority. A user's newer limit supersedes an older packet; retain the history and update the
living run plan rather than silently starting a fresh ledger.

## OBS recording lifecycle

Read the already confirmed `video.policy` from configuration. On a new project only, establish
record/read/retention preferences before the first recording. `obs_find` searches registry,
Start Menu, running process, default directory and PATH; `ffmpeg_find` checks installed copies.
An absent default folder is not proof OBS is missing. Enabling its websocket or installing it
is a user application change and needs authority if none exists.

1. Use `video_setup` only when setup is needed, with the appropriate application state/authority.
   It creates the harness profile/collection. Launch it directly with `obs_launch`; do not switch
   a running user's collection. Preserve the user's state for restoration after exit.
   Before the first setup on a new machine, set `video.canvas` to the game's resolution and,
   without an NVIDIA GPU, `video.rec_encoder` (see obs-acquisition.md); `video.exe_match`
   defaults to `SkyrimSE.exe`.
2. Start with `video_start(out_dir, label, allow_display=False)` when game footage is required;
   check with `require_game_capture`. `video_start` may already have created OBS resources before
   raising, so register ownership/cleanup around startup, not only after a successful return.
3. `video_mark(label)` belongs to the driver that started the recording. Give marks enough
   separation for verification. Do not replace a failed mark with a guessed video timestamp.
4. `video_stop()` preserves the file and checks structure/decode. `video_verify_marks(path)`
   verifies correlation; `video_calibrate` measures timing offset from the file. The verifier's
   first argument is the recording path. A nonpassing verifier invalidates the required witness.
5. Use `video_ms_at(wall, marks, offset)` and `video_frame` to inspect actual test transitions.
   Keep sample time, mark log, raw recording and clip linked. The output-duration counter alone
   is not frame-accurate timing.
6. `obs_close()` closes the harness process and restores the user's pair after exit. If a run
   was interrupted mid-output, inspect ownership and output status before using the websocket's
   stop operation. Do not stop an unrelated output or silently adopt someone else's session.

Known starting configuration: game-capture window mode with executable matching. Search the
findings before replacing it with "any fullscreen" or enabling fallback. A regression calls
for comparison with prior successful footage and actual runtime state, not removal of the evidence bar.
