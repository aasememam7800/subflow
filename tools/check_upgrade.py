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
import re
import sys


# Setup writes its own uninstaller into the install folder on every install: unins000.exe
# and unins000.dat. The old Setup put them there, so the before-snapshot lists them, and
# neither build ships them, so the leftover rule would report them - on every upgrade,
# always. The new Setup overwrites them in place. They are Setup's own bookkeeping, not a
# file the previous build abandoned, and only the root of the install folder is looked at.
_SETUP_OWN_FILE = re.compile(r"^unins\d{3}\.(exe|dat)$", re.IGNORECASE)


def _is_setup_own(relative):
    """True for the uninstaller Setup itself writes into the install folder."""
    return "/" not in relative and bool(_SETUP_OWN_FILE.match(relative))


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _tree(root):
    """Every file under `root`, as paths relative to it, sorted."""
    found = []
    for folder, _dirs, names in os.walk(root):
        for name in names:
            full = os.path.join(folder, name)
            found.append(os.path.relpath(full, root).replace(os.sep, "/"))
    return sorted(found)


def shortcut_target(path):
    """What a .lnk points at, or "" when it cannot be read here.

    The shortcut's existence is not the guarantee. A shortcut that exists and
    points at a file the new Setup deleted is exactly the failure this file
    exists for, and a check that only asks "is the file there?" cannot tell it
    from a working one. Windows answers through its own shell object; anywhere
    else this returns "" and the caller says it could not look rather than
    guessing either way.
    """
    if os.name != "nt":
        return ""
    try:
        import subprocess
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "(New-Object -ComObject WScript.Shell).CreateShortcut('%s').TargetPath"
             % str(path).replace("'", "''")],
            capture_output=True, text=True, timeout=60)
    except Exception:
        return ""
    return (out.stdout or "").strip()


def record(old_shortcuts, new_shortcuts, data_files, out, installed_dir=""):
    """Write what the machine looks like before the upgrade."""
    snapshot = {
        "old_shortcuts": list(old_shortcuts),
        "new_shortcuts": list(new_shortcuts),
        "data": {},
        "installed": _tree(installed_dir) if installed_dir else [],
    }
    problems = []
    for path in data_files:
        if not os.path.exists(path):
            problems.append("nothing to record at %s: the old install did not write it" % path)
            continue
        snapshot["data"][path] = _digest(path)
    if installed_dir and not snapshot["installed"]:
        problems.append("nothing to record under %s: the old install put no files there"
                        % installed_dir)
    if problems:
        return problems
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=1, sort_keys=True)
    print("recorded %d old shortcut(s), %d new, %d data file(s), %d installed file(s) to %s"
          % (len(snapshot["old_shortcuts"]), len(snapshot["new_shortcuts"]),
             len(snapshot["data"]), len(snapshot["installed"]), out))
    return []


def verify(before_path, installed_dir="", shipped_dir=""):
    """Everything wrong after the upgrade, and what was compared. Empty means it behaved.

    The second return value says what the leftover rule looked at: how many files the old
    install left, how many of them this build does not ship, and how many of those were
    still there. A pass that only says "ok" asks the reader to believe it; these three
    numbers are what a reader can check.
    """
    with open(before_path, encoding="utf-8") as handle:
        snapshot = json.load(handle)
    problems = []
    for path in snapshot.get("old_shortcuts", []):
        if os.path.exists(path):
            target = shortcut_target(path)
            if target:
                problems.append("the previous build's shortcut is still there after the "
                                "upgrade: %s, and it points at %s" % (path, target))
            else:
                problems.append("the previous build's shortcut is still there after the "
                                "upgrade: %s (its target could not be read here)" % path)
    for path in snapshot.get("new_shortcuts", []):
        if not os.path.exists(path):
            problems.append("the new build's shortcut is missing after the upgrade: %s" % path)
            continue
        # الوجود مش الضمانة: الاختصار اللي بيشاور على ملف اتمسح موجود برضه. ولو
        # الهدف ما اتقراش، ما ينفعش نعدّي: الضمانة بتصير ساكتة بالظبط في اللحظة
        # اللي القراية فيها فشلت، ومفيش حاجة بتقول إنها ما شافتش.
        target = shortcut_target(path)
        if not target:
            problems.append("the new build's shortcut is there and its target could not be "
                            "read here, so nothing says it points at a file that exists: %s"
                            % path)
        elif not os.path.exists(target):
            problems.append("the new build's shortcut points at a file that is not there: "
                            "%s -> %s" % (path, target))
    for path, digest in sorted(snapshot.get("data", {}).items()):
        if not os.path.exists(path):
            problems.append("a file the old install wrote is gone after the upgrade: %s" % path)
        elif _digest(path) != digest:
            problems.append("a file the old install wrote was changed by the upgrade: %s" % path)
    # A file the previous build put in the install folder, still there after the
    # upgrade, and not part of what this build ships: the new Setup did not
    # replace it, it abandoned it. The renamed exe is the case that matters -
    # it is what a leftover shortcut points at - but any stale module counts.
    old_files = snapshot.get("installed") or []
    compared = {"installed": len(old_files), "not_shipped": 0, "still_present": 0}
    if old_files and installed_dir and shipped_dir:
        shipped = set(_tree(shipped_dir))
        # ملفات النسختين: الاسم موجود، فالقاعدة القديمة كانت بتعدّيه من غير ما
        # تقارن بايت واحد - يعني ملف الترقية ما استبدلتوش بيعدّي. المقارنة هنا.
        for relative in old_files:
            if relative in shipped:
                installed_path = os.path.join(installed_dir, relative.replace("/", os.sep))
                shipped_path = os.path.join(shipped_dir, relative.replace("/", os.sep))
                compared["replaced"] = compared.get("replaced", 0) + 1
                # الغياب مش أقل من الاختلاف: ملف البناء ده بيشحنه والترقية ما
                # حطّتوش يعني الترقية ناقصة، مش إن الملف سليم.
                if not os.path.exists(installed_path):
                    problems.append("this build ships %s and the upgrade did not install it: %s"
                                    % (relative, installed_path))
                elif _digest(installed_path) != _digest(shipped_path):
                    problems.append("a file both builds ship was not replaced by the upgrade: "
                                    "%s (installed %s, shipped %s)"
                                    % (installed_path, _digest(installed_path),
                                       _digest(shipped_path)))
                continue
            if _is_setup_own(relative):
                continue
            compared["not_shipped"] += 1
            if os.path.exists(os.path.join(installed_dir, relative.replace("/", os.sep))):
                compared["still_present"] += 1
                problems.append("a file from the previous install is still in the install "
                                "folder and this build does not ship it: %s"
                                % os.path.join(installed_dir, relative.replace("/", os.sep)))
    return problems, compared


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_subparsers(dest="action", required=True)

    rec = action.add_parser("record", help="write the before-snapshot")
    rec.add_argument("--before", required=True)
    rec.add_argument("--old-shortcut", action="append", default=[])
    rec.add_argument("--new-shortcut", action="append", default=[])
    rec.add_argument("--data", action="append", default=[])
    rec.add_argument("--installed-dir", default="",
                     help="the old install's folder, listed so leftovers can be found")

    ver = action.add_parser("verify", help="check the machine after the upgrade")
    ver.add_argument("--before", required=True)
    ver.add_argument("--installed-dir", default="")
    ver.add_argument("--shipped-dir", default="",
                     help="what this build installs; anything else left behind is a leftover")

    args = parser.parse_args(argv)
    if args.action == "record":
        problems = record(args.old_shortcut, args.new_shortcut, args.data, args.before,
                          installed_dir=args.installed_dir)
        # Deliberately not the verify line: recording says what it recorded, and nothing
        # about an upgrade that has not happened yet.
        ok_line = "ok: recorded what the machine looked like before the upgrade"
    else:
        problems, compared = verify(args.before, installed_dir=args.installed_dir,
                                    shipped_dir=args.shipped_dir)
        ok_line = ("ok: the upgrade left the shortcuts and the data as expected "
                   "(compared %d installed file(s); %d not shipped by this build; "
                   "%d of those still present)"
                   % (compared["installed"], compared["not_shipped"],
                      compared["still_present"]))

    if problems:
        for line in problems:
            print("FAILED: " + line, file=sys.stderr)
        return 1
    print(ok_line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
