# -*- coding: utf-8 -*-
"""Move the publish step bodies into scripts, verbatim.

Why: the publish steps had never been executed, so a rehearsal could only copy
their text into a second workflow - which rehearses a copy and proves nothing
about the steps that run. One implementation, executed by the rehearsal, called
by the publish.

This is the move, and it is mechanical on purpose. A hand-move is reviewed by
reading; this is reviewed by seeing whole blocks leave one file and arrive in
another with no edit in between. Nothing here rewrites a line of a body: it
takes the block as it is, writes it, and replaces the block with one line that
calls the file.

    python tools/extract_publish_steps.py --check     # report, write nothing
    python tools/extract_publish_steps.py             # do it

Idempotent: a step whose run block is already a call to its script is skipped.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(os.path.dirname(HERE), ".github", "workflows",
                        "publish-installer.yml")
STEP_DIR = os.path.join(HERE, "publish_steps")

# Step name -> script name. Written out rather than derived, so the mapping is
# reviewable and a renamed step cannot silently become a different file.
STEPS = [
    ("Work out which run to copy from", "pick-run.sh"),
    ("Check the build has binaries to publish", "check-binaries.sh"),
    ("The artifact carries the installer for this exact version", "check-pair.sh"),
    ("Split into parts and push to the builds branch", "push-parts.sh"),
    ("Put the installer on the release for this version", "upload-assets.sh"),
    ("Read the release back and refuse if it is not the installer this build made",
     "read-back.sh"),
]


def find_step(lines, name):
    """(index of the `- name:` line, index of its `run: |` line, body indent)."""
    for index, line in enumerate(lines):
        if line.strip() == "- name: " + name:
            start = index
            break
    else:
        return None
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("- name:") and lines[index].startswith("      - "):
            return None                      # the step ended without a run block
        if stripped in ("run: |", "run: |-", "run: |+"):
            body = index + 1
            indent = len(lines[body]) - len(lines[body].lstrip())
            return start, index, indent
    return None


def extract(text):
    """(new workflow text, {script: body}, [problems])."""
    lines = text.split("\n")
    bodies = {}
    problems = []
    # Work from the bottom so earlier indices stay valid.
    found = []
    for name, script in STEPS:
        located = find_step(lines, name)
        if located is None:
            problems.append("publish-installer.yml has no step named %r with a run "
                            "block" % (name,))
            continue
        found.append((located, name, script))
    for (start, run_index, indent), name, script in sorted(found, reverse=True):
        if lines[run_index].strip() != "run: |":
            problems.append("%s: %r is not a multi-line run block" % (script, name))
            continue
        end = run_index + 1
        while end < len(lines):
            line = lines[end]
            if line.strip() and (len(line) - len(line.lstrip())) < indent:
                break
            if not line.strip():
                end += 1
                continue
            end += 1
        body = [line[indent:] if line.strip() else "" for line in lines[run_index + 1:end]]
        while body and not body[-1].strip():
            body.pop()
        bodies[script] = "\n".join(body) + "\n"
        call = " " * (indent - 2) + "run: bash tools/publish_steps/" + script
        lines[run_index:end] = [call]
    return "\n".join(lines), bodies, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="report what would move, write nothing")
    args = parser.parse_args(argv)
    with open(WORKFLOW, encoding="utf-8") as handle:
        text = handle.read()
    new_text, bodies, problems = extract(text)
    for problem in problems:
        print(problem)
    if problems:
        return 1
    already = [script for script in bodies
               if "run: bash tools/publish_steps/" + script in text]
    moving = [script for script in bodies if script not in already]
    if args.check:
        print("steps with a run block: %d, already extracted: %d, to move: %d"
              % (len(bodies), len(already), len(moving)))
        for script in moving:
            print("  would write tools/publish_steps/%s (%d lines)"
                  % (script, bodies[script].count("\n")))
        return 0
    if not moving:
        print("nothing to do: every step already calls its script")
        return 0
    if not os.path.isdir(STEP_DIR):
        os.makedirs(STEP_DIR)
    for script in moving:
        path = os.path.join(STEP_DIR, script)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(bodies[script])
        print("wrote tools/publish_steps/%s" % script)
    with open(WORKFLOW, "w", encoding="utf-8", newline="") as handle:
        handle.write(new_text)
    print("publish-installer.yml now calls %d script(s)" % len(moving))
    return 0


if __name__ == "__main__":
    sys.exit(main())
