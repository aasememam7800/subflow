## The problem

What goes wrong for the user today, and how it shows itself. A reproduction beats a description.

## The files

Which files change and why each one is in the change. If a file is here only because a gate demanded it, say so.

## The test that proves it, and what it fails on if the behaviour breaks

The test that fails without this change and passes with it, named. If it was proved by removing the behaviour and watching the test go red, say that. A green run on its own is not proof.

## What was not tested

What this change does not establish: platforms it was not run on, paths that were read rather than executed, numbers that were measured by someone else. Leaving this empty is a claim in itself.

## Which rule this touches

The rule in `docs/CONSTITUTION.md` that this change serves or is governed by, by number. If it serves none, say that too: a change that serves no rule is either the rule the document is missing or work nobody asked for.

## Reading the API before you claim a tuple

Read the pull request's `head.sha` and `base.sha`, then fetch `refs/pull/<n>/merge` and its ordered parents, then read `head.sha` and `base.sha` again. If either SHA changed, or the parents are not exactly base then head in that order, discard the snapshot and start again. Record the read time and the SHA the jobs actually checked out. `updated_at` is a hint and never proof.

Why it is written down: on 2026-12-19 a merge ref was reported stale because it was compared against a head read five minutes earlier, while the branch had already moved. The ref was right and the report was wrong. A tuple assembled from two reads at different times is not evidence, and the failure looks exactly like a real blocker.
