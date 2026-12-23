# Test harness notes

Properties of the harness itself: how a test can pass for the wrong reason, and
what that looks like in a run. This file is not the per-file audit - rule 31's
per-test reasons live in `docs/merge-symbol-audit.md`. The two point at each
other and neither repeats the other's list.

## Tests that carry state between files

A property of the harness, not of one file. A test file that passes alone,
passes with half the other files of its shard run before it, and fails when all
of them run before it is telling you that something accumulates in the process
and the file reads it. The failure then looks like a product defect and moves
around as the shard plan changes, because the plan is derived from timings and
a new test file shifts the partition.

How to recognise it in a minute:

1. Run the file alone. Green means the code under test is fine on its own.
2. Run it with the shard's file list, exactly as CI does. Red means the context,
   not the file.
3. Run it with half the list before it, then the other half. Both green while
   the whole list is red means accumulation rather than one bad neighbour.
4. Then look for the assertion's own fallback: a helper that tries the widget
   first and then forces the page's state is defeated if the page re-reads the
   widget after the fallback.

First instance, 18 December, `tests/test_qt_cue_preview.py`: two tests failed
with "selecting row 1 left the page on row 0" in shard 2 and passed in shard 1
on the previous head. `select()` forced `page.current` after `selectRow` did not
take, and `_update_preview()` then read the table's stale selection back over
it. Clearing the selection before the fallback fixed it: the full shard-2 set
went from 267 pass 2 fail to 269 pass 0 fail. The same shape appeared three
times earlier in `tests/test_qt.py`'s timing helpers, which is why this is
written as a property of the harness rather than as a patch note.

These four instances are the state-carrying ones and they are listed here, not
in the audit: `tests/test_qt_cue_preview.py` (the selection read back over the
fallback) and the three earlier ones in `tests/test_qt.py`'s timing helpers. The
audit has a different four - `set_key_state`, `_ensure_keys`, the watch panel and
tray entries, the burn panel's preset row - which are code written and never
reached. Two lists of four, two different failures; the audit records what
reached the user and what did not, and these notes record why a check can lie
about it.

Constraints the harness lives with, written down so they are not rediscovered as
surprises.

## Qt tests cannot run in the development sandbox

PySide6 is not installed there, and installing it is not part of the setup. The
Qt test files (`tests/test_qt*.py`, and anything importing `subflow_qt.window`)
therefore run in CI only.

What that costs, so it is planned for and not complained about later:

- A local green run of a non-Qt file says nothing about the Qt files. The only
  full answer for a Qt change is CI on the pushed head.
- Every Qt fix costs one CI round-trip, and a shard takes 10 to 12 minutes when
  it is slow rather than broken. Fixes are batched for that reason.
- The shard plan matters more than it looks: a Qt file that lands in a slow shard
  costs the whole shard's wall time before anyone reads a result.
- A Qt failure arrives as a test name and a traceback in the job log, never as a
  local reproduction. Reading the log is the debugging step, and a shard that
  stops printing is not the same as a shard that is slow: check the timestamps
  between dots before calling it a hang.

## No shard is slower by construction, and what that hides

`tests/test_qt.py` used to carry 136 tests that open a window and probe media
through ffmpeg, and it landed in shard 3. After the split it carries 18, and the
window tests it used to hold live in the eight area files instead: burn, drops,
editor rows, export, language settings, manifest, queue, and sync/translation.
Shard 3 holds `tests/test_qt.py` together with
`tests/test_qt_workspace_drops.py`, `tests/test_qt_workspace_editor_rows.py`,
`tests/test_qt_folder_watch.py` and `tests/test_qt_media_smoke.py`.

Ask the planner rather than remembering a number:
`python tools/shard_plan.py --check --of 4`. It prints each shard's modeled
seconds, the sum across shards, and the files it has no weight for. Do not copy
those figures into a document, this one included: they are the model's answer for
one head, and the sentence this replaces was right when it was written and wrong
a commit later. A shard that runs well past its modeled time is the one to read; a
shard that prints nothing is a hang whatever its model says. The rule of thumb
stands: dots with gaps of ten or twelve seconds are progress, and no new dot for
several minutes is a hang worth reading the log for.

Two states look the same and are not. A file listed in `_unmeasured` was never
measured at all. A file in `_zero_measured` was measured at 0.0 s, which cannot be
told apart from a file that ran nothing, so it is weighted at `_default_seconds`
like an unmeasured one. The planner prints only the first list by name, so read the
second out of the table before calling a shard's model accurate.

Regenerating the table needs a fresh shard run. The four artifacts it was last
built from are not in the repository, and a run's artifacts expire on GitHub's
retention, so nothing committed here can rebuild it: run
`python tools/run_tests.py --timings out.json` per shard on the Windows runner,
merge the four `files` maps into `tools/test_timings.json`, and update its
`_source`. `python tools/check_timings.py --print-ceiling` reads the ceiling the
committed table implies, which is what the workflow passes as `--file-timeout`.

## A count assertion is a coincidence of the current implementation

Four times in one night a test asserted a number - how many saves, how many
methods, how many writes - and went red while nothing was wrong: something
upstream moved and the number moved with it. The number was never the contract;
the behaviour was. Assert what must be true (every toggle reaches a save, the
file carries the new value, the first failure is named with its reason) and let
the count be a consequence.

This is the same error as the shared-state finding above, from the other side: a
test that asserts a coincidence of the current implementation breaks the moment
anything upstream moves, and it teaches the next reader that the count was the
point.

## The inventory check has no file of its own

The runner compares the tree's test inventory with the base commit's: every
test that exists in the base, by name and by file, must still be in the tree.
The reference is read from git at run time, so a pull request carries no
inventory of its own.

It used to be a committed JSON inventory of the whole tree, generated with
`--write-baseline` and committed. Six of the nine open pull requests touched that file on 18 December,
and the reviewer's fifth merge condition - no PR-touched file changed in base
since review - made every merge invalidate the other five: fifteen re-syncs and
re-reviews for a file with no code in it, at twenty-five to thirty minutes of CI
each.

Two things this rules out, both worth keeping:

- **Generating the baseline during the run from the working tree.** That
  compares a tree with itself, which can only match: rule 2, a check that cannot
  fail. What makes the old file work is that it was written before the change
  and reviewed with it, not that it was a file.
- **Comparing counts.** A name set catches two removals cancelled by two
  additions, which counts never did, so the guard is stronger than the one it
  replaces. Counts also proved nothing about coverage (rule 31): a test that
  keeps its name and stops asserting still counts.

An intended removal goes in `tools/test_removals.json` as a key of the form
`<test file>::<test name>` with the reason as its value, or just `<test file>`
with the reason when a whole file went. An entry whose test is back in the tree fails, so the record cannot rot.
An entry that matches nothing anywhere is a warning rather than a failure,
because a removal from two years ago and a typo look the same from here.

Additions need nothing. That is the point: the file is touched by a removal,
which is rare and deserves a reviewer, and never by an addition, which is what
six open pull requests were each paying for.
