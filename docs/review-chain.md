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
| `base_sha` | no | the base it was issued against |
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
5. **`base_sha`, when present, must be an ancestor of the current base tip**, so
   a verdict issued against an unrelated branch does not travel.
6. **`tested_merge_sha`, when present, must be a commit in this repository and
   must have `head_sha` as a parent**, so a fabricated or mismatched merge ref
   does not pass.
7. **An unclosed or unparseable block is an error, not a skip.** A verdict the
   gate cannot read is not a verdict.

The newest valid record per layer wins, so a rejection can be superseded by a
later approval and an approval can be withdrawn by a later rejection.

## 2. The two checks

`.github/workflows/verdict-gate.yml` runs on `pull_request_target`,
`issue_comment` and `merge_group`, and posts two status checks on the commit
the pull request is on:

- `verdict/code`
- `verdict/readiness`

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
