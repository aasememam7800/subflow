# SubFlow: the constitution

Version 1, written 18 December 2026 at Aasem's instruction that this be kept as one document and one reference so everyone works from it without drift. This is the public copy. Pricing and commercial argument are deliberately not in it and live privately with Aasem. The paid tier is named in Article 1 as product structure only, meaning which features are held back, never what anything costs.

Every party follows this file: the build agents, the reviewers, Muse, the second account, and anyone joining later. When something here is wrong, it is corrected here first and then everywhere else. Nothing is agreed by memory.

---

## Article 0: how to read this

This file mixes three kinds of statement and they must not be treated alike.

- **Confirmed**: Aasem or the group agreed it, and it is recorded.
- **Proposed**: someone suggested it and nobody has agreed.
- **Observation**: someone measured or watched it.

Where a line does not say which it is, treat it as proposed rather than confirmed. This is a coordination reference, not a signed agreement, and no line in it may be quoted as one.

---

## Article 1: the feature tree

### Golden: what the commercial build must have
1. **Pipeline health, coverage and resume.** A long file produces cues across all of its speech, split at word boundaries with a hard duration cap, checked by a gap and coverage checker, and measured before and after on the reference file. A run that fails or is interrupted can be understood and continued, not restarted from zero. Silent coverage loss is a pipeline failure, not a quality margin.
2. **Re-translate without wiping edits.** Running translation again keeps the user's hand corrections.
3. **Confidence without a number, plus a review queue.** An uncalibrated score is never shown as a number; weak cues go into a list the user can work through.
4. **Timing offset with frame preview.** Shift subtitle timing and see the frame it lands on.
5. **Engine transparency and first run.** The user can see which engine produced what, and a first run checks the machine and runs a sample before real work.

### Deferred, not dropped
- **Internal synchronised preview player** (a line-synced player in the app with a burn button). A risk for golden, kept for later. This defers the player and nothing else: frame preview (golden 4) and the preview playback fix are separate work and stay.

### After the five, if they turn out cheap
- Publish-ready export bundle
- Quality report

### 1.1
- Visible glossary, and term extraction for the user to approve
- CPS with preview and undo
- Multi-target translation
- Basic ASS templates
- Multi-script PDF export (open work; not a working export capability)

### Paid, optional
- Brand kit and professional templates
- Advanced automation
- Speaker separation and heavy voice processing, only after measurement

### Rejected
- Watermark
- Minute limits
- Cloud as an essential requirement
- Unmeasured languages

### Merged and frozen
Merging is an event, not an upgrade. A thing that is merged and frozen is decided: it ships as it is, and changing it is a new decision rather than a continuation.

How a frozen thing ships: **hidden and locked**. No announcement, no support, and no entry point the user can reach until it is unfrozen. The reason is not secrecy, it is arithmetic. Merging early stops the old branch from ageing into a permanent conflict, which is the same problem #67 had, and leaving the code on a side branch instead means it drifts against main forever. A lock means the user never meets it, so there is nothing to complain about and nothing to support.

**There is one list of frozen things, and it is the table in Article 5**, in rows whose item is marked *frozen* and whose status is *merged*. A second list anywhere else is how two people end up reading two different scopes.

**A frozen thing unfreezes at triage, not at a whim and not at a date.** What triage is, and what must exist before it is complete, is defined once, in Rule 28. Opening a slot under Rule 13 is separate. The frozen rows are reviewed with triage, and each one either stays frozen or takes its single written decision naming the feature, the SHA it will be unfrozen at, and the evidence required. Nothing unfreezes because it has been sitting there a while, and a merge or a green local run is not a release.

What is frozen today, in the Article 5 table: vertical output for TikTok, Reels and Shorts including the platform presets, and folder watch.

**Folder watch is merged, and one half of it is not connected.** Dragging a folder onto the window is still not wired: `folderDropped` has no consumer, and the pull request that would have connected it closed without merging. That is part of what the unfreeze decision has to settle, not a separate piece of work someone can pick up.

---

## Article 2: the standing constraints

These outrank any single feature.

1. **No claim without evidence.** Anything asserted about quality, speed or accuracy carries its measurement, and an unmeasured engine is the same failure as an unmeasured language.
2. **The Egyptian evaluation corpus stays private** and out of the public tree and its history.
3. **Arabic-first is a claim to be earned.** It comes out of the marketing if the accuracy gap is never closed.
4. **A silent installer does not pop a window.** No change that landed for a reason is reversed by a merge.
5. **Nothing is decided by being written down.** Writing it here makes it checkable, not true.
6. **The interface opens in English, and the language is a setting.** English is the default on a fresh install. The interface language is chosen from settings, and every other language is optional and off until the user picks it. This sits beside constraint 3 rather than against it: Arabic-first is a claim about quality, not a claim about what the app assumes on first open.
7. **A freeze ends in writing.** What triage is, and what must exist in writing before the freeze ends, including who may verify it, is defined once, in Rule 28. This constraint adds no second definition and no extra condition. It says only that a freeze which ends because somebody said so in a conversation has not ended.

---

## Article 3: where the golden five stand

The results below are historical measurements on the pre-shell app. They are unverified on the new shell at main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9`. Remeasure all five against a running build of current main, recording the exact SHA, whether it was an installed or portable build, and the scenario run. Keep the item 2 scenario as a test reference, not as evidence for this head.

- **#2 re-translate without wiping edits: verified in the demonstrated scenario.** One three-line file watched end to end: a hand-edited line survived verbatim, and a changed source was flagged out of date rather than overwritten. That is one scenario, not every path proven.
- **#4 timing offset with frame preview: close.** Shift and the burned frames work; the frame at the new offset and the protected-line count are missing.
- **#1 pipeline health and resume: half.** A failure shows its reason, but nothing resumes: start clears per-file state, re-runs the queue, and nothing persists.
- **#3 confidence without a number plus a review queue: absent.** The engine writes a .confidence.json sidecar per file and no widget reads it, so the app satisfies "no number" by showing nothing.
- **#5 engine transparency and first run: half.** Engine notes exist; there is no first run, no machine check, no sample.

---

## Article 4: the map, in order

Golden blockers first.

1. Continue an interrupted run instead of restarting it: per-file state that survives, skip what finished, retry what failed, a row that says which stage it is on. Blocks #1.
2. The failure surface as the failure, with the way out: install, retry, open log, what was already saved, in a card that fits at the default window size. Blocks #1.
3. A weak-cue review queue fed by the confidence sidecar the engine already writes. Blocks #3, and it is the cheapest of the five because the data already exists.
4. First run: check the machine, download the engine with progress, run one sample, then enable Start. Blocks #5.
5. The frame at the shifted time, plus the protected-line count. Blocks #4.
6. A visible reason beside every disabled control, in text rather than a tooltip, and every engine listed with why it cannot run.
7. A layout that fits at 1060x760 without hiding the options or the result.
8. Drop feedback inside the zone, and routing of a dropped subtitle, glossary or text to the right surface.
9. Keyboard: open, start, switch pages.
10. Colour discipline: one colour for confirmation, red only for real trouble.
11. Everything else: TMX review, music-pack progress, export and log polish.

### A run continues when the window is closed
Confirmed: closing the window during an active job hides it to the tray and the queue keeps running, instead of asking and cancelling. Aasem confirmed this directly at 04:41. It replaces four existing tests that guard the current cancel-on-close behaviour; those are replaced with tests that prove the queue continues after the close, with a written reason rather than a quiet deletion.
Proposed and not agreed: the indicator. A frameless always-on-top progress window rather than a Windows toast, since Focus Assist suppresses toasts and they cannot show live progress, with per-file progress and a click that restores the main window. Its shape and details are not part of the confirmation.
Status: the sequencing dependency is complete - #58 merged at `0db8ea6fe15e493234728afdaef643a5aed7bfa6` and Article 5 records it. It is built on #82's tray rather than a second tray implementation, and that requirement stands: the tray behaviour from #82 is reused, not rebuilt in parallel. The indicator above remains proposed, not decided.

---

## Article 5: what is merged, and what is not yet

Every row separates **status** from **verification freshness**. Status is one of **merged**, **PR open**, or **release published**. The Implementation SHA column identifies the merge or open PR head; the verification column says how current the evidence is. An old implementation SHA does not certify current behaviour.

The table was checked against main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9`. Rows changed in relevant files are marked stale or not remeasured. Article 3 records the outstanding running-build remeasurement for the Golden five. No item below is recorded as a published release.

Verification going stale never changes status: a merged feature remains merged and only its evidence needs refreshing.

| item | status | verification freshness | Implementation SHA (merge or PR head) |
|---|---|---|---|
| Vertical output for TikTok, Reels and Shorts (frozen) | merged | Stale: main changed `vertical_output.py` in `9107fb22bb1f4ad4dd0a4a6240bed1b5f5cf134f` (merge #103); current-shell remeasurement outstanding | `4d8c4f611726af6140f2845baaa5ddd2cb423456` (merge #80) |
| Folder watch (frozen) | merged | Verified against main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9`; folder drop remains disconnected, see Article 1 | `806dc7bee7da9149a5af04e4453195a589568fa3` (merge #82) |
| Right-click any file in Explorer to send it to SubFlow | merged | Verified against main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9` | `169f82f67582d0cbccfa0b2c9a536f538c10229f` (merge #95) |
| Cue duration capped at 7 seconds in reflow | merged | Stale: main changed `subtitles.py` in `9107fb22bb1f4ad4dd0a4a6240bed1b5f5cf134f` (merge #103); current-shell remeasurement outstanding | `dfad6b0dbeb95b94eeab5a877844e32a9cb3d910` (merge #96) |
| The updater | merged | Verified against main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9` | `c25ff04904f705af50bf246c9dd59153df991917` (direct commit on main) |
| Per-project memory, storage half | merged | Storage half verified against main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9`; consumer still being wired | `57851a4bb634e2283e1af079b6b6e95aa1c02fa6` (merge #77) |
| Export and delivery: SRT, VTT, ASS, SSA, TXT, Word, PDF, the QC check, the translation memory. The PDF path uses a single font, and Korean or Japanese export is refused when that font does not cover the glyphs (`exports.PdfFontCoverageError`, raised by `exports._pdf_check_coverage` with the message "No font SubFlow can use on this PC covers ..."); multi-script PDF is open work, see 1.1. Korean and Japanese being translation targets does not make them PDF-exportable. | merged | Stale: main changed `delivery_qa.py`, `qc.py` and `translation_qa.py` in `9107fb22bb1f4ad4dd0a4a6240bed1b5f5cf134f` (merge #103); current-shell remeasurement outstanding | `cf10752143c3e18380af76bd3b11f75fef76fa19` (formats); `60d4afe5bcb22330d0f312694d94beeff72654fd` (delivery QC); `b3bafd845232ef12a0192caac2eb2a69abf717c4` (translation memory, carried further by `5c357d659cb818f3f03bdf3939d978316fbd36b9`, merge #69) |
| Languages: interface strings are English and translated at runtime; fresh installs default to English; the saved choice overrides that default and the app's saved language on Aasem's tested machine is Arabic. Translation targets Arabic, English, Korean and Japanese; French and Turkish are source languages for transcription; Spanish and Russian are not in the build. | merged | Source-code check at main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9`; no gap found | `cf10752143c3e18380af76bd3b11f75fef76fa19` |
| One-window shell | merged | Post-fix main checked at `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9`; this is not a release | `0db8ea6fe15e493234728afdaef643a5aed7bfa6` (merge commit) |
| Release checks, capability parity, Windows end-to-end and merge queue | merged | Verified against main `7b2d0583e3c1560239c0ba5a14dfcdcb581ceec9` | `cf10752143c3e18380af76bd3b11f75fef76fa19` for the release checks and for the merge queue in the Windows workflow; `03cab9569b46478bc271f0fbeabe9acc88daf543`, merge of #61, for capability parity; `b821072c550b74b5633e7d5cd6641d2492e213f5`, merge of #62, for the Windows end-to-end job |
| Merge-symbols gate | PR open | Open PR #100, head `737a3243cfc6a51297434ab41b100d3d9449efc3` (the head at the time of writing; earlier heads `2055d8b28a2cb10df75b420b7e5f4ddd8cbe97d8` and `5206851c8985254a92643e135cfaba0db61eb553` are superseded); not on main | `5206851c8985254a92643e135cfaba0db61eb553` (historical: the first head the gate was written on, kept only to show where the work started; it is not the head to read for current behaviour) |

Nothing in this table is in a published release. The shipped build remains 4.0.0. PR numbers may remain as merge identifiers; SHAs are the verification evidence.

A row's verification is stale when main has moved in the files that row describes. The trigger is deliberately the files and not the head. "Older than the head" would fire on every row the moment anything merged, and a flag that is always on says nothing, which is the same defect as a check that cannot fail. Without any trigger at all, the table quietly becomes a set of certificates against older commits, which is exactly what happened to its first version: the states were recorded against `c7c21d976b6967ac04ebef1a4f5f598095ab48b6` and then read as if they described whatever main had become.

## Article 6: the contradictions, and how they were closed

The first three are decided and the decision is written beside each one, so that nobody reopens them by accident. The fourth is still open. A contradiction that is written down and left open is honest; one that is written down and then quietly read as settled is how a document starts lying.

1. **Hy-MT3 against the standing rule.** Closed: **Hy-MT3 is out of golden.** Golden 5 means transparency and a first run on whatever the default engine is, and nothing more. There is limited evidence that the output in the samples tested was in Arabic, which is not evidence that the Arabic is good, and the standing rule forbids shipping a language on unmeasured quality. It comes back only with a measurement on Arabic.
2. **The confidence chip.** Closed: **Option A, the tree wins.** A plain flag plus a weak-cue list. The mockup's green, amber and red number band is out, because golden 3 forbids showing an uncalibrated score as a number and a wrong 0.9 is worse than no number, since people trust it. The cost is one new screen and a threshold nobody has calibrated yet, and it is the only version where a red mark means something a user can act on.
3. **Chapters and description.** Closed: **cut.** They are a publishing feature in a tree built for subtitlers, and the one item worth cutting rather than scheduling. Basic ASS templates take their place in 1.1.
4. **Colour in the approved design.** The redesign adds four semantic colours on its components page and five in one queue mockup. If the rule is one colour for confirmation and red only for real trouble, the design document needs the same edit the app does, or the new shell ships the same problem.

---

## Article 7: how we work

These rules came out of one long night and they outlast any feature. They are the reason the file exists.

1. **Nothing is dropped silently.** A merge, a port or a decision that removes a behaviour names it, and says why. "It resolved" is not a resolution if a capability went with it.
2. **A check must be able to fail.** A test that cannot run on the platform it is written for, a gate that compares nothing, a warning that fires when everything is fine: each of these reports success for measuring nothing and is worse than no check, because it reads as coverage.
3. **Prove the test fails.** A test written after a fix that would have passed before it proves nothing. Where a test guards a new claim, it is shown to fail when the behaviour is removed.
4. **Reading is not running.** A behaviour read from the code is described as read; a behaviour watched in the app is described as watched. The two are never written in the same voice.
5. **Name the call, not the feeling.** A capability counts as reached only when the call that reaches it can be named and the user-visible behaviour is the same. "Equivalent" is not a softer word for "not there".
6. **Correct yourself out loud.** A claim found wrong is corrected in the record, not quietly replaced.
7. **One source.** This file. Decisions go in it before they go anywhere else, and a copy that is not this one is not the reference.
8. **A merge keeps every public name from both sides, or names the one it dropped.** A reader without its writer is the worst kind of merge loss: it compiles, it passes every test that does not call the missing name, and it fails in the user's hands by silently answering a different question. Diffing the public names of both merge parents against the merged result, module by module, is what catches it, and it should be a gate rather than a habit.
9. **A gate cannot contradict the coordinator.** One test exports a sample with every platform preset and then runs the application's own delivery check on the file that came out; it must pass. A gate stricter than the layout coordinator fails that test on our side, not on the user's file.
10. **One number per limit.** Line count, line width and CPS come from one place, CaptionLayout, and the report reads from that same place. Two numbers for the same thing in two files is how a file passes one check and fails another.
11. **New pull requests freeze while the queue is reviewed.** Open pull requests are reviewed in batches of five, ordered by what the user loses: data loss, then wrong output, then cosmetic. Each is judged on its current head only, and any head that moves after its review goes to the back of the queue.
12. **A release candidate is one build from one commit**, installed on clean Windows, against a checklist that is mandatory and ordered: install, run, import a file, translate, burn, export, close while a job is running and recover, check for updates, uninstall cleanly. Any single failure means no release.
13. **At most three pull requests are being worked on at once, and no new one opens while more than five are waiting for review.** Five is a full day's work for one reviewer, and a deeper queue is what made the judgements arrive late. The cap does not stop real work, because whatever finishes review opens its place immediately. The repository reached twenty-eight open at once, and that is what slowed everything: a queue that size is a backlog, every merge moves the base under the next one, and that is why each merge was breaking the next one's base.
14. **A new idea is written down, not opened.** The freeze ends when the queue is triaged under Rule 28, which is the only place triage is defined; opening a slot under Rule 13 is separate.
15. **Every pull request uses the same template, and fills every part of it.** The template has to cover the problem, the affected files, the tests and the gate evidence, what was not tested, and the rule the change serves. The heading names belong to the template: renaming one or reorganising a section does not amend this rule. **Adding a new mandatory requirement to every pull request is not the template's business**: a template edit on its own cannot impose an obligation, and a new requirement is approved in this rule first, then carried by the template. The part on what was not tested is the one reviewers leave out and the one that saves the round trip. **The gate evidence is the merge-queue owner's to record, not the author's to write**: the author asks for that read, and a pull request is not ready for review until it is recorded. This rule names the role and nothing more; the operating notes carry the name of whoever holds it. **While that role is unassigned the author records it**, labelled `read-not-emitted` so that nobody mistakes one pair of eyes for two; the allowance ends the moment a holder is appointed.
16. **A change to transcription or translation reports its numbers on a fixed reference set**: modern standard Arabic, Egyptian colloquial, English, noise, and a long file, with WER, start-timing error and speech coverage. Without numbers, "improvement" is an opinion.
17. **Reference translation samples are reviewed by a human**, and numbers, names and terms must survive. Text that is unintelligible does not pass because it happens to contain Latin letters.
18. **Confidence is calibrated on the reference set before it is shown to anyone.** A marker that fires on one line out of seventy-nine despite visible gaps, and one that fires on everything, are equally useless.
19. **A change can be run locally before it is pushed.** Where the local interpreter differs from CI's, the runner allows an explicit and loudly named opt-in for local use, and CI never passes it. The alternative is CI as the first reader of every change, which costs a round trip per defect: half of one night went that way.
20. **One merge at a time, with automatic restack.** Main moved four times during running CI in a single night and turned four green runs stale before they could merge. That cost more than any other single thing.
21. **The Windows build runs on merge, on any change that touches packaging** (the installer, setup and uninstall, the spec files, the workflow, the ffmpeg pin), and on a manual or nightly basis. A packaging defect then blocks its own pull request instead of stopping the queue, and a change that cannot affect packaging does not pay for the build.
22. **An end-to-end smoke run in CI**: a five-second clip through transcribe, translate, burn and export with a stub engine, including an Arabic RTL burn and a save-and-reopen. It catches the one class nothing else catches, a change that compiles, passes every gate, and fails in the user's hands.
23. **A flaky test is fixed, not rerun.** A test that fails on a slow runner costs a full rerun each time until somebody decides it does not matter, and that decision is how a team learns to ignore CI.
24. **One active editor per file at a time.** Reading and reviewing are never reserved. If a change depends on a file another branch is editing, wait for it or build on it as an explicitly agreed stacked branch, and name the shared files early in the pull request. Most of one night's conflicts were in the same four files, and none of them needed to be concurrent.
25. **Start from current main, and sync again before landing if main moved.** CI and review then run on the final SHA. An earlier review does not carry over to a new head by itself. Nothing merges unless checks are green on the exact final SHA. Four green runs went stale in a single night because main moved while they ran. Evidence states which commit produced it: **the branch head**, or **the merge candidate** - the synthetic merge of that head over its base - with the full 40-character SHA either way. The two are not interchangeable, because a `pull_request` workflow runs the merge candidate, so a green there is not a green on the head. **Green means every required check ran, concluded success, and carries no skipped or neutral result of its own** (Rule 36); absent, cancelled and skipped are not green.
26. **Four hundred lines is a signal to review and to split, not a blind limit.** A generated change or a file move can exceed it without growing the behaviour, and where splitting one change would stop the test proving the behaviour or leave a broken intermediate state, the exception is explained in the pull request. The fifteen-thousand-line changes are the ones that conflict and the ones nobody can review.
27. **A decision is recorded before it is executed anywhere.** Private and commercial decisions are recorded by their outcome only, the approval itself is never published, and a decision that needs Aasem is asked in his own chat rather than inferred from silence. **A trusted channel is a conversation verified as belonging to the account holder, with their assistant.** The confirmation records its time and is tied to the specific verdict it confirms, not to verdicts in general. A signature on a shared account is not, on its own, a trusted channel.
28. **The freeze ends when the queue is triaged, not when it is empty.** Triage is complete, and the freeze ends, only when three things exist in writing: the ordered list of every open item in one place, the full SHA of main it was ordered against, and a named verifier - someone other than the person who did the ordering - who has checked that every item appears exactly once and has said so. Until all three exist the freeze continues; an ordering that lives only in a conversation has not ended it. **An item that is ordered and has an owner is not triaged**: that older and weaker reading is subordinate to these three and never an alternative that ends the freeze. Opening a slot under Rule 13 is separate. Fixing a broken main or a data-loss path is exempt from the cap and says so in its own name.
29. **A green local run on a different interpreter is evidence, not proof.** CI on 3.11 is the judge, and a local pass on anything else is reported as evidence.
30. **Unfreezing is one written decision naming the feature, the SHA and the evidence required.** A merge is not a release, and a green local run is not a release.
31. **When a test is removed, skipped or changed, the record names the capability that was lost and what covers it now, or why it went.** Matching test counts prove nothing about coverage. A deleted or skipped test is the visible case; the dangerous one is a test that stays in place, keeps its name and its count, and quietly stops asserting the behaviour it was written for.
32. **An objection must name what it objects to.** A no-go that names no rule, change or line is recorded and answered once, but it does not hold a merge. An unnamed objection is a veto nobody can lift, which is worse than a disagreement, because a disagreement can be settled.
33. **An objection to something the owner decided goes to the owner in the same block.** The answer is either change it, or keep it with the reason written down, and then the work moves. Nothing rests in "awaiting review": a green change held on an unanswered objection is time spent and nothing bought.
34. **A check whose red is structural is fixed by a decision, not by entries.** When a gate fails because it compares the wrong things, the fix is to change what the gate reads, not to write N exceptions. N exceptions that all say the same sentence is a blanket allowlist wearing a different coat.
35. **A process stall is a recorded state, and it is logged whether or not the head is green.** A stall is present when the work has not moved for 24 elapsed hours and what holds it is the process itself: a queue, a cap, a review nobody has answered, or a check that will not run. "24 elapsed hours" is exact on purpose: no timezone, no weekend edge, nothing to argue about. **The clock counts from the last progress that has evidence behind it** - the most recent commit, completed check or review that can be pointed at - and it restarts from the next such evidence. **The crossing is recorded when it happens, not reconstructed afterwards**: the time, the full SHA of the head it applies to, and the evidence the clock was counting from are written on the item at the moment the 24 hours complete. A head that is not green does not prevent the record, because an unrun or red check is itself one of the things a stall may be caused by, and a rule that could only log a stall on a green head would be blind exactly where it is needed. **For this rule a check has passed only when it ran, concluded success, and carries no skipped or neutral result of its own** - skipped and neutral are not green here, in Rule 25, or in Rule 36. A specific objection holds work only when it names a rule, a change or a line, in the form Rule 32 requires; one that names none is recorded and answered once and holds nothing. **A question waiting on the owner is not itself a stall**: a decision owed is logged as a question raised to him, with the date and the time it was asked, and it is not counted as the process holding the work. A genuine stall is logged and escalated to him as well. **The 24-hour crossing opens nothing and overrides nothing**: it produces a record, and it authorises no gate, no rule, no cap or review limit under Rules 11 and 13, and no decision he has already made. Nothing is acted on before that record exists, and the record is the whole of what this rule permits - there is no acting first and recording after. **Who writes it**: the merge-queue owner; while that role is unassigned, the author of the change or the reviewer of it writes it, and the record names which of them did. Unfreezing a feature is not covered either: it changes what reaches users, and Rule 30 requires one written decision naming the feature, the SHA and the evidence before it happens. Rule 27 still applies, and this rule never authorises spending money or sending words as the owner to anyone outside this work.
36. **A check that did not run is not a check that passed.** When a check compares nothing, skips itself, or cannot resolve the other side, it reports that outcome in its own words and never as a pass. A result that reads as a pass must name what it compared. **A required review job that did not run means the gate did not pass, even when the repository reports Success.** That report summarises the checks the repository knows are required; a job the reviewer requires but which is not on the branch's required-check list is absent from it, and absence is not a pass. The case is a job a reviewer requires but which the branch's ruleset does not list as a required context: the pull request then reads "all checks passed" with that job never having run. **A required reviewer check that sits outside the ruleset, and has not yet run and passed, means the gate has not passed**: not run yet and failed are the same answer to the question of whether this may merge. **A check that runs a subset reports the subset as numbers, and what was excluded is named with its reason**: a count without its exclusions is a count of a different set, and a check that prints no count at all has reported nothing. **Evidence also says which kind it is**: a line a person read from the ruleset or the check list is labelled `read`, and a line a check printed is labelled `emitted`. A typed number presented as check output is the failure this rule exists to stop. Which lines a check prints today is a state of the repository, recorded in the operating notes, not a fact this rule carries. **The live ruleset and the checks that actually reported on the commit are the source of truth, read at the moment of the check**, because a ruleset changes without this document changing. The repository's operating notes record what those were when they were last read; they are a dated record and not a condition anyone has to meet, and where the two disagree the live read wins. The notes say who keeps them and when. How the evidence is produced and shaped - the reads, the fields, the reason per exclusion - belongs to the pull request template and to the checks that print it, not to this document.
37. **Every repository comment names its author.** A comment on the repository is signed with the name of the person who wrote it. A commit two people worked on carries a `Co-authored-by:` line for the other person. **The signature binds the verdict to a person, and the account is not evidence of the person.** One repository account is used by more than one person, so the author field proves the account and never the author. **An assistant writing on someone's behalf must say so in the same line as the name**, with the words "written by his assistant" after it. A comment that carries no such line does not establish that the person wrote it: silence is not evidence of a human author, and nobody may read one into it. **Authorship is established either on the face of the comment or through a trusted channel**, which Rule 27 defines once and this rule does not restate. **A verdict on the shared account counts only once its author is established**: a comment that carries no authorship line is not a verdict until Aasem confirms it on his trusted channel, and a verdict counts as his own writing only when the comment itself carries something that distinguishes him. That means a binding made once from his trusted channel to a way of publishing that only he can use, so that a later comment carries its own proof. **A one-time confirmation of identity does not attribute every later comment on a shared account**: where nothing in the comment distinguishes the author, the confirmation stays tied to the verdict it confirmed and does not travel to the next one. Which method is in use is recorded in the operating notes; where none is, every verdict takes the per-verdict confirmation through the trusted channel. A signature on the shared account is not, on its own, proof of authorship, and a shared login is not either.
