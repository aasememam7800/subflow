# The review chain: from convention to gate

Written 19 December 2026, after an audit of every merge into `main` between
`2026-12-18T23:43Z` and `2026-12-19T21:23Z` (#147 through #173, sixteen merges).

Updated 25 December 2026. Section 1 now says what a signature here is and is
not, which is Aasem's decision of 24 December: a signature is discipline, not
verification, and the gate tells you what was approved, not who approved.
Section 2 carries the required contexts as they stand today, twenty of them, and
section 4 covers the on-device layer and why it is not a second signature.

## What the audit found

- Every merge was a pull-request merge, and every merge commit's tree was
  byte-identical to the tree of the head it merged, sixteen of sixteen.
- Ten of the sixteen merged with a code verdict and no readiness verdict at
  all.
- #190 and #191 merged with no independent review comment on the pull request.
- CI on the merge commit has never gated anything. All seven required contexts
  started four to six seconds *after* the merge and finished 12 to 58 minutes
  later. #164 merged at `05:01:29Z`; its shard 2 completed `failure` at
  `05:09:24Z` on the merge commit, which left `main` red and blocked nothing
  that followed.
- The ruleset `main: pull request, required checks, up to date` (id 29845570)
  blocks a red required check on the pull-request head and requires branches to
  be up to date. Required approvals is 0. No workflow read a comment, so a
  missing verdict blocked nothing.
- Both review layers post from the same GitHub account.

The conclusion is not that the reviewers did bad work. It is that the platform
was never asked to check any of it, so "reviewed" was a claim the repository
could not verify, and a merge commit could be red before anyone looked.

## 1. The verdict record

A verdict is a comment on the pull request that carries one fenced block:

```
<!-- subflow-verdict v1
{
  "schema": "subflow.verdict/v1",
  "pr": 173,
  "layer": "code",
  "verdict": "approve",
  "issuer": "aasememam7800",
  "issued_at": "2026-12-19T21:21:36Z",
  "head_sha": "34c5d8807f5f05012d29bb523316c5e1b99f9f01",
  "base_sha": "7dd8fe87258b8b79c9e80b0875e59d739bb7fac6",
  "tested_merge_sha": "4f8f87a91b60e1d5394dcc12990f9789f89b9a33",
  "scope": "engine.py, filestate.py, subflow_qt/{preflight,queue,state,strings,window}.py",
  "evidence": ["7/7 checks green on this head", "merge ref tree equals the head tree"],
  "not_tested": ["windowed Windows layer", "real-device capture"]
}
-->
```

The prose around it is for people. The block is for the gate. A comment may
carry both, or two blocks (one per layer).

### The fields

| field | required | what it is |
|---|---|---|
| `schema` | yes | exactly `subflow.verdict/v1` |
| `pr` | yes | the pull request this verdict governs |
| `layer` | yes | `code` or `readiness` |
| `verdict` | yes | `approve` or `reject` |
| `issuer` | yes | the login that issued it |
| `issued_at` | yes | ISO-8601 with an offset, no guessing |
| `head_sha` | yes | the full 40-character commit this governs |
| `base_sha` | yes | the base it was issued against, the full 40-character commit |
| `tested_merge_sha` | no | the merge ref that was actually tested |
| `scope` | yes | what the verdict covers |
| `evidence` | yes | what was seen firsthand, non-empty |
| `not_tested` | yes | what it does not cover, may be `[]` |
| `dual_coverage` | no | `{"same_person": true, "rests_on": "..."}` |
| `attestation` | no | `{"channel": "...", "ref": "...", "at": "..."}` for a trusted-channel confirmation |
| `code_comment_id` | readiness only | the comment id of the code record this readiness verdict rests on |
| `notes` | no | free text for people |

A readiness record has to name the code record it rests on, and readiness fails
when that record is absent, is not the one that decides the head, or is a
reject. It used to answer "is this ready to land" without naming what it rested
on, and on 2026-12-26 #532 merged on a readiness record that rested on "every
check passed" - a check that was green over a rejection - so nothing in the
chain ever read a decision (#538).

A readiness record posted before this field existed does not carry it, and rule
7 makes a record the gate cannot read fail its layer rather than be skipped. So
every readiness record already on a pull request stops counting the moment this
lands, and has to be signed again with the reference. That is the whole set, not
only the open pull requests.

### What the gate refuses

A record does not pass by being well-formed. It passes by governing the pull
request being merged, right now:

1. **`pr` must be the pull request the comment is on.** A verdict written for
   #191 and cited on #173 fails with "names PR #191 but was posted on PR #173".
2. **`head_sha` must be the current head.** A verdict whose head has moved
   fails, and the new head needs a new verdict.
3. **`issuer` must be the login that posted the comment**, and must be on
   `.github/verdict-issuers.txt`. A record cannot name someone who did not post
   it, and a login that is not on the list cannot issue one.
4. **`issued_at` may not be later than the comment that carries it** (by more
   than five minutes of clock skew).
5. **`base_sha` binds the composition, and a moved base survives only when the
   files that moved are not the pull request's.** A verdict names the head and
   the base it was issued on, and the base moves as the queue merges. The gate
   asks three questions, in this order.

   **First, is the record's base an ancestor of the tip?** If it is not, the
   record is refused before anything else is asked: a commit from another
   branch is not a base this pull request ever sat on, and disjointness between
   two unrelated commits proves nothing. This refusal is on its own and it is
   not subject to the file question below.

   **Second, if the base tip has not moved,** the record binds as it always
   did, and the composition is still measured in git: merging the tip into the
   head must produce the head's own tree (`merge-tree --write-tree`). A content
   change there makes the merge tree differ from the head tree and the verdict
   is void: "names base <a>, but the base tip is <b> and the merge does not
   land as read: the merge tree <t1> is not the head tree <t2>".

   **Third, if the base tip has moved,** the record still binds when the files
   that changed between the record's base and the current tip are disjoint from
   the files the pull request changes. That is measured with `git diff
   --name-only` against the pull request's file list. The record does not claim
   the composition was tested; it claims the files it reviewed are not the ones
   that moved. What looks at the composition is the shard run on the merged
   head, and nothing else does - a base change can add a test this code now
   fails, or change a helper's meaning, without touching the same file.

   If the base tip cannot be read, the file list cannot be read, or no merge
   tree could be computed, the gate fails rather than guessing.

   The gate requires git 2.38, the version that added
   `merge-tree --write-tree`, and refuses with the version it found when it is
   older. It used to fall back to a merge in a throwaway index on older gits,
   and that is gone on purpose: a fallback is a second implementation of the
   very measurement this rule exists to make, so when the two disagree the gate
   approves a tree it did not compute and nothing in the output says which one
   ran. A refusal that names the missing capability is a fact; a quieter
   approximation is a guess. The workflow already fetches full history for the
   same reason, so requiring a modern git costs nothing that is not already
   being paid.
   This rule is the reviewer's: he approved the ancestry proposal on the
   condition that the tree that will land is exactly the tree that was read.
6. **`tested_merge_sha`, when present, must be the merge that lands.** It has
   to be a commit in this repository with exactly two parents: the `base_sha`
   the record names as the first parent, and the `head_sha` it names as the
   second. That is the commit GitHub builds when it merges the pull request, and
   it is the only composition that tests the tree which will actually ship
   (#436, `bind()` in `tools/verdict_record.py`). Three refusals, each saying
   which one it is: a commit that is not a two-parent merge is refused for that
   reason; a merge whose parents are the head then the base is refused by name,
   because it arranges the same two commits the other way round and tests a tree
   nobody will ship; a merge whose first parent is some other commit is refused
   with the sha it actually has. What this means for a person reading the
   record: `tested_merge_sha` does not mean "a merge I ran the tests on". It
   means "the tree that will land", and a record whose tested merge was built
   the other way round is not a weaker verdict, it is a verdict about something
   else.
7. **A record the gate could not use never helps the layer it names.** An
   unreadable block fails the layer it names - both layers when the block does
   not say which one - and a layer never falls back to an older record on the
   same head. A refused record is judged by the newest record, not by any
   record: a refused approve that is the newest cannot pass the layer, a
   refused reject blocks it, and either is superseded by a later readable
   record on the same head. That last clause is what keeps the ordinary
   re-approval working - approved, the base moves so the composition no longer
   lands, approved again on the new tip. Before this, an unreadable block was
   skipped and the layer went on to an older approve on the same head, which is
   how a green `verdict/code` can sit over a rejection (#538). The reason now
   travels into the check's own annotations, so a green context states the
   record it counted and every block it did not count.
8. **An unclosed or unparseable block is an error, not a skip.** A verdict the
   gate cannot read is not a verdict, and the failed check names the block it
   could not read instead of reporting only that no verdict was found.

The newest valid record per layer wins, so a rejection can be superseded by a
later approval and an approval can be withdrawn by a later rejection.

**What "newest" means, exactly.** Newest is the largest of the tuple
`(issued_at, the comment's created_at, the comment id)` - compared in that
order, and the later elements only break ties. `tools/verdict_record.py` has
one function that computes it, `_moment()`, and the sort that chooses the
record calls that function rather than repeating the tuple, so a change to the
rule cannot leave a second copy behind.

The readiness-versus-code order is a different rule and worth saying so: it
compares `issued_at` only, because a readiness record names the code record it
rests on by id rather than by time.

**`issued_at` is supplied by the issuer and is not independently verified.**
The five-minute rule above bounds a timestamp that is *later* than the comment
carrying it; it puts no bound at all on an earlier one, because a comment's
`created_at` is the only anchor the platform gives us and a record can claim
any time before it. So the record that decides a head is chosen first on a
self-declared time, and publication order alone cannot tell you which one won.
That is a property of the design, not a defect in it: the alternative is a
trusted clock we do not have.

**Two things the output distinguishes, and a reader should too.** A *parse
failure* is a verdict block the gate could not read; it is listed in the "blocks
that were not counted" section, and that section is absent when the list is
empty. A *binding refusal* is a record the gate read and then declined to count,
because it named another head, another base, or a merge tree that does not land
as read; those are named in the layer's own reason, not in that section. So a
missing "blocks that were not counted" section means nothing failed to parse -
it does not mean nothing was refused, and the layer reason is where a refusal is
read.

**A superseded record is named, not hidden.** When a layer counts one record and
an earlier record for the same head could not be counted, the reason says both:
which record it counted, and which one it passed over and why ("names tested
merge e1cb366, whose first parent is 8d33438, not the base 7e95a72 it names -
and a later readable record supersedes it"). A gate that refuses silently and a
gate that refuses legibly are the same gate until someone reads the output.

### What a record does not prove, and who may issue one

**A signature is discipline, not verification.** That is Aasem's decision of 24
December 2026. There is no second person reviewing here, so this document stops
implying that there are two: a signature is what a person put their name to, and
it is not evidence that a different person read the change. The gate tells you
what was approved, not who approved. Every paragraph below is the mechanism
behind that sentence, and none of it should be read as independence the platform
can check.

**What does the work, concretely.** `verdict_gate.collect()` reads the pull
request's comments, keeps the ones carrying a `subflow-verdict` block, validates
each block and checks its prose and its signature line, then hands the survivors
to `verdict_record.evaluate()`. `evaluate()` groups them by layer, keeps the
newest valid record in each, and a layer passes only when that record's
`verdict` is `approve`. The function that decides whether a record governs this
pull request at all is `verdict_record.bind()`, and its first two checks are the
ones a reader should know: `pr` must be this pull request, and `head_sha` must
equal the head GitHub reports right now, compared as a string, with the refusal
naming both ("names head `34c5d88`, but the pull request head is `9f1e2b4`").
There is no tolerance on the head and no close enough: a head that moved by one
commit needs a new record. The base is the one field that survives a move, and
only under rule 5 - ancestry first, then the file question - so "the base moved"
is never on its own a reason to accept a record. The two results become the job checks
`verdict/code` and `verdict/readiness`, both are required contexts on `main`, so
the refusal is a red required check and GitHub will not merge past it.

**The gate binds a record to a head.** It does not prove an independent issuer, and it does not prove that advisory comments were read or acted on. A reviewer's advisory notes are separate comments; they never make `verdict/code` green, and a record posted by the same side that wrote the change certifies the composition, not a second opinion.

**One issuer today: `aasememam7800`.** `.github/verdict-issuers.txt` lists the logins allowed to issue a verdict, one per line, and `tools/verdict_gate.py` reads that file from the base branch. A record whose `issuer` is not on the list is refused, and a record posted by an account other than the issuer it names is refused with both names.

**To add an issuer**, add the login to `.github/verdict-issuers.txt` in a pull request and get it merged. Nothing else changes: the gate reads the file from the base branch, so the new issuer takes effect on the next pull request rather than on the one that carries the change, and a pull request cannot add itself to the list it is judged by.

**The signature line names the account's owner, not the role.** A record ends with a line naming the issuer, the phrase `written by his assistant`, and optionally the role the assistant worked under - `under the role name Mohamed` on the blocks on this repository. The gate checks that the line names the issuer's own name; a line that names only the role is refused, because a signature that disagrees with the account is exactly what the check exists to catch. The role name is a convention for the reader, not a second issuer.

**Why the role name is allowed at all.** Because the line also says, in the same sentence, that an assistant wrote the block. The role is the name the assistant worked under; it discloses who drafted the text, and the `written by his assistant` half is what makes that a disclosure rather than a claim to authority. A reader who knows the account owner's name is not left thinking that a second person at the company reviewed the change: the line names the owner, says an assistant wrote it, and gives the role that assistant answered to. What it must never do is name only the role, or name the role as the `issuer` - the gate refuses both, because then the signature would be claiming an authority that does not exist rather than describing who held the pen.

## 2. The two checks

`.github/workflows/verdict-gate.yml` runs on `pull_request_target`,
`issue_comment` and `merge_group`, and reports two checks on the commit the
pull request is on:

- `verdict/code`
- `verdict/readiness`

They are **job checks**, not check runs created through the API. The gate used
to publish them with `POST /check-runs` against the head; the checks were green
and correct, and a required status check still did not count them — same name,
same app (`15368`), same suite, same head, and GitHub kept reporting
`Expected — Waiting for status to be reported`. The seven other required
contexts are job checks and matched without trouble, so the verdict now travels
the same way: one job per layer, named exactly `verdict/code` and
`verdict/readiness`, running with `if: always()` so a blocked verdict is a red
check rather than a skipped one. A skipped job does record a check, with the
conclusion `skipped`, and that is the danger rather than a saving: a required
status check is satisfied by a `successful`, `skipped` or `neutral` status (see
GitHub's protected-branch documentation), so a gate that skips itself on the
pull request it judges reports a pass it never decided.

A comment needs one extra step, because a comment-triggered run happens on the
default branch and its check suite belongs to that branch: the comment does not
publish anything itself. It reads the pull request's head **at that moment**,
not from the comment's own payload, then finds the `pull_request_target` run
whose event was that exact head **on that pull request** — a run from another
pull request that happens to share the head is refused — and re-runs it. No
matching run, or a run still in progress, fails the step with that reason
instead of re-running something else. That run keeps the same event and the
same base-branch checkout, and its job checks land on the head — so the check
that carries a verdict is always a job check, on every path, and there is only
one mechanism writing those two names.

The two reporting jobs are therefore gated on the event, never on a value the
gate produced: `if: always() && github.event_name != 'issue_comment'`. A
comment run's suite belongs to the default branch, and a comment with no
re-runnable run left the deciding job with no output at all, which a condition
on that output could not see — the two jobs ran and recorded a failure against
`main`'s tip instead of against the pull request. With the event in the
condition they do not run on a comment, so no failure of theirs is recorded on
`main`; what such a run records there is two `skipped` checks, which are not a
failure and are not a decision about any pull request.

Five named cases on the comment path report a warning and stop instead of
failing the deciding job:

1. the pull request's head and base could not be read, with the reason kept to
   the status — not readable, refused or rate-limited, or a server error — and
   never the body of the response;
2. they came back empty;
3. GitHub returned no `pull_request_target` run of the gate for that head. The
   list is filtered by head at the source (`head_sha=`) and by pull request
   number here, because two pull requests can share a head, so the warning says
   what was searched rather than claiming no run exists anywhere;
4. that run exists but is not completed, so it is already deciding the head;
5. GitHub refuses the re-run.

Each of those used to exit non-zero, which recorded a failure against the
default branch — a comment run's check suite belongs there — and told nobody
anything about the pull request. Each warning now says that no verdict was
evaluated, for which pull request, head and base, and that nothing was
published.

This is not a claim that the comment path cannot fail. Reading the run list is
the one step left failing on purpose: if that call fails, the job fails with an
error that says no re-run was sent and nothing was published. Turning that into
a warning would report a gate action that never happened.

Every way out of the comment path writes one line to the run's step summary, so
the run's own outcome is machine-readable and does not have to be inferred from
a green job: `no verdict evaluated — <reason> — PR #<n> head <sha> base <ref>@<sha>`,
or `re-run requested for <id> — no verdict evaluated by this run — PR #<n> head
<sha> base <ref>@<sha>`. A comment run reports neither of the two contexts, so
that line is where its result lives.

`workflow_dispatch` is a manual re-decision of one pull request, and it is not
excluded from the two reporting jobs. A dispatch takes a `ref`, so it can be run
on the pull request's own branch, and then its two checks land on that head. It
publishes a real decision there, bound to an exact head and base: `failure` when
no verdict names that head, `success` only when one does.

The exclusion was tried and reverted, and the reason is worth keeping: a
`skipped` check satisfies a required status check. Excluding the two jobs from a
dispatch would therefore have published `skipped` on a pull request's head —
satisfying the requirement without any verdict at all. The jobs run on every
event whose check suite can land on a pull request's head, and a dispatch on a
pull request's branch is one of those.

**A block that opens and never closes is named whether or not the pull request
passed.** The decision file carries an `unreadable` list, the deciding run emits
one `::warning::` per block, and the run summary lists them under "Verdict
blocks that could not be read". Until it did, the note existed only inside the
reason of a layer that had already failed, so a pull request that passed on
other records said nothing at all about the attempt: a malformed block posted on
#524 sat inside a green run without a mention. Reporting it changes no decision.
The layers still pass or fail on the records that bind, and a block nobody could
read was never one of them.

### A rule that reads backwards

**Any exception in the condition of a required job widens enforcement; it never
narrows it.** A skipped check satisfies a required status check, so `if: false`
on a job named after a required context is not "the gate stays out of the way" —
it is "the gate reports a pass it never decided". Every `if:` on these two jobs
has to be read that way, and the only exclusion that is safe is the one whose
event can never put a check on a pull request's head.

What the wrapper itself reports matters, and it is not the same as what the
pull request's checks say. On the path where it does re-run, the job prints
`re-run requested for <id>: this run evaluated no verdict and published nothing`
with the head and the base. After the re-run starts it reads the pair again and
states whether it still holds; if the pair moved, or could not be read, the
warning names that, and says the re-run judges the pair it was sent for. A
green wrapper job therefore means a re-run was requested — never that a verdict
was reached, and never that the pull request's checks are fine. Those are read
from the pull request's own head.

The two paths also run in separate concurrency groups:
`verdict-gate-<pull request>-comment` and `verdict-gate-<pull request>-gate`.
One group for both let a comment cancel the run it was about to re-run, so the
re-run found nothing completed and the deciding job failed on `main`. With the
event class in the group, a comment supersedes only an older comment and a push
supersedes only an older gate run. `workflow_dispatch`, which has neither a
pull request nor a merge group, falls back to its own run id so two dispatches
do not cancel each other.

Separate groups stop the cancellation; they do not by themselves stop two runs
racing over the same head. What the comment path does about that: it reads the
pull request's head and base in one call at selection time and matches the run
by pull request number and head, re-reads the pair after the re-run starts, and
names any move in a warning. It does not publish a decision itself, so it
cannot publish a stale one; the re-run decides, and the gate binds a verdict to
an exact head and base — a verdict naming any other base is refused. The pair a
decision was actually reached on is written into `verdict-decision.json` as
`head_sha` and `base_sha` and printed in the run log, so the tuple is on the
record even when the answer is blocked.

Both are red until a valid verdict for that exact head exists. A pull request
with no verdict at all gets two red checks within seconds of opening, and the
check body says which layer is missing and what to post.

The workflow checks out **the base branch**, never the pull request, so a change
cannot edit the gate that judges it. The issuer list is read from the same
checkout, so adding a reviewer is a reviewed change on `main`.

### Making them required

Nothing above blocks a merge until the ruleset says so. The order that was
followed here, and the order to follow again:

1. The workflow runs in non-required mode on real pull requests, and is shown
   to pass on a genuine verdict and to fail on a fabricated one.
2. Only then are `verdict/code` and `verdict/readiness` added to the required
   checks on `main`.

When the switch is flipped, every open pull request immediately needs a valid
verdict for its current head. That is the intended effect and the reason the
switch is a decision, not a follow-up.

**The switch is flipped. This is the state read live on 25 December 2026.** The
ruleset `main: pull request, required checks, up to date` (id 29845570,
`enforcement: active`, last updated `2026-12-25T12:23:39Z`) requires twenty
status contexts:

`static`, `tests (shard 1 of 4)`, `tests (shard 2 of 4)`, `tests (shard 3 of 4)`,
`tests (shard 4 of 4)`, `build`, `parity`, `verdict/code`, `verdict/readiness`,
`upgrade`, `pinned-install`, `Timings table matches the run`, `Qt tests on the
real Windows display`, `run identity`, `merge tree is deterministic`, `docs
references resolve`, `the tree and the constitution still describe the
repository`, `recurring errors have tests`, `every gate can still fail`, `gate
verdict`.

It also sets `strict_required_status_checks_policy: true`, so a branch has to be
up to date with `main`, and `required_approving_review_count: 0`, so the platform
asks for no approving review.

Two consequences, and they are not the same consequence:

- **The green tick is enforced.** The platform refuses a merge with a red
  required check, and `verdict/code` and `verdict/readiness` are required
  contexts, so a merge with no valid verdict for the exact head is refused by
  GitHub and not by anyone's discipline. The audit above found that no workflow
  read a comment, so a missing verdict blocked nothing; that is no longer true.
- **The record is not.** Nothing in the platform checks who wrote the comment. A
  green `verdict/code` says a record naming this head, posted by a login on the
  issuer list, exists. It does not say a person read the change. That part is
  discipline, and section 1 is where it is written down.

The ruleset is a settings page, so the live read is the source of truth and the
list above is a dated record of it, not a condition to meet from memory. Section
5 is the check that it has not moved without a record.

## 3. The merge queue

A merge queue builds and tests the merge commit *before* it lands, instead of
after. `build-windows.yml` has carried a `merge_group` trigger for a while, but
no ruleset used it, so the trigger fired for nothing and the queue did not
exist on `main`.

A queue on `main` needs three things to be true at once:

1. **The `merge_queue` rule is on the ruleset** that targets `main`.
2. **Every required check fires on `merge_group`.** A check that does not fire
   on the queue's commit makes the queue reject the entry or hang, which is
   worse than having no queue.
3. **The check timeout covers the slowest required check.** The Windows build
   has taken 58 minutes on this repository; the queue timeout is set above it.

Checked before switching the queue on, and what to check again if a workflow is
added:

- `build-windows.yml` — `static`, `tests (shard N of 4)`, `build`: has
  `merge_group`.
- `capability-parity.yml` — `parity`: had **no** `merge_group` trigger and an
  explicit `exit 1` for any event it did not recognise. Fixed here, with the
  queue's `base_sha` used as the comparison base rather than the current `main`
  tip, because the queue can build on a commit that `main` has already moved
  past.
- `verdict-gate.yml` — `verdict/code`, `verdict/readiness`: fires on
  `merge_group` and recovers the queued pull requests by walking the first
  parent chain of the queue's merge commit, so each queued head has to carry
  its own verdicts. If it cannot recover them it fails rather than passing on
  an empty set.

## 4. The independence question

Two different problems get called "the review isn't independent":

- **Attribution** — who issued this verdict. The platform sees one account, so
  a typed name inside a comment proves nothing about who wrote it.
- **Substantive independence** — whether the review was really a second pair of
  eyes on work the reviewer did not direct.

The options, and what each one actually buys, are set out for the owner to
decide. This document records the state of the platform, not the decision:

- Both layers currently post from `aasememam7800`.
- The repository has exactly one collaborator with write access.
- The gate reports `same-person dual coverage` whenever both layers resolve to
  one login, and counts it as **one** reviewer, never two.
- A `dual_coverage` block with `same_person: true` must cite the extra review it
  rests on (`rests_on`), and is still never counted as two.
- An `attestation` block lets a verdict cite a trusted-channel message by
  reference and time. It is recorded and shown in the check output; it is not
  treated as a second identity, because a reference inside a comment is still
  written by whoever holds the account.

### The on-device layer, and why it is not a second signature

Serag's opinion on a candidate, formed after the device check, is a second layer
in the sense that matters to a release: it can stop one. `docs/STABILITY-PLAN.md`
gives him the technical verdict on a candidate after the device check and the
right to object, and a stability objection stops the work until it is answered.
Constitution rule 12 is the same fact in the release's own terms: a release
candidate is one build from one commit, installed on clean Windows, against a
mandatory and ordered checklist, and any single failure means no release.

Two things follow, and the second is the one a reader has to hold on to:

- **It is not a check.** `tools/verdict_record.py` has exactly two layers,
  `code` and `readiness`, and nothing in `tools/verdict_gate.py` reads an
  on-device opinion. The opinion stops a release because a person stops it and
  says so, not because a required context turns red. A green board is not
  evidence that the opinion was given.
- **It comes from the same account, so it does not establish a second
  identity.** This repository has one account and more than one person using it,
  and rule 37 is explicit that the author field proves the account and never the
  author. An on-device opinion recorded as a comment on that account carries the
  same limit as every other verdict here: the gate can bind it to a head, and
  nothing binds it to a different person.

## 5. The gate that protects the gate

A ruleset is a settings page, and a settings page can be changed by anyone with
admin and leave no record anywhere. `tools/ruleset_guard.py` reads the live
ruleset for `main` on a schedule and on any change under `.github/`, and fails
when the `pull_request` rule is gone, when the required contexts no longer match
the baseline in `.github/ruleset-baseline.json`, when "branches must be up to
date" is switched off, when the ruleset has been edited at all since that
baseline was written, or when any of the last twenty commits on `main` did not
arrive as a pull request merge committed by GitHub.

That last check is the one that would catch a bypass after the fact. A merge
made on someone's laptop and pushed looks exactly like a real merge in its
message, but its committer is the person, not GitHub.

## 6. Not stacking merges onto a red main

`tools/main_red.py` answers one question: is a required check on the tip of
`main` known to have failed. Pending is not red and missing is not red, because
every merge leaves `main` pending for half an hour and a gate that cries wolf
gets ignored. `plan` names the commit that introduced the red tip and the
revert command, including the `-m 1` a merge commit needs.

## 7. A cancelled check is red, and a re-run is not a first attempt

The main-is-red detector treats `cancelled` as red, on purpose. A required
context that was cancelled did not pass; nobody knows what it would have done,
and the one thing that is certain is that the merge commit was never tested by
it. The same goes for `timed_out`, `startup_failure` and `action_required`.

A re-run is not a green first attempt either. If a shard is cancelled halfway
and the run is re-run, the re-run can be green and the first attempt is still a
thing that happened to main. Rule 23 of the constitution says a flaky test is
fixed rather than re-run; a cancelled test is the same argument one step
earlier, and cancelling a slow job to free capacity is how a suite stops being
evidence.

So when the detector says main is red because a context was cancelled, it is
not being wrong about the branch. It is reporting that the branch was left in a
state nobody measured, and the fix is to run it again properly rather than to
teach the detector that cancellation counts as success.

**A cancelled verdict gate cannot be cleared by a later green, and that is why it must not happen.** On 25 December a body edit cancelled an in-flight gate run on #398. The cancelled run's `verdict/code` and `verdict/readiness` had already reported failure (suite `139725167947`, 01:26:57Z), and the green suite that superseded it (`139722257777`, 01:27:37Z) did not clear them: the merge was refused with "2 of 9 required status checks are failing" until the cancelled run itself was re-run, which updates its check runs in place. A required context is resolved per check suite, not per check run, so a green in a newer suite is not enough.

Two consequences, both now in `verdict-gate.yml`. A comment run never cancels another comment run: the concurrency group still separates the comment path from the gate path, and cancellation is now conditional on the event, so a push still supersedes an older push run for a head that moved. And when the deciding job is cancelled, the two reporting jobs say exactly that - `verdict/code issued no verdict: the decision was cancelled` - instead of the "did not pass" line that reads as a judgement on the code. They stay red, because nothing was judged and the merge must wait; what changes is the claim the check makes.

## 8. Who may re-run a required check, and why a shard looks hung

**A cancelled required check is evidence, not noise.** Only the owner of the
review may re-run it. A re-run is allowed for a runner failure that the run
itself reports; it is not allowed because a shard has been running longer than
someone expected. When a required context is cancelled, the merge commit was
never tested, and the record of that must survive rather than be replaced by a
green re-run an hour later.

**A cancelled shard and a failed shard are different facts, and the gate says
which.** Both are red to the detector, because neither one tested the commit,
but the check output names the conclusion: `failure` means the code failed,
`cancelled` means nobody found out. Collapsing the two into "red" is how a
cancelled run becomes a rerun becomes a green that proves nothing.

**The temptation is real and it is a defect on our side.** Shard weights come
from `tools/test_timings.json`, and that file's measured source is run
50452825686 from #176, taken before the Qt workspace files were split out. So
four files on `main` today are costed at the 5-second default while they are
minutes of work each: `tests/test_qt_close_lock.py`,
`tests/test_qt_right_click.py`, `tests/test_qt_teardown.py`, and
`tests/test_verdict_record.py`, which arrived with #199 and is both the newest
and the largest of them at 41 cases. Two more arrive with #202
(`test_qt_burn_colour_survives_restart`, `test_qt_burn_preset`). Any shard
holding them looks hung at the estimate (8.6 minutes) while it is merely
mis-weighted. Regenerating the timings from a
real full Windows run removes the trigger. Until then, a shard that runs long
is a known defect in the planner, not a reason to cancel it.

## 9. What a wedged shard costs, measured

Section 8 reads a shard that runs long as a mis-weighted planner. On 19 December
that was only half the story: `tests/test_qt_right_click.py` did not merely cost
more than its weight, it wedged, and the price of a wedge is now measured rather
than estimated.

Four `tests (shard 2 of 4)` jobs reached the job's sixty-minute ceiling on four
different commits that evening:

| job | started | completed | conclusion |
| --- | --- | --- | --- |
| 155962722710 | 22:04:38Z | 23:04:43Z | `cancelled` |
| 155964921518 | 22:13:35Z | 23:13:40Z | `cancelled` |
| 155965625694 | 22:18:50Z | 23:18:54Z | `cancelled` |
| 155965912873 | 22:20:25Z | 23:20:29Z | `cancelled` |

A fifth was still running when this was written. The four are not one branch's
bad luck either: they are on `feat/capability-manifest` and `ci/quality-gates`,
across four different commits, and the run on `main` is the fifth. A defect that
follows the shard rather than a branch is a defect in how the shard runs, not in
what any one branch changed.

**The comparison this rests on.** Shard 2 plans the same 31 files in the same
order on `a2183b5e` (main, without the fix) and on `e43930b8` (with it), and so
do shards 1, 3 and 4 - checked by running `tools/shard_plan.py` against both
trees rather than by eye. Same shard, same files, same order: `a2183b5e` reaches
the sixty-minute ceiling, and the first fixed head `685dfce6` finishes the same
shard in 4m10s with `tests/test_qt_right_click.py` passing its ten tests in
8.128s. The only difference between those trees is that file and the baseline
entry that moves with it.

**What that does not establish.** The mechanism. The file alone on Windows at
the pre-fix base passes in 7.012s (run 50555266567, nine tests), so whatever
wedges needs the shard's context rather than the file by itself; the guard
removes an unbounded wait that is the only difference in that shard, and nobody
has seen the dialog. The inference is strong and it is still an inference, so a
stall returning after this fix is a live possibility and should be read as new
information rather than as the fix having been wrong.

Three things follow from those rows, and each one argues for a per-test timeout
rather than for a longer job timeout.

**A timeout does not record as a failure.** All four are `conclusion: cancelled`
at the job, at the running step and at the check run. The timeout survives only
as an annotation on the check run: "The job has exceeded the maximum execution
time of 1h0m0s", next to "The operation was canceled." A rule that accepts only
a final failing conclusion cannot see this as a failure, although an hour of CI
was spent to learn nothing.

**A timeout takes the evidence with it.** The upload step warns "No files were
found with the provided path: timings-shard-2.json". Per-test timings are
written only when the runner finishes, so a wedge leaves `tools/test_timings.json`
exactly as stale as it was, and the file that wedged is costed at the
five-second default again on the next run. The measurement that would have
re-weighted it is the first thing the timeout destroys.

**The silence is the expensive part.** The log stops mid-file without naming a
test, so the hour yields neither a red line to fix nor a number to re-weight.
On the same commit, `tests/test_qt_right_click.py` ran its ten tests in 8.128s
once the modal in its cleanup was removed (#207). A per-test timeout would have
named the test in minutes; the job timeout named nothing in an hour.
