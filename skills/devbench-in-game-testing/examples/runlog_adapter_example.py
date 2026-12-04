"""A minimal run-logging adapter for dbharness: one JSON line per call, appended to a file.

Point DBH_RUNLOG_PY at a copy of this file and DBH_RUNLOG_EXAMPLE_FILE at the file to append to. It
shows the interface in references/run-logging-adapter.md and nothing more: no estimates, no store,
no hooks. A project with a real run log points DBH_RUNLOG_PY at that instead.
"""
import json
import os
import time
import uuid


class Run:
    def __init__(self, op, stage_source="external-opaque", **_kw):
        self.run_id = uuid.uuid4().hex[:12]
        self._path = os.environ.get("DBH_RUNLOG_EXAMPLE_FILE") or "dbharness-runlog.jsonl"
        self._open = True
        self._write("start", op=op, stageSource=stage_source)

    def _write(self, event, **fields):
        row = {"t": round(time.time(), 3), "run": self.run_id, "event": event, **fields}
        with open(self._path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        return self

    def _end(self, outcome, reason=None):
        if self._open:
            self._open = False
            self._write("end", outcome=outcome, reason=reason)
        return self

    # progress: each returns self, so calls chain
    def stage(self, stage_id, label=None, total=None, unit=None):
        return self._write("stage", stage=stage_id, label=label, total=total, unit=unit)

    def progress(self, processed):
        return self._write("progress", processed=processed)

    def liveness(self, note=None):
        return self._write("liveness", note=note)

    def note(self, text):
        return self._write("note", text=text)

    def tally(self, **counts):
        return self._write("tally", **counts)

    def feature(self, name, value, unit=None, at=None):
        return self._write("feature", name=name, value=value, unit=unit, at=at)

    def input(self, name, value):
        # an opaque id only: a log is not the place for a machine path
        return self._write("input", name=name, id=uuid.uuid5(uuid.NAMESPACE_URL, str(value)).hex[:12])

    # outcomes: the first one wins
    def complete(self):
        return self._end("completed")

    def refuse(self, reason, exit_code=None):
        return self._end("refused", reason)

    def fail(self, reason):
        return self._end("failed", reason)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._end("completed" if exc_type is None else "failed", None if exc is None else str(exc))
        return False
