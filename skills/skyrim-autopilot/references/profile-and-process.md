# Profile and process operations

**Class:** LIVING operational detail. Search [protocol findings](protocol-findings.md) before
changing these procedures. Use `dbharness` from the DevBench skill rather than duplicating clients.

## MO2 files

| File | Meaning |
|---|---|
| `modlist.txt` | `+` enabled / `-` disabled; top line is highest mod priority; separators end `_separator` |
| `plugins.txt` | `*` enabled, unstarred disabled |
| `loadorder.txt` | Ordered plugin names without an enable marker |

Read `ModOrganizer.ini` `selected_profile`. Close MO2 before editing its active profile or
selection; a running MO2 hands launches to its in-memory state. If an inactive profile is edited
while MO2 runs, prove it is inactive and keep later selection within the task's authority.
Snapshot all files the task will change; preserve encoding/newlines. A new plugin needs a mod
entry, enabled plugin entry and load-order entry. Use `arm_closure` / `set_arm` for disabling a
plugin and transitive enabled dependents, then `assert_arm` in the loaded game.

MO2 can re-sort files at launch/exit. Compare both semantic changes and ordering, then rerun the
preflight. Do not assume a different order is harmless or corruption without inspecting it.
`select_profile(..., restore=True)` checks its original backup before restoring.
`restore_loadorder` uses the explicit reference profile. Verify final file hashes against the
run's startup snapshot. Resolve stale backups using the
[profile recovery procedure](../../devbench-in-game-testing/references/harness-operations.md#preflight-and-profile-helpers).

## Launch and progress

Resolve the configured MO2 shortcut: its target is typically ModOrganizer and arguments select
`moshortcut://:<ExecutableName>`. Use `db.launch(shortcut, expected_instance=instance)`
then `db.wait_ready(limit=...)` in the same driver.
`launch()` resolves the shortcut itself and creates its target through WMI (`Win32_Process.Create`),
so MO2 is not inside the driver's job object, then checks that with `IsProcessInJob`; it returns
the window read-back plus the started `pid` (MO2's, not the game's).
`launch()` refuses, starting nothing, while any Mod Organizer is running, another instance's
included: MO2 would hand the shortcut to that process, which starts the game from its own
instance ([finding](protocol-findings.md#profiles-and-fresh-state)). Do not close a Mod
Organizer the run did not start; wait for it, or ask its owner.
Polling needs a deadline; a fixed startup sleep is not a readiness check. Read runtime discovery
if the default DevBench port is unavailable. Track the game and driver identities separately.

`dataLoaded` is a lifecycle milestone around the main menu. Check a suitable main-thread query
separately and start a fresh game through the harness. After world load verify the requested
cell, player, frame/clock progress and baseline image. Papyrus calls at the main menu need not
work; do not recover by loading an old save. `papyrus describe` is not a safe startup probe.

If frames stall, inspect foreground/window existence and open menus. On an authorized test
profile, `bAlwaysActive=1` belongs under `[General]` in the owning `skyrim.ini`. Avoid restoring
the game's window size as a way to activate it. Test OBS progress separately from game progress.

## Teardown

Track resources at acquisition, with enough process identity to avoid unrelated applications or
PID reuse. Use `db.teardown()` from the launching driver. A separate driver needs explicit
authority and `db.attach_game(pid)` with an independently verified game PID. Request normal
exit only while endpoint identity still matches,
then poll owned process state. Use the harness's established owned-process close path; any forced
termination must target the verified owned PID. Windows shutdown may take time after a process
has logically exited. A process-name search is discovery, not termination authority.

Stop/preserve owned OBS recording, close the harness OBS normally and restore the user's pair
after exit. Close owned MO2 separately so it cannot overwrite profile restoration afterwards.
Run each cleanup action even if an earlier action or logger fails. Record unsuccessful restores,
remaining processes and actual time. Never claim clean teardown solely because the cleanup code ran.
