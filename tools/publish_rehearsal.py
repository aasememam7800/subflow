# -*- coding: utf-8 -*-
"""What a rehearsal of the publish steps is allowed to touch.

Why this module exists: the publish steps had never been executed, so the first
real publish would have been their first test. Four of them can be run for real
against a throwaway artifact. Two of them write public state - the force-push to
the builds branch, and the upload to a release - and those are rehearsed against
targets nobody downloads.

The condition that makes that safe is a rule, not a comment: a rehearsal release
must be a draft or a prerelease on a rehearsal tag, and never a real version
tag; a rehearsal push must go to the rehearsal branch and never to the real one.
If either is wrong the rehearsal refuses before it writes anything.

The publish workflow's own guard stays exactly as strict as it is. This path
bypasses it deliberately and visibly - `--check-target` is the only thing the
rehearsal calls before writing - rather than loosening the guard for everyone.

Stdlib only, and nothing here talks to the network: the workflow hands it the
values it read.
"""
import argparse
import json
import re
import sys

# The two targets a rehearsal may write to. Neither is read by anything that
# ships: no installer looks at the rehearsal branch, and no updater reads a
# rehearsal tag, because the updater reads releases/latest and a prerelease is
# never returned by it.
REAL_BRANCH = "builds"
REHEARSAL_BRANCH = "builds-rehearsal"
REHEARSAL_TAG = "rehearsal-v0.0.0"
REAL_TAG = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")


def branch_problems(branch):
    """Why a rehearsal may not push to this branch, as sentences. Empty is fine."""
    text = str(branch or "").strip()
    problems = []
    if not text:
        problems.append("no branch was named: a rehearsal that does not say where it "
                        "pushes cannot be checked, and the default is the real one")
        return problems
    if text == REAL_BRANCH:
        problems.append("%r is the branch installed copies download their parts from: a "
                        "rehearsal must push to %r, and the difference has to be in the "
                        "command rather than in someone's attention"
                        % (text, REHEARSAL_BRANCH))
    elif text != REHEARSAL_BRANCH:
        problems.append("%r is neither the real branch (%r) nor the rehearsal branch "
                        "(%r), so what it is for cannot be stated"
                        % (text, REAL_BRANCH, REHEARSAL_BRANCH))
    return problems


def release_problems(release):
    """Why a rehearsal may not attach assets to this release, as sentences."""
    if not isinstance(release, dict):
        return ["the release could not be read, so whether it is safe to write to is "
                "unknown; a rehearsal writes nothing it cannot read"]
    problems = []
    tag = str(release.get("tag_name") or "")
    if not tag:
        problems.append("the release has no tag_name: nothing here says what it is")
    elif REAL_TAG.match(tag):
        problems.append("%r is a real version tag: releases/latest returns it, so an "
                        "asset attached here is one installed copies can see. A "
                        "rehearsal uses %r" % (tag, REHEARSAL_TAG))
    elif tag != REHEARSAL_TAG:
        problems.append("%r is not the rehearsal tag %r, so a rehearsal would be "
                        "writing somewhere it did not name" % (tag, REHEARSAL_TAG))
    if release.get("draft") is not True and release.get("prerelease") is not True:
        problems.append("the release is neither a draft nor a prerelease: releases/latest "
                        "returns it, so every installed copy's update check would see a "
                        "rehearsal build. Refusing to write to it")
    return problems


def artifact_problems(version, names_present, same_bytes):
    """Why this artifact cannot stand in for a build's pair, as sentences."""
    problems = []
    text = str(version or "").strip()
    if not text:
        problems.append("the artifact says no version, so the pair it should carry is "
                        "not knowable")
    elif not re.match(r"^[0-9]+\.[0-9]+\.[0-9]+$", text):
        problems.append("%r is not a stable X.Y.Z version" % (text,))
    else:
        wanted = pair_names(text)
        present = [str(name) for name in (names_present or ())]
        missing = [name for name in wanted if name not in present]
        if missing:
            problems.append("the artifact does not carry %s: the rehearsal would exercise "
                            "an upload of a pair it does not have" % ", ".join(missing))
        extra = [name for name in present if name not in wanted]
        if extra:
            problems.append("the artifact carries %s, which is not part of the pair for "
                            "this version" % ", ".join(sorted(extra)))
    if not same_bytes:
        problems.append("the two names are not the same bytes: the publish step refuses "
                        "that, and a rehearsal of a case the publish refuses proves "
                        "nothing about the case it allows")
    return problems


def pair_names(version):
    """The two names a release carries for this version, newest first."""
    return ["Mihbar4_Setup_v%s.exe" % version, "SubFlow4_Setup_v%s.exe" % version]


# What "it is not there" actually says, per kind of target. A read can fail for a
# 404 and for a bad token alike, and only the message tells them apart: reading the
# exit status alone is how a cleanup that deleted nothing reports success.
MISSING_MESSAGES = {
    # gh api answers "gh: Not Found (HTTP 404)" for an absent release.
    "release": re.compile(r"HTTP 404"),
    # A tag is a git ref: deleting one that is not there says "Reference does not
    # exist", and a 404 from the API says the same thing in its own words.
    "tag": re.compile(r"does not exist|HTTP 404", re.I),
    # git push --delete of a branch that is not there says this, and exits non-zero.
    "branch": re.compile(r"remote ref does not exist"),
}


def read_result(kind, status, message):
    """What a read of a rehearsal target means: gone, present, or unknown.

    Only a message that says the thing does not exist means gone. Anything else that
    failed - a 401, a rate limit, a dropped connection - means this run cannot say,
    and a run that cannot say must fail rather than report that it cleaned up.
    """
    if kind not in MISSING_MESSAGES:
        raise ValueError("unknown target kind: %s" % (kind,))
    try:
        status = int(status)
    except (TypeError, ValueError):
        raise ValueError("status is not a number: %r" % (status,))
    if status == 0:
        return "present", "%s is still there" % (kind,)
    first = (message or "").strip().splitlines()
    said = first[0] if first else "no message"
    if MISSING_MESSAGES[kind].search(message or ""):
        return "gone", "%s is gone" % (kind,)
    return "unknown", ("could not check %s: the read exited %s and said: %s"
                       % (kind, status, said))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: publish_rehearsal.py --check-target --branch B --release FILE | "
              "--check-artifact --version V --present NAME --present NAME [--same-bytes]")
        return 2
    mode = args.pop(0)
    if mode == "--read-result":
        # Positional, because this is a question the shell asks in one line:
        # --read-result KIND STATUS STDERR_FILE
        if len(args) != 3:
            print("--read-result needs KIND STATUS STDERR_FILE")
            return 2
        kind, status, path = args
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                message = handle.read()
        except OSError as error:
            message = "the error output could not be read: %s" % (error,)
        try:
            verdict, sentence = read_result(kind, status, message)
        except ValueError as error:
            print(str(error))
            return 2
        print(sentence)
        return {"gone": 0, "present": 1, "unknown": 2}[verdict]
    values = {"--branch": None, "--release": None, "--version": None}
    present = []
    same_bytes = False
    while args:
        key = args.pop(0)
        if key == "--present":
            if not args:
                print("--present needs a value")
                return 2
            present.append(args.pop(0))
            continue
        if key == "--same-bytes":
            same_bytes = True
            continue
        if key not in values:
            print("unknown option: %s" % key)
            return 2
        if not args:
            print("%s needs a value" % key)
            return 2
        values[key] = args.pop(0)
    problems = []
    if mode == "--check-target":
        problems = branch_problems(values["--branch"])
        if not values["--release"]:
            problems.append("--release is required: a rehearsal names the release it "
                            "writes to before it writes")
        else:
            try:
                with open(values["--release"], encoding="utf-8") as handle:
                    problems += release_problems(json.load(handle))
            except (OSError, ValueError) as error:
                problems.append("the release file could not be read (%s): a rehearsal "
                                "writes nothing it cannot read" % (error,))
    elif mode == "--check-artifact":
        problems = artifact_problems(values["--version"], present, same_bytes)

    else:
        print("unknown mode: %s" % mode)
        return 2
    for problem in problems:
        print(problem)
    if not problems:
        print("rehearsal target is safe: nothing it writes can be reached by an installed copy")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
