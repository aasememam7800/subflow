# The quality gates, and what each one refuses

Four gates run on every pull request and every push to main. They exist because
three specific things went wrong on 19 December, and each of them was a check
that could not fail rather than a defect someone missed.

This file is the record of those incidents. `docs/recurring-errors.json` is the
register that keeps them from coming back quietly, and `tools/recurring_errors.py`
fails the build when a register entry loses the test that guards it.

## 1. The landed tree was not the tested tree

A pull request was merged, and the evidence that the merged tree was the tree the
checks had run on was a manual comparison by the agent that made the merge. A
manual comparison is not evidence: nobody can re-run it, and nothing goes red
when it is wrong.

`tools/merge_tree_gate.py` rebuilds the merge instead. A merge of two commits has
one tree that git can produce without committing anything (`git merge-tree
--write-tree`, and a scratch worktree merge on older git).

The first version took the two parents from the commit under test and compared
the rebuild with that same commit's tree, which proves the merge is
**deterministic** and nothing more: a commit whose parents are anything at all
passes. That is a different claim from the one in the name, so the gate now takes
three inputs it did not derive from the commit:

- the two sides, from the event (`github.event.pull_request.base.sha` and
  `.head.sha`);
- the tree the run measured, read from that job's own identity certificate
  (`ci-identity-<job>.json`), not from the commit;
- the commit that was checked out, whose tree has to be that same measured tree.

It then rebuilds the merge of the two sides and compares:

- equal to the measured tree: the tree every job in this run measured is exactly
  the merge of the two sides the event names;
- different: the tree carries something no merge produces — a hand edit, a
  conflict resolution, or a merge onto a base nobody tested. The gate prints both
  full hashes and the files that differ, and fails.

Two self-test cases cover the difference: a clean merge on a **different base**
fails, and a checkout that is not the tree the event names fails.

That claim is only available where the event names two sides independent of the
commit under test, which is the pull request. On `push` and `workflow_dispatch`
the event names no sides at all, and on `merge_group` its `head_sha` *is* the
merge being tested, so a comparison against it is the same circularity in a
different costume. Those runs make the smaller claim and say so out loud: the
gate prints `CLAIM  : determinism only`, it refuses an `--expected-tree` that
comes from the run itself, and the job writes the same sentence into the step
summary. What is proven there is that the landing is the merge of its own two
parents; what is not proven is that this tree is the tree the checks ran on. A
merge group is the same shape as a push: its `head_sha` is the assembled group
head, so this verifies the identity of the group's tree and does not rebuild the
group from the candidates it was assembled from — those inputs are not in the
event.

A landing with one parent (squash, rebase) has no merge to rebuild. It is only
accepted when the run also supplies the tree the pull request's own run recorded
(`--tested-identity`, a `ci-identity` file written by that run), and the gate then
compares the landing against it: `MATCH: the landing is the tree the PR's own run
recorded`, or a `MISMATCH` that lists the paths that differ. Without that record
the gate fails, because a gate that passes without comparing anything is claiming
a check it did not run. On a pull request or a merge queue a single-parent
landing is a failure regardless, because the merge ref is missing.

On `push`, the workflow fetches that record itself: it takes the pull request
number from the merge commit's subject, asks the API for the PR's head, finds the
`quality-gates.yml` run on that head, and downloads its `ci-identity-merge-tree`
artifact. If any step of that cannot be done the identity is empty and the gate
decides on what it actually has, which for a single-parent landing is a failure.

Every identity file found is passed to the gate, not the first one: `head -1` was
a silent choice between records that can disagree. The gate refuses to choose.
It fails, and says which conflict it found, when:

- no identity arrived at all — a failure, never a skip;
- the identity names several heads, or several bases for one head — the identity
  is the conflict, not the landing;
- the same record appears twice — duplicates are a conflict, not agreement;
- the identity carries no base, so it cannot be mapped to the landing at all;
- the identity's base is not the landing's parent — a matching tree does not make
  two landings the same one;
- the base is right and the tree is not — it prints both trees and the paths that
  differ.

A landing with no tested identity fails whatever its shape, including a merge
commit that could be rebuilt from its two parents: determinism is not a
tested-tree comparison, and a merge landing does not get to pass on it. The
narrower claim is still available, but only by name — `--determinism-only` — and
the log then says that is the whole claim. `--allow-single-parent` is accepted
for compatibility and decides nothing: the identity says which shape the landing
is.

### Until a landing has happened, this path has not run for real

The first real push to `main` after a landing is the first full verification of
the landing path. Until one has happened, the retrieval half has only been shown
by two separate experiments, and they are not to be read as one landing run:

- an Actions run on a scratch ref, which proved that `gh` authenticates with the
  job's token, that the lookup of the pull request executes, and that a mismatch
  refuses with the right message;
- the real `ci-identity-merge-tree` artifact from run 50568456822, downloaded
  with the workflow's own command and fed to the gate in the shape the workflow
  uses, which printed `OUTCOME: tested-tree-compared`.

The first is not evidence of retrieval and the second did not run inside a job.
The first post-merge push will print either the identity files it retrieved or
one of the refusals below, and that is the run that closes this.

A fetch failure must visibly refuse rather than pass. That is why every failure
on this path is worded as a refusal and not as a transient error: a missing
identity, a failed lookup, an unreadable run list, no successful run, more than
one candidate, a failed download and an empty artifact each say what they are and
each end with the gate refusing to accept a landing it could not compare.

The exact-head rule applies to two-parent merges only. On a merge landing the
recorded head must equal the landing's second parent, because an equal base and
an equal tree do not identify the head — two different heads can produce the
same tree. On a squash or rebase landing the landed commit is by design a
different SHA from the head that was tested, so the claim there rests on the
candidate, the base and the tree linkage instead, and no head equality is
required or expected. Reading the head rule as covering squash would make a
correct landing look broken.

The parity gate prints its outcome as three separate counts — measured
mismatches, problems in the gates or the runner itself, and files that could not
be executed — plus how many files were compared by execution, and then one RED
line naming which of them made it red. A run that compared nothing reads as no
evidence, not as a disagreement.

`tools/merge_tree_gate.py --self-test` proves each of those fails with its guard
in place and passes only because of it.

## 2. A run's result was read for a head it did not run on

A green run on a branch head was taken as the proof for the pull request, and a
run from an earlier main was quoted for the current one. Both are the same error:
the evidence describes one tree and the claim is about another.

`tools/ci_identity.py` gives every job an identity — the full commit, the full
tree, the event and the run — prints it in the log, writes it to the step summary
and uploads it as an artifact. It fails when the checkout is not the SHA the run
is recorded against, because everything that job measures is then about a
different tree.

`tools/ci_identity.py judge --expected <sha> --evidence <artifacts>` is the
verdict, and the job that runs it is called **gate verdict**, not "readiness
verdict". Its `needs` covers the five gate jobs in this workflow and nothing
else: the Windows build, the test shards and the end-to-end run are separate
workflows, and a green gate verdict says these gates ran on this tree and
passed, not that the pull request is ready. A name that promised more than the
job measured would be the same defect the gates exist to catch.

Each job writes its certificate under its own name
(`ci-identity-<job>.json`) and uploads it as its own artifact. That matters: the
first version wrote `ci-identity.json` in every job and downloaded the artifacts
with `merge-multiple`, so the names collided, one file survived, and the verdict
accepted it as the whole set. A verdict that reads one file and speaks for five
jobs is exactly the defect these gates exist to catch.

The judge refuses any evidence file whose commit or tree differs from the one
being judged, and it refuses to judge nothing: a verdict with no evidence behind
it is not a verdict. It also refuses when the set of certificates is not exactly
the set of expected jobs — a missing job, a second certificate for the same job,
a certificate from a job nobody expected, or a record that does not say which job
it came from. `--self-test` proves each of those refusals. That refusal is the point — it is what turns "I looked at
the run and it was green" into a statement the repository can check.

## What the gate-shape tests cannot see

`tests/test_verdict_gate_workflow.py` reads the workflow as text, without a YAML
parser and without the network, and its widest helper is `output_writes`. Two
things are outside what it can honestly claim, and both are written into the
helper's own docstring rather than left for the next reader to discover.

A single `>` is not distinguished from `>>`. A step that truncates the outputs
file is recorded as an ordinary write, not as one that destroys what earlier
steps wrote. What catches it in practice is the shape of the job: the condition
is read from the file after the last step that writes to it, so a truncating
step loses the keys before it and the failure lands where the loss is.

The file is read as text, not as YAML. Anything YAML resolves before the shell
sees it is invisible here: a `\n` inside a scalar, a script outside the
workflow that takes the file path as an argument, a write that never spells
`GITHUB_OUTPUT` in the workflow at all. The tests therefore prove that every
direct write in the file follows the rule. They do not prove that no other write
exists, and a green run must not be read as that claim.

## 3. A document named a test that does not exist

A documentation commit renamed tests and left four references behind. Nothing
noticed: the document read as precise, and the next reader who wanted to see the
test it named looked for a file that was not there. The same thing had already
happened once in an allowlist reason, which named `tests/test_qt_drop.py`, a file
that never existed.
<!-- not-in-tree: tests/test_qt_drop.py | this paragraph is the example of a wrong reason, so the name it used has to stay in it as a name that does not resolve -->

`tools/docs_refs.py` reads `docs/**/*.md`, the root documents (`*.md` and
`README*`) and `tools/*allowlist*.txt`, and checks every test file path, every
test file name and every test name against the tree. The root documents are in
scope because that is where a reader looks first: `README.txt`, `README_BUILD.md`,
`CHANGES-M1.md` and `UNIFIED.md` are the files a new person opens, and three of
them carried references to tests that had been deleted. In the allowlist files
it checks `reason:` lines only: a `module:` or `name:` key names the thing that
was deleted, so its absence is the subject, not a dead reference.

The path and the name are also checked as a pair when a document writes them
together with `::`. Checking each half separately
lets a wrong attribution through whenever the paragraph happens to name the right
file somewhere else in the same paragraph, so the written pair is what decides,
and a name that is not written with any file is attributed to the nearest file
named above it in the paragraph.

A document that is deliberately about something deleted says so with a marker:

```text
<!-- not-in-tree: <each reference it exempts> | <why it is gone> -->
```

The marker covers the paragraph it sits in, the gate prints every marked
paragraph in its output so a marker is never silent, and the marker itself is
checked: if any reference the marker names is in the tree again, the marker is
stale and the build fails. A marker that names three references goes stale as
soon as one of them comes back, because a marker that is half true is a
paragraph that reads as history while part of it is present again.

## 4. A recurring error with no test behind it

`docs/recurring-errors.json` lists the errors that came back more than once. Each
entry carries at least two dated occurrences with their evidence, the guard that
stops the next one, and the test that exists today and would fail if it came
back. `tools/recurring_errors.py` fails the build when an entry has one
occurrence, no test, a date that is not a real calendar date, a test name the
named file does not define, or a test in a path the runner never collects
(`tests/**/test_*.py`): a guard the suite does not run is not a guard.

Each occurrence carries its own `id`, and the evidence reference is separate
from it. Two references to one happening — the document it was written in and
the pull request it was fixed in — are one occurrence, and the register refuses
the same id twice. Without the id, "two occurrences" would only mean "two
strings", and two descriptions of one incident would count as a repeat.

Adding an error to the register is a decision, not a note: it says this happened
twice and here is what catches it. An error that happened once belongs in its
pull request.

## 5. A gate said "this test exists" and the runner never ran it

Both gates read the tree without executing it, so they have their own copy of the
runner's rules: a `test_*` function at module level (sync or async), and a
synchronous `test_*` method on a class that really inherits `unittest.TestCase`,
defined in the same module, in a file the runner collects (`tests/**/test_*.py`).
Inheritance is resolved from the imports — `from unittest import TestCase as
Case`, `import unittest as ut`, `unittest.case.TestCase` written in full — and
not from what a class is called.

A static copy of a rule is not the rule, so the copy does not claim parity. It
claims that a definition matching the written rules exists, and
`tools/discovery_parity.py` holds the real thing: it runs the runner's own
`discover_ast` and `build_suite` over the same `tests/**/test_*.py` files the
gates walk and fails on any difference in either direction. A file the
environment cannot import is printed as unverified rather than counted as
agreement, and a difference in the file set itself is printed and failed, never
closed with an allowlist.

Known limit, recorded rather than hidden: a name that is imported and then
redefined (shadowed) after the import is not resolved statically. The parity step
is what catches that case.

The parity step compares at the repository root, which is where the runner runs
in CI as well. It is a claim about that context, not about every context: a test
module whose discovery depends on the current directory (a file read through a
relative path at import time, for instance) can give a different answer when the
tool is started from somewhere else. The self-test measures that difference and
prints both runs rather than assuming it away, so discovery that depends on the
working directory is outside the guarantee this gate makes.

## Decisions

**One workflow, not two.** The gates could be split into a tree/identity workflow
and a docs/register workflow. They are kept in one, for three reasons that are
about this repository rather than about taste. The verdict needs all five
certificates in one run: it fails when a job is missing, duplicated or
unexpected, so a split would either lose that check or need a cross-workflow
lookup the judge does not have. The work is seconds, not minutes — the identity
job takes about five seconds and each gate job under thirty — while the wait
observed on the night these were written was runner queueing of five to thirty
minutes; two workflows double the queue exposure and save no work. And a
path-filtered split would skip the docs gate on exactly the changes that break
it, since a documentation-only change is when references rot. The failure
message is the cost of one workflow, and each job already prints its own name and
its own reason.

**`tools/docs_refs.py` stays, and it subsumes `tools/check_reference_paths.py`
from #192.** The two overlap on `tools/*allowlist*.txt`: #192's tool checks
test-file paths in the two allowlists and `docs/parity-mapping.md`, skipping
`module:` lines, with no test-name checking and no marker for history. This gate
reads those same files and also checks bare test file names, individual test
names against the `def test_*` in the tree, every document under `docs/`, the
root documents, and a history marker that is itself checked for staleness; it has
seven self-test cases and runs in the shards as well. Anything #192's tool would
catch here, this catches; the reverse is not true. So #192 does not need to be
reverted, and once this lands its tool is a subset — the choice is to drop it in
#192 or to leave it as a second, narrower check, and either way this file is the <!-- not-in-tree: tools/check_reference_paths.py | tools/check_reference_paths.py is the tool in #192 and is not on this branch; this paragraph compares against it -->
one that owns the rule.

## The team rule this forces: resolve conflicts on the branch, not at the merge

The merge-tree gate fails a merge whose tree is not the rebuild of its two
parents, and a hand-resolved conflict is exactly that. So a branch that conflicts
with main is fixed by bringing main into the branch and resolving it there, where
the resolution is a normal commit that the rest of the gates can see and the next
merge is clean. Resolving at merge time, or letting the conflict editor commit
its markers, produces a tree no reconstruction can reproduce — and on #193 it did
commit the markers themselves, which the baseline check then caught.

What the gate can and cannot see about that: it reads the merge commit GitHub
builds for the pull request (or the one the merge queue builds), so a branch that
already contains a hand-resolved merge of main still passes **if** the final merge
is clean — the earlier resolution is inside the branch, not in the merge being
checked. A conflict resolved at merge time is refused, because there the
resolution *is* the merge.

## How the gates run

`.github/workflows/quality-gates.yml` runs them on `pull_request`, `push` to
main, `merge_group` and by hand, on ubuntu with no dependencies, in about a
minute. Each gate also carries a `--self-test` that builds a deliberately broken
fixture, proves the gate fails on it, and proves it passes on the healthy one.
The workflow runs those self-tests on every trigger, so a gate that stops being
able to fail goes red itself instead of reporting success.

The gates do not touch the Windows build, the shards or the end-to-end job: they
are separate jobs with their own timeout, and a defect in a gate blocks its own
pull request instead of the queue.

## What these gates do not cover

- **The tree that was tested is not the tree that behaves.** A matching tree hash
  says two trees are the same bytes, not that the build on them works. That is
  still the shards, the end-to-end run and the release checklist.
- **A conflict resolution is refused, not verified.** When two sides conflict,
  the gate fails; it does not check that a person resolved it correctly. A merge
  that needs a hand resolution therefore lands without this gate's approval, and
  the pull request has to say so.
- **The docs gate checks references, not claims.** A sentence that names a real
  test which no longer asserts the thing it is quoted for passes.
- **Pull request descriptions and code comments are not read.** A description
  that quotes a number or a test name that is wrong passes every gate here; it
  has to be caught in review. The same numbers written in `docs/` are covered.
- **A hand-resolved merge is refused, not verified.** See the rule below.
- **The register is only as good as its entries.** It catches a missing test, not
  a test that kept its name and stopped asserting the behaviour (rule 31).
- **Nothing here has been run on Windows.** The gates are stdlib Python and git;
  the CI runs them on ubuntu, and the tests in `tests/test_quality_gates.py` run
  them in the Windows shards as well.

## Follow-up work, deliberately left out of this pull request

This round closes here, so three known edges of the marker rule are written down
instead of fixed in the same change:

- **A marker covers its whole paragraph.** A paragraph that mixes history with
  the present needs the marker to name every reference it exempts, and a reader
  who marks one reference gets the others checked. Making the unit smaller than
  the paragraph is a design change, not a fix.
- **A marker that names two references is parsed on commas.** Each name is
  checked on its own, which is what the rule needs, but a name that itself
  contains a comma cannot be written.
- **A marker on a paragraph with no references is not checked at all.** The gate
  skips a block that has nothing to resolve before it looks at the marker, so a
  marker with no reason passes there.
