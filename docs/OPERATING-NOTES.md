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

## Green where, on what

A test that runs a shell, resolves an executable, depends on a path separator, on
where a temporary directory lands, or on an interpreter version is not proven until
it has run on the Windows runner. Three cases on 23 December made the point in one
day: the runner guards needed Python 3.11 and failed everywhere else for the wrong
reason; a git read raced a repack in another worktree and reported a pack as
damaged; and a control that put a fake `git` on `PATH` reached the real git on the
runner, because bash there resolves its own first.

So "the tests pass" is an incomplete sentence. A branch body says which of its
tests have only run on Linux, and a reviewer is entitled to ask "green where, on
what" about any claim of green that does not say.

## Which evidence lines a check emits today

The runner prints no executed or excluded counts, and the workflow token cannot
read the ruleset's admin settings. So a subset count and the ruleset half of the
read are `read` lines, typed by a person, and never presented as check output.
Read on 19 December 2026.

## How a GitHub verdict is established as his own writing

No method is in use today: nothing in a comment on the shared account
distinguishes its author. Until one exists, every verdict takes the per-verdict
confirmation through Aasem's trusted channel. If he picks a way of publishing
that only he can use, it is recorded here and Rule 37 does not change.

## Required contexts on main

The branch ruleset on main requires 20 contexts: `build`, `docs references resolve`, `every gate can still fail`, `gate verdict`, `merge tree is deterministic`, `parity`, `pinned-install`, `Qt tests on the real Windows display`, `recurring errors have tests`, `run identity`, `static`, `tests (shard 1 of 4)`, `tests (shard 2 of 4)`, `tests (shard 3 of 4)`, `tests (shard 4 of 4)`, `the tree and the constitution still describe the repository`, `Timings table matches the run`, `upgrade`, `verdict/code`, `verdict/readiness`. Read from the active ruleset "main: pull request, required checks, up to date" on 25 December 2026, after the ruleset was edited at 12:23Z that day to add eleven checks that had been running but were not required - so a red one of those used to leave the merge button green. The earlier count of seven was wrong in the direction that matters: it left out both verdict checks, so a reader of this note could conclude the gate was optional. `check_release.py` compares this list with the checks the build workflow produces, so a context added to one and not the other fails rather than drifting.

## The windowed job

Workflow `.github/workflows/windows-qt-tests.yml` carries one job, "Qt tests on the real Windows display", and it runs on every pull request to main and on every push to main. It is one of the twenty required contexts listed above, so its result gates a merge; the push run is the record that main still passes it. The job exercises the window's paint path, the close and lock path and the layout guard on a real Windows display - which is why `tests/test_layout_fit.py` skips its real-screen assertion under the offscreen platform the shards use.

The earlier version of this note described two jobs on the branch `probe/poster-windowed-186` and said neither was required. Both halves were wrong by 26 December 2026: the workflow is on main with one job, and that job is required.

One half of this claim cannot be checked from inside the repository: whether a context is required lives in the branch ruleset, and reading it needs administration scope. That half comes from a read of the active ruleset on 25 December 2026 and it is written here with its date for that reason. The other half is checked: `tests/test_the_required_list_matches_the_workflows.py` fails if the document names a context no workflow produces, or if a workflow calls a required job optional.

## The check and the client must not disagree on the same field

Every condition in the publish read-back is one the updater enforces, asked in the
updater's own terms: asset names, size, sha256 digest, state `uploaded`, the
`browser_download_url` it builds itself, the tag, draft, prerelease, and
`releases/latest` returning this release. Where we cannot see a field the client
requires, that is a failure, not something to work around - an asset with no digest
is one the client refuses, so downloading it and hashing it ourselves would only
make our check pass on something no client accepts. A check that answers a
different question than the client asks is worse than no check, because it produces
confidence without covering anything. Written 23 December 2026, after three review
rounds found exactly that shape.

## A finding carries the head it was made on, in both directions

A reader and a writer quoting different heads will keep producing the same
exchange. A review of the read-back described a download fallback at :354 and
:357-365 that had been removed two commits earlier; the line numbers were right for
the head that reader had, and the claim was right for the head we had, and both
sides spent a round discovering it. `pulls/<n>` also reports a stale head after a
push - read checks by commit (`commits/<sha>/check-runs`), never by the pull
endpoint. So every finding states the head it was made on, and every answer states
the head it is true of. Written 23 December 2026.

## A PowerShell step is parsed here, not on the runner

`"$built: the resource was written as zeros"` is valid YAML, valid-looking, and a
parse error in PowerShell: `$name:` is a drive-qualified variable, so the step
never runs and every step after it is skipped. It took the `build` job red on
23 December 2026 to find it.

`tests/test_workflow_powershell_parses.py` extracts every `shell: pwsh` and
`shell: powershell` run block from the workflows and asks PowerShell's parser to
read it without executing anything. The parse half runs where `pwsh` exists - the
Windows shards - and skips with that reason elsewhere; the extraction half runs
everywhere and asserts it found blocks, so a broken extractor fails rather than
passing quietly.

The rule for the message itself: a variable followed by a colon in a PowerShell
string is `${name}`, never `$name:`.

## Published text is read back from where it is published

A record, a comment, a pull request body, a release note: after writing one, the
text that gets reported is the text read back from the API, never the text we
sent. On 23 December a pull request body was reported as updated when only the
local file had been changed; the published body still carried the pre-rebase
shas, a sentence claiming the branch needed no records, and a red-before claim
that had since been shown false. The write succeeded and nothing was published,
and the correction had to be made an hour later by someone reading the live
page rather than the write.

The read-back is one request. What it prevents is a false statement about our
own work, on the surface a reviewer reads first, which is the same reason the
records rule exists: a write is a claim about what we did, and only the
published copy can confirm it. Written 23 December 2026.
