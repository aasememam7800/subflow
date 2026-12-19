## The problem

What goes wrong for the user today, and how it shows itself. A reproduction beats a description.

## The files

Which files change and why each one is in the change. If a file is here only because a gate demanded it, say so.

## The test that proves it, and what it fails on if the behaviour breaks

The test that fails without this change and passes with it, named. If it was proved by removing the behaviour and watching the test go red, say that. A green run on its own is not proof.

## What the gates proved

**Who does this, and how the proof is attached.** The author asks for this read; the merge-queue owner performs and records it, and does not take the author's word for it. While that role is unassigned, the author records it and labels the entry `read-not-emitted`, which says plainly that one person did both halves. The read is the live ruleset's required contexts against the checks that actually reported on this commit, both taken at the moment of the check, and the entry carries the date, the time and the full 40-character SHA it was read against. Paste it here as text. A link to a job log is not the proof, because the person reading this may not be able to open the log.

**Say which of the two each line is.** Today the test runner does not emit executed and excluded counts, and the workflow token cannot read the ruleset's admin settings, so a subset count here is typed by a person rather than produced by a check. Mark every line `read` when a person read it from the ruleset or the check list, and `emitted` when a check printed it. A manual entry presented as check output is the thing Rule 36 exists to stop.

If a check ran a subset, its numbers: how many cases it discovered, how many it executed, how many it excluded, and the reason for each exclusion by name. A count without its exclusions is a count of a different set.

## What was not tested

What this change does not establish: platforms it was not run on, paths that were read rather than executed, numbers that were measured by someone else. Leaving this empty is a claim in itself.

## Which rule this touches

The rule in `docs/CONSTITUTION.md` that this change serves or is governed by, by number. If it serves none, say that too: a change that serves no rule is either the rule the document is missing or work nobody asked for.
