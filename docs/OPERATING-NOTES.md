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

The branch ruleset on main requires seven contexts: `static`, `tests (shard 1 of 4)`, `tests (shard 2 of 4)`, `tests (shard 3 of 4)`, `tests (shard 4 of 4)`, `build`, `parity`. Read from ruleset 29845570 on 19 December 2026.

## The windowed job

Workflow `.github/workflows/windows-qt-tests.yml`, "Windowed evidence for #182 (lock, close, queue)", on the branch `probe/poster-windowed-186`. It carries two jobs: "Lock, close and queue tests on the synthetic merge of #182" and "140 toolbar, list height and one outputs row on the synthetic merge". Neither is a required context on main, so a pull request can read "all checks passed" with the job that applies to it never having run. Read on 19 December 2026.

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

## A stash costs a branch here; a fresh clone costs a minute

`git stash` corrupts the object store on these sandboxes. The symptom is not a
stash error: it is the next command that reads an object, with `inflate: data
stream error` or `error: file .git/objects/pack/pack-<hash>.pack is not a GIT
packfile`, while the working tree is intact and `git status` still answers. On
24 December 2026 two workers hit it, one of them twice, and both recovered the
only way that works: a fresh clone, then re-push the branch they were holding.
Whatever the stash wrote, the store does not come back.

The habit that replaces it, for the case a stash is usually reached for - wanting
the old code to prove a test red - is to read the old file out of the commit and
run against that copy (`git show <base>:<path> > /tmp/old.py`), or to check the
parent version into the path and put it back afterwards (`git checkout <base> --
<path>`, run, `git checkout HEAD -- <path>`). Both are reversible; a stash is not,
which is what makes it the one git command here that can cost a branch.

This is not a defect anyone can fix from inside the repository, so it is a note
and not a test: nothing in `tools/` stashes, and a test could only assert this
sentence. If the check-out-and-put-back ever becomes a script, the script is what
gets the test.

## The vault password file is a copy, and a token rotation leaves it stale

A push fails with `Invalid username or token` and the token itself is fine,
because the file at `/home/sandbox/.vault/<item>/password` was written when it was
copied and rotating the token on GitHub does not rewrite it. The fix is to write
it again from the vault - `tools vault write-file --name "GitHub subflow classic"
--key password --return-channel app_chat` - and retry the push with the explicit
URL and the credential helper. Do not go looking for a new token, do not ask for
one, and never put one in a URL or a transcript. The next rotation will happen
without warning, which is why this is here rather than in the message that
announced the last one. Written 24 December 2026.

## A guard that asserts a spelling rejects correct code

Three guards went red on correct work in one evening on 24 December 2026, and
none of the three was a defect in the code it judged:

- A probe guard asserted that `add_paths` returned within 0.5 seconds, and
  refused a busy Windows runner at 2.62 s, 0.95 s, 0.59 s and 0.61 s across four
  heads. The times were the runner's, not the code's. It now asserts thread
  identity, which is the behaviour it was always about.
- The uninstall census asserted that the delete line began with `del`, and
  refused `if exist "%DEST%\%%F" del /q ...` written on one line - a correct
  implementation. It now matches the command and its target anywhere in the line.
- The blank-cue guard is the counter-example: it asserts that a consumer calls
  `is_blank`, which is a behaviour, and it accepted every correct consumer while
  refusing the one that tested the text itself.

So a guard has two questions, and both have to be answered before it merges:

- **Does removing the fix make it fail?** That is prevention, and it is what the
  revert count in a pull request body measures.
- **Does a correct alternative implementation still pass?** That is tolerance,
  and nothing measures it unless someone asks.

A guard that passes the first and fails the second is worse than no guard: it
turns correct work red, and it teaches the next person to route around the check
rather than to trust it. The spelling a guard reaches for is almost always the
cheapest thing to assert and the wrong thing to promise.

The practical test, before writing the assertion: name two other correct ways to
do the same thing, and check the assertion accepts them. If it does not, assert
the effect instead - that the consumer asked the question, that the command and
its target appear in the line, that the thread is the one that started it.
