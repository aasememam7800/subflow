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

A head SHA is never carried between reads. Fetch the pull request object, the check runs for the SHA it returns, and `refs/pull/<n>/merge` in the same call, and compare the merge ref's second parent to that same SHA. If `updated_at` is newer than your previous read, the whole tuple is re-read rather than reused.

Why it is written down: on 2026-12-19 a merge ref was reported stale because it was compared against a head read five minutes earlier; the branch had moved and the ref was correct. A tuple assembled from two reads at different times is not evidence, and the failure looks exactly like a real blocker.
