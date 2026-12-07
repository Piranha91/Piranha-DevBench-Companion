#!/usr/bin/env python3
"""Copy the four skills into a skills folder, so they work without this checkout.

    python tools/install.py --dest DIR [--replace] [--dry-run]

DIR is a folder that holds skills, one subfolder each: `~/.claude/skills` for a personal Claude Code install,
`<project>/.claude/skills` for one project, or any folder another client reads skills from. The four skills are
copied side by side, because they link to each other's references and share one harness; LICENSE and NOTICE.md
are copied into each so the terms travel with the copy.

An existing skill folder of the same name is left alone and the install refuses, unless --replace is given; then
that folder is deleted and copied afresh. Nothing else in DIR is touched. Nothing is configured: installing a
skill does not select a game instance or authorize a launch.
"""
import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SKILLS = ("devbench-in-game-testing", "devbench-screenshots", "skyrim-autopilot", "skyrim-benchmarking")
NOTICES = ("LICENSE", "NOTICE.md")
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "selftest-log.jsonl", "*.local.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dest = os.path.abspath(os.path.expanduser(args.dest))
    src_root = os.path.join(ROOT, "skills")
    if os.path.normcase(dest) == os.path.normcase(src_root):
        sys.exit("the destination is this checkout's own skills folder; choose another")
    missing = [n for n in SKILLS if not os.path.isfile(os.path.join(src_root, n, "SKILL.md"))]
    missing += [n for n in NOTICES if not os.path.isfile(os.path.join(ROOT, n))]
    if missing:
        sys.exit(f"this checkout is incomplete, missing: {', '.join(missing)}")
    existing = [n for n in SKILLS if os.path.exists(os.path.join(dest, n))]
    if existing and not args.replace:
        sys.exit(f"already present in {dest}: {', '.join(existing)}; pass --replace to delete and copy them afresh")

    for name in SKILLS:
        target = os.path.join(dest, name)
        action = "replace" if name in existing else "install"
        print(f"{action}: {target}")
        if args.dry_run:
            continue
        if name in existing:
            shutil.rmtree(target)
        shutil.copytree(os.path.join(src_root, name), target, ignore=IGNORE)
        for notice in NOTICES:
            shutil.copy2(os.path.join(ROOT, notice), os.path.join(target, notice))
    if args.dry_run:
        print("dry run: nothing was written")
    else:
        print(f"installed {len(SKILLS)} skills into {dest}")
        print("offline check: python " + os.path.join(dest, SKILLS[0], "scripts", "selftest.py") + " --offline-only")


if __name__ == "__main__":
    main()
