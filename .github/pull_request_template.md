## The problem

What goes wrong for the user today, and how it shows itself. A reproduction beats a description.

## The files

Which files change and why each one is in the change. If a file is here only because a gate demanded it, say so.

## The test that proves it, and what it fails on if the behaviour breaks

The test that fails without this change and passes with it, named. If it was proved by removing the behaviour and watching the test go red, say that. A green run on its own is not proof.

## What the gates proved

The required contexts, read from the branch ruleset, against the checks that actually reported on this commit. Both read at the moment of the check, not from an earlier look, because a ruleset changes without anyone editing this template.

If a check ran a subset, its numbers: how many cases it discovered, how many it executed, how many it excluded, and the reason for each exclusion by name. A count without its exclusions is a count of a different set.

## What was not tested

What this change does not establish: platforms it was not run on, paths that were read rather than executed, numbers that were measured by someone else. Leaving this empty is a claim in itself.

## Which rule this touches

The rule in `docs/CONSTITUTION.md` that this change serves or is governed by, by number. If it serves none, say that too: a change that serves no rule is either the rule the document is missing or work nobody asked for.
