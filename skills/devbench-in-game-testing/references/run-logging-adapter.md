# Run-logging adapter

**Class:** LIVING reference. Run logging is optional. With no adapter the harness records no timings
and behaves the same in every other respect.

## What it is for

The harness waits on things it cannot see into: a game booting, a cell loading, a shutdown. When a
driver has been silent for four minutes, a run log lets it say which wait it is in and for how long.
Four harness operations open a run: `wait_ready`, `launch`, `teardown` and `wait_loaded`.
`selftest.py` opens one for its own tally.

## Turning it on

Set `DBH_RUNLOG_PY` to the path of a Python file that defines a class `Run`. The file is loaded once,
when `dbharness` is imported, and nothing else is searched. `dbharness.runlog_status()` returns
`{"path", "loaded", "why"}`; `why` is the reason logging is off:

| `why` | Meaning |
|---|---|
| `None` | an adapter is loaded |
| `DBH_RUNLOG_PY is not set` | logging was not asked for |
| `the file DBH_RUNLOG_PY names does not exist` | the path is wrong |
| `the adapter failed to load: ...` | importing the file raised; the error follows |
| ``the adapter has no callable `Run` `` | the file is not an adapter |

A configured adapter that cannot be loaded does not stop the harness. Check `runlog_status()` at the
start of a run whose timing record matters, and refuse there if it is required.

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

- [`examples/runlog_adapter_example.py`](../examples/runlog_adapter_example.py) appends one JSON line
  per call to the file `DBH_RUNLOG_EXAMPLE_FILE` names. It is a working illustration of the interface,
  exercised by the offline tests, not a logging system.
- A project that already has a run log with this `Run` class points `DBH_RUNLOG_PY` at it. The
  interface was written against the `runlog.py` of the houseCARL fork this harness came from, and
  SkyWright's `scripts/runlog.py` defines the same methods (checked by reading both, 2026-12-03; not
  run against either from this repository). Their stores, estimators and hooks belong to those
  projects and are not part of this one.
