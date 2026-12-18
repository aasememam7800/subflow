# Merge and test audit

Per-file reasoning that a count cannot carry. Rule 31: a test that is removed,
skipped or changed names the capability it protected and what covers it now.
This file is where the reasons live, so the next reader does not have to
reconstruct them from a commit message.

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

The four instances, with the behaviour each test was protecting, are catalogued in
`docs/merge-symbol-audit.md` on the #58 branch, which is not merged at the time of
writing. When it lands, the two documents point at each other: the audit records
what reached the user and what did not, and these notes record why the checks can
lie about it.
