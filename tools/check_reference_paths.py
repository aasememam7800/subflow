#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''Every test path a reference file names has to still be there.

Three files tonight named tests that had moved, and CI stayed green through all
three. A reference that points at a test which is not on disk is a claim nobody
can check, and the reader has no way to know it rotted.

The rule is deliberately narrow: a token is a test path when it starts with
tests/ and ends in .py, and everything after it (::test_name, :69-72) is
ignored. Lines whose key is module: are skipped - in an allowlist that key
names the module that is gone, so a path on that line is supposed to be
missing.

No prose parsing beyond that, no network, no guessing at intent: a path that is
not on disk fails, and the failure prints the file, the line and the path.
'''
import os
import re
import sys

REFERENCE_FILES = (
    'tools/capability_parity_allowlist.txt',
    'tools/merge_symbols_allowlist.txt',
    'docs/parity-mapping.md',
)

# tests/<something>.py - and nothing that tries to read the rest of a sentence
PATH_RE = re.compile(r'tests/[A-Za-z0-9_./-]+\.py')
# In an allowlist, this key names the module that was deleted
SKIP_KEYS = ('module:',)


def paths_in(text):
    '''(line number, path) for every test path the text names, in order.'''
    found = []
    for number, line in enumerate(str(text or '').splitlines(), 1):
        stripped = line.lstrip()
        if any(stripped.startswith(key) for key in SKIP_KEYS):
            continue
        for match in PATH_RE.finditer(line):
            found.append((number, match.group(0)))
    return found


def check(root, files=REFERENCE_FILES):
    '''Problems as (file, line, path): every named path has to exist under root.'''
    problems = []
    for name in files:
        full = os.path.join(root, name)
        if not os.path.exists(full):
            problems.append((name, 0, 'the reference file itself is missing'))
            continue
        with open(full, encoding='utf-8', errors='replace') as handle:
            text = handle.read()
        for number, path in paths_in(text):
            if not os.path.exists(os.path.join(root, path)):
                problems.append((name, number, path))
    return problems


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files = REFERENCE_FILES
    if argv and argv[0] == '--root':
        root = argv[1]
        argv = argv[2:]
    if argv:
        files = tuple(argv)
    problems = check(root, files)
    if not problems:
        print('reference paths: %d file(s) checked, every test path resolves'
              % len(files))
        return 0
    for name, number, path in problems:
        where = '%s:%d' % (name, number) if number else name
        print('%s: %s does not exist' % (where, path))
    print('\n%d named test path(s) do not resolve. Point them at the test that '
          'carries the behaviour now, or drop the claim.' % len(problems))
    return 1


if __name__ == '__main__':
    sys.exit(main())
