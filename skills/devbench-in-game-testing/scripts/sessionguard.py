"""Hardware-independent guards for bounded DevBench drivers.

Limits and scoring policy belong to the caller. This module never launches an app,
infers ownership, or claims that a structurally valid frame depicts its subject.
Validation and limitations: ../references/harness-operations.md.
"""
import math
import os
import time


class Refusal(RuntimeError):
    """Required evidence or a declared allowance is unavailable."""


class DeadlineExceeded(Refusal):
    """No working time remains outside the cleanup reserve."""


class Deadline:
    """Cooperative deadline. External calls still need their own capped timeouts."""

    def __init__(self, budget, reserve, clock=None):
        self.budget, self.reserve = float(budget), float(reserve)
        if not (math.isfinite(self.budget) and math.isfinite(self.reserve)
                and 0 <= self.reserve < self.budget):
            raise ValueError("require finite budget > reserve >= 0")
        self.clock = time if clock is None else clock
        self.t0 = None

    def start(self):
        if self.t0 is not None:
            raise Refusal("deadline already started; restarting cannot renew the allowance")
        self.t0 = self.clock.monotonic()
        return self

    def elapsed(self):
        return 0.0 if self.t0 is None else self.clock.monotonic() - self.t0

    def remaining(self):
        return self.budget - self.elapsed()

    def working(self):
        return self.remaining() - self.reserve

    def check(self, what):
        if self.t0 is None:
            raise Refusal("%s: deadline has not started" % what)
        if self.working() <= 0:
            raise DeadlineExceeded("%s: working allowance exhausted; %.3g s reserved for cleanup"
                                   % (what, self.reserve))

    def cap(self, seconds, what, floor=1.0):
        """Refuse when a caller's minimum timeout would consume cleanup time."""
        self.check(what)
        seconds, floor = float(seconds), float(floor)
        if not (math.isfinite(seconds) and math.isfinite(floor)
                and seconds > 0 and floor >= 0):
            raise ValueError("timeout must be positive and floor nonnegative, both finite")
        available = min(seconds, self.working())
        if available < floor:
            raise DeadlineExceeded("%s: less than the minimum timeout remains before cleanup" % what)
        return available

    def nap(self, seconds, what):
        seconds = float(seconds)
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("sleep must be finite and nonnegative")
        self.check(what)
        if seconds:
            self.clock.sleep(self.cap(seconds, what, floor=0))
        self.check(what)


class AttemptBudget:
    """One declared task's allowance, or an explicitly requested total launch cap.

    Use separate instances for distinct unmet outcomes. Restore used from the
    task's ledger on resume; changing clients does not renew an allowance.
    """

    def __init__(self, limit, *, used=0):
        if type(limit) is not int or limit < 0:
            raise ValueError("attempt limit must be a nonnegative integer")
        if type(used) is not int or used < 0:
            raise ValueError("used attempts must be a nonnegative integer")
        self.limit, self.used = limit, used

    def consume(self, what="launch"):
        if self.used >= self.limit:
            raise Refusal("%s: attempt allowance exhausted (%d/%d)"
                          % (what, self.used, self.limit))
        self.used += 1
        return self.used


class ProcessOwner:
    """Refuse accidental use after a fork/transfer; not authority over external PIDs."""

    def __init__(self, getpid=None):
        self.getpid = os.getpid if getpid is None else getpid
        self.pid = self.getpid()

    def check(self):
        if self.getpid() != self.pid:
            raise Refusal("recording belongs to driver pid %s; explicit transfer required" % self.pid)


def require_result(value, what, required=()):
    """Check the supplied result scope. Call separately for embedded required results."""
    if not isinstance(value, dict):
        raise Refusal("%s: expected a result object, got %r" % (what, value))
    for key in ("CALL-FAILED", "_httpError", "error"):
        if key in value and (key != "error" or value[key]):
            raise Refusal("%s: %s=%r" % (what, key, value[key]))
    if value.get("ok") is False:
        raise Refusal("%s: result reports ok=false" % what)
    for key in required:
        if key not in value or value[key] is None:
            raise Refusal("%s: missing required field %r" % (what, key))
    return value


def require_papyrus_call(value, what, *, returns_void=False):
    """Validate invocation metadata and a required value or declared void return.

    This proves neither the mutation's effect nor a returned reference's presence.
    Nullable domain results need their own explicit interpretation by the caller.
    """
    require_result(value, what)
    if value.get("called") is not True or "returned" not in value:
        raise Refusal("%s: missing successful invocation or return metadata" % what)
    if returns_void:
        if value["returned"] is not None or value.get("returnedType") != "none":
            raise Refusal("%s: expected the declared void response" % what)
    else:
        require_result(value, what, required=("returned", "returnedType"))
        if value["returnedType"] == "none":
            raise Refusal("%s: expected a value, got void return metadata" % what)
    return value


def require_game_capture(value):
    require_result(value, "recording", required=("mode",))
    if value["mode"] != "game":
        raise Refusal("recording: required game capture, got %r" % value["mode"])
    return value


def require_frame(value, previous=-1, exists=None):
    """Check captured file and monotonic frame identity, without scoring the picture."""
    require_result(value, "capture", required=("path", "frame"))
    exists = os.path.isfile if exists is None else exists
    if not isinstance(value["path"], str) or not value["path"] or not exists(value["path"]):
        raise Refusal("capture: reported file does not exist: %r" % value["path"])
    frame = value["frame"]
    if type(frame) is not int or frame < 0 or frame <= previous:
        raise Refusal("capture: invalid/non-advancing frame %r after %r" % (frame, previous))
    return value


class CleanupSteps:
    """Run cleanup actions independently, keeping action and logging errors visible.

    The caller defines order, ownership and postconditions. Return payloads are preserved;
    a non-raising action can still report failed restoration and must be checked by the caller.
    """

    def __init__(self, emit=None):
        self.emit = emit
        self.rows = []

    def step(self, name, action):
        row = {"stage": name}
        self.rows.append(row)
        try:
            row["result"] = action()
        except Exception as exc:
            row["error"] = repr(exc)
        if self.emit is not None:
            try:
                self.emit(dict(row))
            except Exception as exc:
                row["log_error"] = repr(exc)
        return row
