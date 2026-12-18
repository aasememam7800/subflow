"""Write the one file list into every list-shaped ``for %%F in (...)`` in setup.bat.

setup.bat needs the same list of shipped files in five loops. Kept by hand, the
copies drift: when this was written, three of the five were missing
documents.py, text_translate.py and vertical_output.py, and the two checks that
had just been added were quietly verifying a list three files short.

The list lives in tools/setup_files.txt. This script expands it into the loops,
so the shipped setup.bat still reads as literals and tests/test_install.py keeps
parsing the file the user's installer actually runs.

    python tools/gen_setup_lists.py           rewrite setup.bat in place
    python tools/gen_setup_lists.py --check   report drift, write nothing
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCE = os.path.join(HERE, "setup_files.txt")
# setup.bat only. uninstall.bat keeps its own list on purpose: it deletes the
# files the installer created plus the installer's own logs, and it never
# deletes itself, so its set is not this set. The existing test that compares
# uninstall.bat against the tree stays as it is and still covers it.
TARGETS = [os.path.join(ROOT, "setup.bat")]

# `for %%F in (...)` with no closing `do` in the pattern, because the loops end
# three different ways: `do (`, `do for %%D in (...)` and `do for %%S in (...)`.
LOOP = re.compile(r"(for %%F in \()([^)]*)(\))")
# A file name: letters, digits, dot, dash, underscore. Anything with % * " or a
# path separator is a glob or a single-file loop and is left alone.
NAME = re.compile(r"^[\w.\-]+$")


def read_source(path=SOURCE):
    names = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            names.append(line)
    if not names:
        raise SystemExit("setup_files.txt is empty")
    return names


def list_blocks(text):
    """[(start, end, tokens)] for the loops that carry the file list."""
    blocks = []
    for match in LOOP.finditer(text):
        tokens = [name.strip() for name in match.group(2).split() if name.strip()]
        if len(tokens) < 3 or not all(NAME.match(token) for token in tokens):
            continue  # a glob or a single-file loop, not the list
        blocks.append((match.start(2), match.end(2), tokens))
    return blocks


def line_of(text, position):
    return text.count("\n", 0, position) + 1


def problems(text, names, label="setup.bat"):
    """Drift between the loops and the one list, as readable lines."""
    found = []
    blocks = list_blocks(text)
    if not blocks:
        return ["no list-shaped `for %%F in (...)` found in %s" % label]
    for start, _end, tokens in blocks:
        line = line_of(text, start)
        missing = [name for name in names if name not in set(tokens)]
        extra = [name for name in tokens if name not in set(names)]
        if missing:
            found.append("%s:%d does not carry: %s" % (label, line, ", ".join(missing)))
        if extra:
            found.append("%s:%d carries names not in tools/setup_files.txt: %s"
                         % (label, line, ", ".join(extra)))
    return found


def rewrite(text, names):
    joined = " ".join(names)
    out, last = [], 0
    for start, end, _tokens in list_blocks(text):
        out.append(text[last:start])
        out.append(joined)
        last = end
    out.append(text[last:])
    return "".join(out)


def main(argv):
    check = "--check" in argv
    names = read_source()
    total = 0
    drift = []
    for target in TARGETS:
        label = os.path.basename(target)
        with open(target, encoding="utf-8") as handle:
            text = handle.read()
        found = problems(text, names, label)
        total += len(list_blocks(text))
        drift.extend(found)
        if check or not found:
            continue
        with open(target, "w", encoding="utf-8", newline="") as handle:
            handle.write(rewrite(text, names))
        print("rewrote %d %s lists from tools/setup_files.txt (%d files)"
              % (len(list_blocks(text)), label, len(names)))
        for line in found:
            print(" fixed:", line)
    if check:
        if drift:
            print("the lists have drifted from tools/setup_files.txt:")
            for line in drift:
                print(" -", line)
            print("run `python tools/gen_setup_lists.py` and commit the batch files")
            return 1
        print("OK: all %d lists carry the same %d files as tools/setup_files.txt"
              % (total, len(names)))
        return 0
    if not drift:
        print("nothing to do: all %d lists already match (%d files)" % (total, len(names)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
