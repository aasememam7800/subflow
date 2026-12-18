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
1. **Pipeline health and resume.** A run that fails or is interrupted can be understood and continued, not restarted from zero.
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
- Chapters and description
- Watch folder

### Paid, optional
- Brand kit and professional templates
- Advanced automation
- Speaker separation and heavy voice processing, only after measurement

### Rejected
- Watermark
- Minute limits
- Cloud as an essential requirement
- Unmeasured languages

### Unplaced: needs a decision
- **Platform presets and basic ASS templates.** Muse's first list put these in golden; the agreed five do not mention them. Neither in nor out, and nobody treats either reading as decided.

---

## Article 2: the standing constraints

These outrank any single feature.

1. **No claim without evidence.** Anything asserted about quality, speed or accuracy carries its measurement, and an unmeasured engine is the same failure as an unmeasured language.
2. **The Egyptian evaluation corpus stays private** and out of the public tree and its history.
3. **Arabic-first is a claim to be earned.** It comes out of the marketing if the accuracy gap is never closed.
4. **A silent installer does not pop a window.** No change that landed for a reason is reversed by a merge.
5. **Nothing is decided by being written down.** Writing it here makes it checkable, not true.

---

## Article 3: where the golden five stand

Measured against the running app, not read from the code.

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
Sequencing: after #58, built on #82's tray, no parallel work.

---

## Article 5: what is merged, and what is not yet

Recorded so nobody re-proposes it, and so nobody reads a merged pull request as a released feature. Three states, and they are not the same: merged on main, in an open pull request, and published in a release. Nothing in this list is in a published release; the shipped build remains 4.0.0. Pull request numbers and history live in the repository, not here.

- Vertical output for TikTok, Reels and Shorts: 1080x1920 with correct SAR, the caption above the reserved band, line breaking measured from real glyph bounds.
- Folder watch: a watched folder feeds the queue, with its own panel.
- Right-click any file in Explorer to send it to SubFlow, including the second-launch handoff. In an open pull request at the time of writing, not yet on main.
- Cue duration capped at 7 seconds in reflow, with an Arabic-aware cut rule. In an open pull request at the time of writing, not yet on main.
- The updater: an automatic check the user can switch off, then a download and an install that each need the user's own action. It verifies size and checksum before running anything and never installs silently.
- Per-project memory: storage in, consumer still being wired.
- Export and delivery: SRT, VTT, ASS, SSA, TXT, Word, PDF, plus the delivery QC check and the translation memory.
- Languages: Arabic and English in the interface, with Turkish, French, Spanish and Russian added.
- The gates: release checks, the capability parity gate, the Windows end-to-end job, and the merge queue.

---

## Article 6: the open contradictions

None of these is decided. They are written down so they can be.

1. **Hy-MT3 against the standing rule.** Golden 5 brings in Hy-MT3. There is limited evidence that its output in the samples tested was in Arabic, which is not evidence that the Arabic is good. What is missing is a quality measurement on Arabic. Either it is measured before golden, or golden 5 reduces to transparency plus a first run on whatever the default engine is.
2. **The confidence chip.** The approved mockup shows confidence as a green, amber and red number band; golden 3 forbids showing an uncalibrated score as a number. One must change. Option A, the tree wins: a plain flag plus a weak-cue list, costing one new screen and a threshold nobody has calibrated yet, and it is the only version where a red mark means something actionable. Option B, the mockup wins: the bands stay, costing nothing to build because the sidecar carries the score, but putting a number on screen that this build has not measured, and a wrong 0.9 is worse than no number because people will trust it.
3. **Chapters and description** are a publishing feature in a tree built for subtitlers. The one item worth cutting rather than scheduling.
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
14. **A new idea is written down, not opened.** Fronts stay frozen until the queue is clear.
15. **Every pull request uses the same template**: the problem, the files, the test that proves it, and what was not tested. That last section is the one reviewers leave out and the one that saves the round trip.
16. **A change to transcription or translation reports its numbers on a fixed reference set**: modern standard Arabic, Egyptian colloquial, English, noise, and a long file, with WER, start-timing error and speech coverage. Without numbers, "improvement" is an opinion.
17. **Reference translation samples are reviewed by a human**, and numbers, names and terms must survive. Text that is unintelligible does not pass because it happens to contain Latin letters.
18. **Confidence is calibrated on the reference set before it is shown to anyone.** A marker that fires on one line out of seventy-nine despite visible gaps, and one that fires on everything, are equally useless.
19. **A change can be run locally before it is pushed.** Where the local interpreter differs from CI's, the runner allows an explicit and loudly named opt-in for local use, and CI never passes it. The alternative is CI as the first reader of every change, which costs a round trip per defect: half of one night went that way.
20. **One merge at a time, with automatic restack.** Main moved four times during running CI in a single night and turned four green runs stale before they could merge. That cost more than any other single thing.
21. **The Windows build runs on merge, on any change that touches packaging** (the installer, setup and uninstall, the spec files, the workflow, the ffmpeg pin), and on a manual or nightly basis. A packaging defect then blocks its own pull request instead of stopping the queue, and a change that cannot affect packaging does not pay for the build.
22. **An end-to-end smoke run in CI**: a five-second clip through transcribe, translate, burn and export with a stub engine, including an Arabic RTL burn and a save-and-reopen. It catches the one class nothing else catches, a change that compiles, passes every gate, and fails in the user's hands.
23. **A flaky test is fixed, not rerun.** A test that fails on a slow runner costs a full rerun each time until somebody decides it does not matter, and that decision is how a team learns to ignore CI.
24. **One active editor per file at a time.** Reading and reviewing are never reserved. If a change depends on a file another branch is editing, wait for it or build on it as an explicitly agreed stacked branch, and name the shared files early in the pull request. Most of one night's conflicts were in the same four files, and none of them needed to be concurrent.
25. **Start from current main, and sync again before landing if main moved.** CI and review then run on the final SHA. An earlier review does not carry over to a new head by itself. Four green runs went stale in a single night because main moved while they ran.
26. **Four hundred lines is a signal to review and to split, not a blind limit.** A generated change or a file move can exceed it without growing the behaviour, and where splitting one change would stop the test proving the behaviour or leave a broken intermediate state, the exception is explained in the pull request. The fifteen-thousand-line changes are the ones that conflict and the ones nobody can review.
