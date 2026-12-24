#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""علامات تعارض مكتوبة في الشجرة: فحص على الشجرة نفسها، مش على diff.

اللي حصل: فرع اتعمل له rebase، والاتعارض في setup.bat اتحل في أول منطقة من
تلاتة، والملف اتدفع وفيه علامات تعارض حقيقية. `git diff --check` ما كانش
هيشوفها: مفيش diff بيتطبّق، الملف متعهّد بيه كده. اللي بيمسكها هو فحص الشجرة:
أي سطر بيبدأ بـ<<<<<<< أو ======= أو >>>>>>>

الفحص بيقرا الملفات اللي `git ls-files` بيسميها، زي ما هي على القرص. في الـCI
الـcheckout نضيف، فده بالظبط الشجرة المتعهّد بها؛ وعلى جهاز، النسخة اللي على
القرص هي الأشدّ - بتشوف علامة لسه ما اتعملهاش commit كمان. اللي مش متعهّد بيه
ما بيتفحصش، لأنه مش هيدخل الشجرة. بيرجع 1 لو لقى علامة، و0 لو ملقاش، و2 لو
الفحص نفسه ما قدرش يشتغل - فحص مش قادر يقوم مش نجاح.

    python tools/conflict_markers.py
    python tools/conflict_markers.py --root /path/to/tree
    python tools/conflict_markers.py --self-test
"""
import os
import re
import subprocess
import sys
import tempfile

MARKER = re.compile(rb"^(<{7}|={7}|>{7})( |$)")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tracked(root=None):
    """المسارات المتعهّد بها، أو None لو git ما قدرش يجاوب."""
    done = subprocess.run(["git", "ls-files", "-z"], cwd=root or ROOT,
                          capture_output=True)
    if done.returncode != 0:
        return None
    return [name for name in done.stdout.split(b"\0") if name]


def markers_in(path):
    """(رقم السطر، السطر) لكل علامة تعارض في ملف واحد."""
    found = []
    try:
        with open(path, "rb") as handle:
            for number, line in enumerate(handle, start=1):
                if MARKER.match(line):
                    found.append((number, line.rstrip(b"\r\n").decode(
                        "utf-8", "backslashreplace")))
    except OSError:
        return found
    return found


def scan(root=None):
    """[(مسار، رقم السطر، السطر)] في الشجرة كلها، أو None لو مش قادر."""
    root = root or ROOT
    names = tracked(root)
    if names is None:
        return None
    problems = []
    for raw in names:
        name = raw.decode("utf-8", "backslashreplace")
        for number, line in markers_in(os.path.join(root, name)):
            problems.append((name, number, line))
    return problems


def report(problems):
    for name, number, line in problems:
        print("%s:%d: %s" % (name, number, line))
    print("%d conflict marker(s) in the committed tree; resolve the file and "
          "commit the resolution" % len(problems))


def self_test():
    """علامة في مستودع مؤقت = فشل، وشجرة نضيفة = نجاح."""
    failures = 0
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        for command in (["git", "init", "-q", "."],
                        ["git", "config", "user.email", "t@e"],
                        ["git", "config", "user.name", "t"]):
            subprocess.run(command, cwd=folder, capture_output=True)
        open(os.path.join(folder, "clean.txt"), "w", encoding="utf-8").write(
            "seven equals signs alone are not a marker\n")
        subprocess.run(["git", "add", "-A"], cwd=folder, capture_output=True, env=env)
        subprocess.run(["git", "commit", "-qm", "clean"], cwd=folder,
                       capture_output=True, env=env)
        if scan(folder) != []:
            print("SELF-TEST FAIL: a clean tree reported markers")
            failures += 1
        open(os.path.join(folder, "torn.txt"), "w", encoding="utf-8").write(
            "ours\n<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> branch\n")
        subprocess.run(["git", "add", "-A"], cwd=folder, capture_output=True, env=env)
        subprocess.run(["git", "commit", "-qm", "torn"], cwd=folder,
                       capture_output=True, env=env)
        found = scan(folder)
        if not found or len(found) != 3:
            print("SELF-TEST FAIL: three markers in one file read as %r" % (found,))
            failures += 1
        elif found[0][0] != "torn.txt" or found[0][1] != 2:
            print("SELF-TEST FAIL: the marker is not reported at torn.txt:2: %r"
                  % (found[0],))
            failures += 1
    print("self-test: %d failure(s)" % failures)
    return 1 if failures else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    root = ROOT
    if "--root" in argv:
        index = argv.index("--root")
        if index + 1 >= len(argv):
            print("--root needs a directory")
            return 2
        root = os.path.abspath(argv[index + 1])
        argv = argv[:index] + argv[index + 2:]
    unknown = [a for a in argv if a.startswith("-")]
    if unknown:
        print("unknown option(s): %s" % ", ".join(unknown))
        return 2
    problems = scan(root)
    if problems is None:
        print("git ls-files could not be read, so no file was checked; a check "
              "that cannot run is not a pass", file=sys.stderr)
        return 2
    if problems:
        report(problems)
        return 1
    print("no conflict marker in any tracked file")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
