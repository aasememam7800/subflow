# The review chain: from convention to gate

Written 19 December 2026, after an audit of every merge into `main` between
`2026-12-18T23:43Z` and `2026-12-19T21:23Z` (#147 through #173, sixteen merges).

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
| `notes` | no | free text for people |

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
5. **`base_sha` must be the current base tip, exactly.** A verdict binds one
   composition: this head on this base. A verdict issued against an older base
   fails with "names base <a>, but the base tip is <b>; a verdict binds the
   exact base it was issued on". If the base tip cannot be read the gate fails
   rather than guessing it, and if `main` moves the verdict has to be issued
   again on the new composition.
6. **`tested_merge_sha`, when present, must be a commit in this repository and
   must have `head_sha` as a parent**, so a fabricated or mismatched merge ref
   does not pass.
7. **An unclosed or unparseable block is an error, not a skip.** A verdict the
   gate cannot read is not a verdict, and the failed check names the block it
   could not read instead of reporting only that no verdict was found.

The newest valid record per layer wins, so a rejection can be superseded by a
later approval and an approval can be withdrawn by a later rejection.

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
