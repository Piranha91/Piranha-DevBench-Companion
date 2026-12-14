"""One approved flat-game smoke run. Use a disposable, prepared portable MO2 profile.

See references/unattended-driver.md. This example changes the selected profile,
launches once, starts a fresh game, records the clock and restores the selection.
The profile's own files may be rewritten by MO2. No video or save is requested.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import dbharness as db
from sessionguard import CleanupSteps, Deadline, Refusal, require_result


def require_hold():
    """This example is a child job of the installed lock tool."""
    slot = os.environ.get("IDLE_LOCK_SLOT_FILE")
    token = os.environ.get("IDLE_LOCK_SLOT")
    if not slot or not token:
        raise Refusal("run under a game hold")
    record = json.loads(Path(slot).read_text(encoding="utf-8"))
    if record.get("class") not in ("game", "exclusive") or record.get("token") != token:
        raise Refusal("no matching game hold")


def restore(instance, ini, digest):
    deadline = time.monotonic() + 60
    while db.instance_blockers(instance)[0]:
        if time.monotonic() >= deadline:
            raise Refusal("instance still busy, preserve the backup and startup digest")
        time.sleep(2)
    result = db.select_profile(instance, restore=True, backup_sha256=digest)
    if result.get("byte_identical") is not True or hashlib.sha256(ini.read_bytes()).hexdigest() != digest:
        raise Refusal("selection was not restored to the startup bytes")
    return result


def release(lease):
    rows = db.release_instance(lease)
    if len(rows) != 1 or rows[0].get("result") != "released":
        raise Refusal(f"instance lease release unconfirmed: {rows}")
    return rows


def run(args):
    require_hold()
    if not args.execute or db._session:
        raise Refusal("requires --execute and a fresh driver process")
    instance = str(Path(args.instance).resolve(strict=True))
    shortcut = str(Path(args.shortcut).resolve(strict=True))
    target = Path(db._shortcut_target(shortcut)["target"])
    if target.name.casefold() != "modorganizer.exe" or not target.parent.samefile(instance):
        raise Refusal("shortcut is for a different instance")
    if db._exe_running(*db.MO2_EXES):
        raise Refusal("close existing games and Mod Organizer first")
    if not args.cell.isidentifier():
        raise Refusal("supply one cell EditorID")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    db.configure(runtime="se", shot_dir=str(out.resolve()), recording="smoke")
    ini = Path(instance) / "ModOrganizer.ini"
    budget = Deadline(1200, reserve=300).start()
    log = db.Log(out / "smoke.jsonl")
    cleanup = CleanupSteps(emit=lambda row: log.rec(cleanup=row))
    lease = None
    digest = None
    failure = None
    try:
        lease = db.lease_instance(instance, "one-launch smoke")
        if not lease:
            raise Refusal("the installed instance lease tool is required")
        if Path(str(ini) + db.PROFILE_BAK_SUFFIX).exists():
            raise Refusal("resolve the existing profile backup before this run")
        digest = hashlib.sha256(ini.read_bytes()).hexdigest()
        log.rec(step="startup", sha256=digest, profile=args.profile)
        selection = db.select_profile(instance, args.profile)
        if selection["backup_sha256"] != digest:
            raise Refusal("selection changed since startup")
        budget.check("launch")
        started = db.launch(shortcut, watch=True, expected_instance=instance)
        log.rec(step="launch", launcher_pid=started["pid"])
        db.wait_ready(limit=budget.cap(300, "boot"))
        health = db.health_check(log=log)
        if not isinstance(health.get("devbenchVersion"), str) or not health["devbenchVersion"]:
            raise Refusal("no main-thread version read")
        budget.check("fresh game")
        cell = db.new_game_at_cell(args.cell, limit=budget.cap(420, "cell load"))
        budget.check("in-game checks")
        plugins = require_result(db.assert_arm([args.plugin]), "profile control", ("plugins",))
        log.rec(step="world", cell=cell, plugins=plugins, hours=db.assert_running())
        budget.check("finish")
    except Exception as exc:
        failure = exc
    finally:
        if db._session:
            cleanup.step("teardown", db.teardown)
        # select_profile can fail after creating a backup. Never consume a
        # leftover backup that this driver did not create.
        if digest and str(ini) + db.PROFILE_BAK_SUFFIX in db._backup_hashes:
            cleanup.step("restore selection", lambda: restore(instance, ini, digest))
        if lease and not db._session:
            cleanup.step("release instance", lambda: release(lease))
        if failure:
            cleanup.step("record failure", lambda: log.rec(step="failure", reason=repr(failure)))
        try:
            log.f.close()
        except OSError as e:
            cleanup.rows.append({"stage": "close evidence log", "error": repr(e)})
    result = {"failure": repr(failure) if failure else None, "cleanup": cleanup.rows}
    if failure or any("error" in r or "log_error" in r for r in cleanup.rows):
        raise Refusal(json.dumps(result, default=str)) from failure
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("instance", "shortcut", "profile", "cell", "plugin", "out"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--execute", action="store_true",
                        help="confirm authorization to switch, launch, start a fresh game, quit and restore")
    try:
        print(json.dumps(run(parser.parse_args()), indent=2))
    except Exception as exc:
        sys.exit(f"smoke refused or failed: {exc}")


if __name__ == "__main__":
    main()
