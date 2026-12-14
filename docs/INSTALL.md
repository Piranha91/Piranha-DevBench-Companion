# Installation

The collection is four skills that work together and one Python harness inside the first of them.
Installing it needs this repository and Python. It needs no houseCARL, SkyWright or SkySteward
checkout.

Installing a skill selects nothing and authorizes nothing. The operator chooses the game instance
and what a session may do to it, each time.

## You need

| For | Requirement |
|---|---|
| Everything | Windows and Python 3. Offline validation used CPython 3.15.2 and its standard library. |
| Full offline tests | Git for Windows with Git Bash. Put `git` on PATH or install in its default folder. The shell fixtures locate Git Bash directly and separately exercise refusal of the Windows WSL launcher. |
| Driving a game | Skyrim Special Edition with SKSE, run through Mod Organizer 2, with [DevBench](https://github.com/alandtse/devbench) installed in the instance. A scratch test instance, not the one you play on |
| Recording | OBS Studio with its websocket server enabled, and ffmpeg |

What has been verified on which versions is in [SUPPORT.md](SUPPORT.md).

## 1. Get the skills where your client reads them

Pick one. Each keeps the four skills side by side, which they need: they link to each other's
references, and `skyrim-autopilot`, `devbench-screenshots` and `skyrim-benchmarking` rely on the harness in
`devbench-in-game-testing/scripts`.

**A. Claude Code plugin, loaded in place.** Clone the repository and start a session with it:

```
claude --plugin-dir <path to this repository>
```

The plugin is named `devbench-companion`; its skills are `/devbench-companion:devbench-in-game-testing`,
`/devbench-companion:devbench-screenshots`, `/devbench-companion:skyrim-autopilot` and
`/devbench-companion:skyrim-benchmarking`. This loads for
that session only and changes no settings. `claude plugin validate <path to this repository>` checks the
manifest and skill files.

**B. Copied into a skills folder.** For a personal install, a single project, or a client other than
Claude Code:

```
python tools/install.py --dest <skills folder>
```

`<skills folder>` is `~/.claude/skills` (personal), `<project>/.claude/skills` (one project), or
wherever your client reads skills. The installer copies the four skill folders with `LICENSE` and
`NOTICE.md` in each, refuses if one already exists (`--replace` deletes and re-copies those four and
nothing else), and can be previewed with `--dry-run`. The copy is self-contained: the checkout can be
deleted afterwards.

**C. Read in place.** Any agent can be pointed at `skills/<name>/SKILL.md` in a clone and follow its
links.

## 2. Check the install

```
python tools/run_offline_tests.py --skills <skills folder>
```

With no `--skills` it tests the checkout. It needs no game and takes about 15 minutes. What it covers and
what it leaves untouched are in [SUPPORT.md](SUPPORT.md). Add `--forbid-path <folder>` to fail the run
if anything under that folder is opened.

From an installed copy without the checkout, the same tests are:

```
cd <skills folder>/devbench-in-game-testing/scripts
python -m unittest discover -p "test_*.py"
python selftest.py --offline-only
```

## 3. Configure the machine

Nothing is required to import the harness or run the offline tests. To drive a game:

1. **Tell the harness where DevBench is**, if it is not on the default port: `DEVBENCH_PORT`, or
   `DEVBENCH_RUNTIME_JSON`.
2. **For launches**, create an MO2 shortcut for the instance's SKSE executable and pass it to
   `launch()` or set `DEVBENCH_LAUNCH`.
3. **For recording**, copy `skills/devbench-in-game-testing/examples/harness-config.example.json` to a
   file outside any repository, fill in your OBS and ffmpeg paths, your game's resolution and your
   recording policy, and set `DBH_CONFIG` to its path.
4. **Run logging is on by default**, into `%LOCALAPPDATA%\dbharness\runs`. `DBH_RUNLOG_PY=off` turns it
   off; `DBH_RUNLOG_DIR` moves the store.
5. **For the machine lock**, nothing is needed to start. If the machine runs heavy programs that a
   heavy job should wait for, or a Mod Organizer that should never count, list them in the lock's
   `settings.json`; see
   [the machine lock](../skills/devbench-in-game-testing/references/machine-lock.md).

Every setting, its default and what the harness writes on the machine are in
[`skills/devbench-in-game-testing/references/configuration.md`](../skills/devbench-in-game-testing/references/configuration.md).

If the machine previously ran this harness from a houseCARL fork, three settings have new names; the
harness reports an old name instead of reading it. The table is in the same reference.

## 4. First live use

The offline tests do not show that the harness drives your game. Before relying on it, run the live
self-test on an authorized scratch instance at the main menu. Identify the actual game PID
independently from the launcher and confirm it belongs to the approved instance.

```
python selftest.py --game-pid <game PID> --skip-danger
```

This starts a new game. Add `--teardown` only with authority to stop that game. The driver checks
the PID, process creation time, executable and runtime before shutdown. Use `--offline-only` for
fixture checks without a game. The [one-launch example](../skills/devbench-in-game-testing/references/unattended-driver.md#one-launch-example)
shows how to coordinate profile selection, a launch and cleanup from the same process.

Read the skill
`skyrim-autopilot` before launching the game from a script, and
[FOLLOW-UP.md](FOLLOW-UP.md) for the validation this repository still owes.
