#!/usr/bin/env python3
"""Run every offline test of the harness: no game, no MO2, no OBS, no network beyond localhost fakes.

    python tools/run_offline_tests.py [--skills DIR] [--forbid-path DIR ...] [--keep]

--skills DIR        the folder holding the three skills; default: `skills` beside this tools folder. Pass an
                    installed copy to test that instead of the checkout.
--forbid-path DIR   fail the run if a Python process of the run opens a file under DIR. Repeatable. Use it to show
                    that the harness does not depend on some other checkout on the machine.
--keep              keep the scratch working directory and print where it is.

What runs, each as its own Python process from a scratch working directory:
  1. every test_*.py in devbench-in-game-testing/scripts, through unittest;
  2. selftest.py --offline-only.

The harness's own settings (DEVBENCH_*, DBH_*) and the names they had in a houseCARL fork (HOUSECARL_*), together
with SKYWRIGHT_* and PYTHONPATH, are removed from the children's environment, so a result does not depend on
this machine's configuration. The run log's store (DBH_RUNLOG_DIR) and the lock tool's home
(IDLE_LOCK_PRIVATE_HOME) are then pointed at scratch folders, so no test reads or writes the machine's own run
history, lock queue, lock settings or instance leases. The lock tool's and the run log's tests start short-lived
`python` and `bash` children and stop them; the whole run takes about four minutes. One test starts a hidden `powershell Start-Sleep` through WMI to check that a
launch leaves the caller's job object; it runs only on Windows inside a job, starts no game, and stops what it
started.

Exit code 0 only when both steps pass and no forbidden path was opened.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRUB_PREFIXES = ("DEVBENCH_", "DBH_", "HOUSECARL_", "SKYWRIGHT_")
SCRUB_NAMES = ("PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME")

# Loaded into every child through sitecustomize: report, then refuse, an open under a forbidden folder.
GUARD = r'''
import os, sys
_forbidden = [os.path.normcase(os.path.abspath(p)) for p in os.environ.get("DBH_TEST_FORBID", "").split(os.pathsep) if p]
_report = os.environ.get("DBH_TEST_FORBID_REPORT")

def _hook(event, args):
    if event != "open" or not _forbidden or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    try:
        path = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
    except Exception:
        return
    for root in _forbidden:
        if path == root or path.startswith(root + os.sep):
            if _report:
                with open(_report, "a", encoding="utf-8") as f:
                    f.write(path + "\n")
            raise PermissionError("offline test run: a forbidden path was opened: " + path)

if _forbidden:
    sys.addaudithook(_hook)
'''


def child_env(scratch, forbid, report):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(SCRUB_PREFIXES) and k.upper() not in SCRUB_NAMES}
    guard_dir = os.path.join(scratch, "guard")
    os.makedirs(guard_dir, exist_ok=True)
    with open(os.path.join(guard_dir, "sitecustomize.py"), "w", encoding="utf-8") as f:
        f.write(GUARD)
    env["PYTHONPATH"] = guard_dir
    # The run log and the lock tool keep per-user state; the tests get scratch folders for both.
    env["DBH_RUNLOG_DIR"] = os.path.join(scratch, "run-store")
    env["IDLE_LOCK_PRIVATE_HOME"] = os.path.join(scratch, "lock-home")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if forbid:
        env["DBH_TEST_FORBID"] = os.pathsep.join(forbid)
        env["DBH_TEST_FORBID_REPORT"] = report
    return env


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skills", default=os.path.join(HERE, "..", "skills"))
    ap.add_argument("--forbid-path", action="append", default=[])
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    scripts = os.path.abspath(os.path.join(args.skills, "devbench-in-game-testing", "scripts"))
    if not os.path.isfile(os.path.join(scripts, "dbharness.py")):
        sys.exit(f"no harness at {scripts}; pass --skills with the folder that holds the three skills")
    forbid = [os.path.abspath(p) for p in args.forbid_path]
    for p in forbid:
        if os.path.normcase(scripts).startswith(os.path.normcase(p) + os.sep):
            sys.exit(f"the harness under test is inside the forbidden path {p}; nothing could run")

    scratch = tempfile.mkdtemp(prefix="dbh-offline-")
    report = os.path.join(scratch, "forbidden-opens.txt")
    env = child_env(scratch, forbid, report)
    work = os.path.join(scratch, "work")
    os.makedirs(work)

    print(f"harness under test: {scripts}", flush=True)
    for p in forbid:
        print(f"forbidden path:     {p}", flush=True)
    steps = [
        ("unit tests", [sys.executable, "-m", "unittest", "discover", "-s", scripts, "-p", "test_*.py", "-t", scripts]),
        ("selftest --offline-only", [sys.executable, os.path.join(scripts, "selftest.py"), "--offline-only"]),
    ]
    failed = []
    for name, argv in steps:
        print(f"\n=== {name}", flush=True)
        rc = subprocess.run(argv, cwd=work, env=env).returncode
        print(f"=== {name}: exit {rc}", flush=True)
        if rc != 0:
            failed.append(name)

    opened = []
    if os.path.exists(report):
        with open(report, encoding="utf-8") as f:
            opened = sorted(set(f.read().split("\n")) - {""})
    if forbid:
        print(f"\nforbidden paths opened: {len(opened)}", flush=True)
        for p in opened:
            print(f"  {p}", flush=True)
    if args.keep:
        print(f"scratch kept: {scratch}", flush=True)
    else:
        shutil.rmtree(scratch, ignore_errors=True)

    if failed or opened:
        print("\nOFFLINE TESTS FAILED: " + ", ".join(failed + (["a forbidden path was opened"] if opened else [])))
        sys.exit(1)
    print("\nOFFLINE TESTS PASSED" + (" with no forbidden path opened" if forbid else ""))


if __name__ == "__main__":
    main()
