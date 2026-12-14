# Run-logging adapter

**Class:** LIVING reference. Run logging is on by default since 2026-12-04, through `scripts/runlog.py`
beside the harness, and is never required: with logging off, or an adapter that cannot be loaded, the
harness records no timings and behaves the same in every other respect.

## What it is for

The harness waits on things it cannot see into: a game booting, a cell loading, a shutdown. When a
driver has been silent for four minutes, a run log lets it say which wait it is in and for how long.
Four harness operations open a run: `wait_ready`, `launch`, `teardown` and `wait_loaded`.
`selftest.py` opens one for its own tally.

## Which adapter is used

With `DBH_RUNLOG_PY` unset, the harness loads `runlog.py` from its own folder. Its store is
`%LOCALAPPDATA%\dbharness\runs` unless `DBH_RUNLOG_DIR` or `DBH_DATA_DIR` says otherwise; see
[configuration](configuration.md). Set `DBH_RUNLOG_PY` to `off` to record nothing, or to the path of a
Python file that defines a class `Run` to use that instead. The adapter is loaded once, when
`dbharness` is imported, and nothing else is searched. `dbharness.runlog_status()` returns
`{"path", "loaded", "source", "why"}`. `source` is `bundled`, `DBH_RUNLOG_PY`, or `None` when logging
was turned off; `why` is the reason logging is off:

| `why` | Meaning |
|---|---|
| `None` | an adapter is loaded |
| ``DBH_RUNLOG_PY is `off` `` | logging was turned off |
| `DBH_RUNLOG_PY is not set and no runlog.py is beside the harness` | `dbharness.py` was copied without its folder |
| `the file DBH_RUNLOG_PY names does not exist` | the path is wrong |
| `the adapter failed to load: ...` | importing the file raised; the error follows |
| ``the adapter has no callable `Run` `` | the file is not an adapter |

An adapter that cannot be loaded does not stop the harness. Check `runlog_status()` at the
start of a run whose timing record matters, and refuse there if it is required.
An exception during construction, a chained method or an outcome leaves the operation
running. Check `runlog_status().get("last_error")` after an operation for the method and
exception type of the most recent adapter fault. The import-time `loaded` flag alone cannot
establish that a record reached the store.

## The interface

The harness calls only these. Every method except the outcomes returns the run, so calls chain.

| Call | When |
|---|---|
| `Run(op, stage_source=...)` | An operation starts. `op` is `dbharness.<helper>` or `dbharness-selftest`. `stage_source` is `external-opaque` (the game or OBS: no internal progress exists) or `counted` |
| `run.run_id` | An identifier, or `None` |
| `run.stage(stage_id, label, total=None, unit=None)` | A named phase begins |
| `run.progress(processed)` | Counted work advanced |
| `run.liveness(note=None)` | The operation is still waiting. Throttled by the harness to one call per 15 s |
| `run.note(text)` | A plain-language remark |
| `run.tally(ok=, failed=, skipped=, inconclusive=)` | Outcome counts; any subset |
| `run.feature(name, value, unit=None, at=None)` | A number describing the operation's size |
| `run.input(name, value)` | An input the operation depends on. Store an opaque id, not the value: it can be a machine path |
| `run.complete()` | Finished normally |
| `run.refuse(reason, exit_code=None)` | The harness declined on purpose: a failed postcondition, not a fault |
| `run.fail(reason)` | An unexpected error |
| `with run:` | `selftest.py` uses the run as a context manager |

Rules the harness keeps, so an adapter need not defend against them:

- Every adapter call is wrapped. An adapter that raises cannot fail an operation, change its timing
  or skip its cleanup; the call is dropped.
- No adapter call is made per poll inside a sample loop, only the throttled `liveness`.
- A path is never passed as a `note` or a `feature`.

## Adapters

- `scripts/runlog.py` is the default. Besides the `Run` class it has `Runner`, which runs a list of
  jobs as contained process trees with a deadline (the machine lock runs every held job through it),
  `read_history()`, and `upkeep()`, which bounds the store. Its docstring states where it came from
  and what was changed.
- [`examples/runlog_adapter_example.py`](../examples/runlog_adapter_example.py) appends one JSON line
  per call to the file `DBH_RUNLOG_EXAMPLE_FILE` names. It is a working illustration of the interface,
  exercised by the offline tests, not a logging system.
- A project that has its own run log with this `Run` class can point `DBH_RUNLOG_PY` at it, and the
  harness's waits then go to that project's store and not this one's. An existing logger was loaded
  this way in the live validation of 2026-12-04. Another project's store, estimator and hooks belong
  to that project and are not part of this one.
