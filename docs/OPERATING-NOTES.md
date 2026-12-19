# Operating notes

Facts about this repository's CI that the constitution deliberately does not
carry, because they change without the document changing. Rule 36 points here
for the required contexts and for the windowed job.

## Required contexts on main

The branch ruleset on main requires seven contexts: `static`, `tests (shard 1 of 4)`, `tests (shard 2 of 4)`, `tests (shard 3 of 4)`, `tests (shard 4 of 4)`, `build`, `parity`. Read from ruleset 29845570 on 19 December 2026.

## The windowed job

Workflow `.github/workflows/windows-qt-tests.yml`, "Windowed evidence for #182 (lock, close, queue)", on the branch `probe/poster-windowed-186`. It carries two jobs: "Lock, close and queue tests on the synthetic merge of #182" and "140 toolbar, list height and one outputs row on the synthetic merge". Neither is a required context on main, so a pull request can read "all checks passed" with the job that applies to it never having run. Read on 19 December 2026.
