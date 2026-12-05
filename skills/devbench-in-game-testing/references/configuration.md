# Configuration

**Class:** LIVING reference. Everything the harness reads from outside a driver script: environment
settings, one optional JSON file, and what it finds on the machine. `scripts/dbharness.py` is the
implementation; when this page and the code disagree, the code is right and this page is wrong.

The harness needs no configuration to import or to run its offline tests. It reads no other project's
checkout, and it writes nothing outside the folders a driver gives it, except the per-user state
listed at the end of this page.

## Settings

| Setting | Read by | Meaning | Without it |
|---|---|---|---|
| `DEVBENCH_PORT` | `base_url` | DevBench's port | the port in `DEVBENCH_RUNTIME_JSON`, then DevBench's own `%LOCALAPPDATA%\devbench\se\runtime.json` mirror (DevBench 1.18.1+), then 8920 |
| `DEVBENCH_RUNTIME_JSON` | `base_url` | Path of the game's `Data/SKSE/Plugins/devbench/runtime.json` | as above |
| `DEVBENCH_LAUNCH` | `launch` | Path of the MO2 shortcut (`.lnk`) that starts the game | `launch()` needs the shortcut passed, and refuses otherwise |
| `DEVBENCH_WATCH` | `launch`, `launch_window` | `1` leaves the game window up instead of minimizing it | minimized |
| `DBH_CONFIG` | `video_configure` | Path of the machine's JSON file, below | the two settings below, then a search |
| `DBH_OBS_EXE` | `obs_find` | Path of `obs64.exe` | a running OBS, the registry, Start Menu shortcuts, the default folder, PATH |
| `DBH_FFMPEG` | `ffmpeg_find` | Path of `ffmpeg.exe` | installed copies and PATH |
| `DBH_OBS_VERBOSE` | `obs_launch` | `1` adds OBS's `--verbose` flag | off |
| `DBH_RUNLOG_PY` | import | Path of another [run-logging adapter](run-logging-adapter.md), or `off` | waits are logged through `scripts/runlog.py` |
| `DBH_RUNLOG_DIR` | `runlog.py` | The run log's store | `DBH_DATA_DIR\runs`, then `%LOCALAPPDATA%\dbharness\runs` |
| `DBH_DATA_DIR` | `runlog.py` | A folder whose `runs` subfolder is the store | as above |
| `DBH_SESSION_ID` | `runlog.py` | A label stamped on every run this process records | no label |

`configure(port=, runtime_json=, shot_dir=, recording=)` and `video_configure(...)` in a driver win
over all of these. The shot directory has no environment setting: pass it to `configure` or per call.

The `se` in the mirror path is DevBench's folder for the flat (SE/AE) runtime. For VR, pass the port
or the runtime file explicitly; see the support notes in the repository's `docs/SUPPORT.md`.

## The machine file

`DBH_CONFIG` names a JSON file kept **outside any repository**: it holds this machine's paths and the
recording policy its user confirmed. Only its `video` object is read; other keys are ignored, so the
same file can carry settings for other tools. A template is
[`examples/harness-config.example.json`](../examples/harness-config.example.json).

| `video` key | Meaning | Default |
|---|---|---|
| `obs_exe` | Path of `obs64.exe` | found, as above |
| `ffmpeg` | Path of `ffmpeg.exe` | found, as above |
| `ws_config` | Path of obs-websocket's `config.json` | `%APPDATA%\obs-studio\plugin_config\obs-websocket\config.json` |
| `port`, `password` | obs-websocket's port and password | read from `ws_config`; leave them out so no password sits in a second file |
| `profile`, `collection` | The OBS profile and scene collection the harness creates and uses | `devbench` |
| `user_profile`, `user_collection` | What OBS should open for the user after the harness is done | read from OBS's `user.ini` at first contact |
| `exe_match` | Executable the game-capture source matches | `SkyrimSE.exe` |
| `window_match` | An exact OBS window-list value, needed only when more than one eligible game window exists | none |
| `anti_cheat_hook` | OBS's compatibility hook (Boolean) | `true` |
| `canvas` | `[width, height]` of OBS's base canvas: the game's resolution | `[3840, 2160]` |
| `output` | `[width, height]` encoded | the canvas, at most 1080 lines high |
| `rec_encoder` | OBS simple-output encoder id | `nvenc_hevc` (needs an NVIDIA GPU; `x264` works anywhere) |
| `policy` | The recording policy the user confirmed; see below | none: `video_start` refuses |

`policy` is an object with at least `confirmed_by` (`"<who>, <date>"`). `record_by_default`,
`retention` and `escalation` default to the harness's `DEFAULT_POLICY`. `video_start()` refuses to
record without a confirmed policy, because whether to record every session and when to delete
recordings are the user's decisions. Ask once, write the answer here, and do not ask again.

## Renamed settings

Three settings had other names while this harness lived inside a houseCARL fork. The old names are
not read. A value set only under an old name is reported, not silently ignored:
`renamed_settings()` returns one sentence per such setting, and `video_start()`'s
missing-policy refusal includes it.

| Now | Was |
|---|---|
| `DBH_CONFIG` | `HOUSECARL_HARNESS_CONFIG` |
| `DBH_RUNLOG_PY` | `HOUSECARL_RUNLOG_PY` |
| `DBH_OBS_VERBOSE` | `HOUSECARL_OBS_VERBOSE` |

The earlier harness also looked for `scripts/runlog.py` four folders above itself. This one loads the
`runlog.py` beside it, or the file `DBH_RUNLOG_PY` names, and looks nowhere else.

## The machine lock's settings

`scripts/idle_lock.py` does not read `DBH_CONFIG` or any other environment setting for its shared
state. Its queue, its `settings.json` (this machine's heavy programs and exempt executables) and the
instance leases live in one per-user folder, so that every process on the machine reads the same ones
whatever its environment. See [the machine lock](machine-lock.md).

## What the harness finds for itself

- **DevBench's port**, from the mirror file above, when nothing else names it.
- **OBS and ffmpeg**, by the searches in `obs_find` and `ffmpeg_find`; each failure names every place
  tried.
- **obs-websocket's port and password**, from OBS's own configuration.
- **MO2 profile files**, from the instance and profile a driver passes to the profile helpers. No
  instance or profile is configured globally: the operator or the calling workflow chooses it per run.

## What the harness writes outside a driver's folders

- `%LOCALAPPDATA%\dbharness\obs-session.json` (the system temp folder when `LOCALAPPDATA` is unset):
  which OBS profile and collection to give back to the user, so a crashed run can still be restored.
  Any copy of this harness on the machine shares it.
- `%LOCALAPPDATA%\dbharness\runs` (or the folder `DBH_RUNLOG_DIR` or `DBH_DATA_DIR` names): the run
  log's store. One line per finished harness wait or held job in `history.jsonl`, one event file per
  run, and a snapshot while a run is active. It records operation names, durations, counts and notes;
  a path given as an input is stored as an opaque id. It is bounded by its own upkeep (event files 30
  days, history 8 MiB). `DBH_RUNLOG_PY=off` turns it off.
- `%LOCALAPPDATA%\dbharness\machine-lock`: the machine lock's queue, pause file, settings and instance
  leases, written by `idle_lock.py` and by `launch()` and `teardown()` when they lease an instance.
  See [the machine lock](machine-lock.md). A lease file records the instance folder's path.
- OBS's own files, only through the documented OBS lifecycle in
  [harness operations](harness-operations.md#obs-recording-lifecycle): the harness's profile and scene
  collection, and `user.ini`, which is restored when OBS exits.
- MO2 profile files, only through the profile helpers a driver calls, each with a backup and a
  read-back.
