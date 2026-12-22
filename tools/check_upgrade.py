#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""What an upgrade over an installed copy must leave behind, recorded before and checked after.

Two upgrade-path defects have reached this repository in one morning, and neither could be
seen by any check: a rename left the previous build's shortcuts pointing at an exe the new
Setup deleted, and a registry key moved under an installed copy. A clean install passes
either one. What catches them is installing an old build, changing what a person would have
changed, installing the new build over it, and looking at what is left.

This is the checking half of that, kept out of the workflow so it can be tested without
Windows:

    record --before FILE   what exists now: the old shortcuts, the new ones, the data files
    verify --before FILE   after the upgrade: old shortcuts gone, new present, data intact

Shortcuts are files on disk, so this works on them as files. It records a SHA-256 for every
data file rather than only its existence: a migration that rewrites a settings file into a
new shape keeps the file and loses the setting, and existence alone would call that a pass.
"""
import argparse
import hashlib
import json
import os
import sys


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def record(old_shortcuts, new_shortcuts, data_files, out):
    """Write what the machine looks like before the upgrade."""
    snapshot = {
        "old_shortcuts": list(old_shortcuts),
        "new_shortcuts": list(new_shortcuts),
        "data": {},
    }
    problems = []
    for path in data_files:
        if not os.path.exists(path):
            problems.append("nothing to record at %s: the old install did not write it" % path)
            continue
        snapshot["data"][path] = _digest(path)
    if problems:
        return problems
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=1, sort_keys=True)
    print("recorded %d old shortcut(s), %d new, %d data file(s) to %s"
          % (len(snapshot["old_shortcuts"]), len(snapshot["new_shortcuts"]),
             len(snapshot["data"]), out))
    return []


def verify(before_path):
    """Everything wrong after the upgrade. Empty means the upgrade behaved."""
    with open(before_path, encoding="utf-8") as handle:
        snapshot = json.load(handle)
    problems = []
    for path in snapshot.get("old_shortcuts", []):
        if os.path.exists(path):
            problems.append("the previous build's shortcut is still there after the upgrade: "
                            "%s. It points at an exe the new Setup deleted, so it opens nothing"
                            % path)
    for path in snapshot.get("new_shortcuts", []):
        if not os.path.exists(path):
            problems.append("the new build's shortcut is missing after the upgrade: %s" % path)
    for path, digest in sorted(snapshot.get("data", {}).items()):
        if not os.path.exists(path):
            problems.append("a file the old install wrote is gone after the upgrade: %s" % path)
        elif _digest(path) != digest:
            problems.append("a file the old install wrote was changed by the upgrade: %s" % path)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_subparsers(dest="action", required=True)

    rec = action.add_parser("record", help="write the before-snapshot")
    rec.add_argument("--before", required=True)
    rec.add_argument("--old-shortcut", action="append", default=[])
    rec.add_argument("--new-shortcut", action="append", default=[])
    rec.add_argument("--data", action="append", default=[])

    ver = action.add_parser("verify", help="check the machine after the upgrade")
    ver.add_argument("--before", required=True)

    args = parser.parse_args(argv)
    if args.action == "record":
        problems = record(args.old_shortcut, args.new_shortcut, args.data, args.before)
    else:
        problems = verify(args.before)

    if problems:
        for line in problems:
            print("FAILED: " + line, file=sys.stderr)
        return 1
    print("ok: the upgrade left the shortcuts and the data as expected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
