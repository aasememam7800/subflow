# Operating notes

Facts about this repository's CI that the constitution deliberately does not
carry, because they change without the document changing. Rule 36 points here
for the required contexts and for the windowed job.

## What these notes are, and who keeps them

**The live read is the source of truth.** The branch ruleset and the checks
that actually reported on a commit are read at the moment of the check. This
file is a dated record of what was true when it was read, not a condition
anyone has to meet, and where the two disagree the live read wins and this file
is corrected to match it.

The merge-queue owner keeps it: the notes are re-read and updated when the
ruleset changes or when the probe branch's jobs change, and again at the start
of each review batch. Every entry carries the date and the time it was read.

**Who holds that role: unassigned.** No owner has named a holder, and a name
is not to be inferred from who has been doing the work or from who signs the
reads. This line stays unassigned until the owner names someone, and then it
carries the name and the date it was confirmed. While it is unassigned, Rule 15
lets the author record the gate evidence, labelled `read-not-emitted`; that is
one pair of eyes, not two, and the label says so.

**If the probe branch is deleted**, the windowed jobs stop existing. The
general case in Rule 36 does not depend on them and stands unchanged; the
section that named them is then deleted rather than left pointing at nothing.

## Required contexts on main

The branch ruleset on main requires seven contexts: `static`, `tests (shard 1 of 4)`, `tests (shard 2 of 4)`, `tests (shard 3 of 4)`, `tests (shard 4 of 4)`, `build`, `parity`. Read from ruleset 29845570 on 19 December 2026.

## The windowed job

Workflow `.github/workflows/windows-qt-tests.yml`, "Windowed evidence for #182 (lock, close, queue)", on the branch `probe/poster-windowed-186`. It carries two jobs: "Lock, close and queue tests on the synthetic merge of #182" and "140 toolbar, list height and one outputs row on the synthetic merge". Neither is a required context on main, so a pull request can read "all checks passed" with the job that applies to it never having run. Read on 19 December 2026.
