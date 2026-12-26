# The queue

This is the ordered list of what is being built, in the order it will be built.
It is the single place the order lives.

An item's state is not typed by hand. Each line carries the pull request number
it is on, and `tools/queue_state.py` reads the file, asks GitHub about that pull
request, and writes the state word: **QUEUED** when the line has no number,
**OPEN PR #n**, **MERGED #n** or **CLOSED #n** when it has one. Nobody types
OPEN or MERGED, so the file cannot drift from the pull request in either
direction.

**RED (reason)** is the one state still written by hand, because a failure
reason is not in a pull request's state. It is written once, against the item,
and it is not a state that changes with every merge. The script leaves a red
line alone.

## NOW - the repair queue

1. The version the tree carries is ahead of the last published release, and CI says so when it is not. #497 **MERGED #497**
2. A resumed transcription keeps what the first attempt already transcribed instead of overwriting it with the tail. #498 **MERGED #498**
3. The completeness check on a resumed run judges the whole file, not only the tail it resumed from. #511 **MERGED #511**
4. The burn uses the font size the panel shows, from one constant. #499 **MERGED #499**
5. The preview draws the size the burn uses, and the census covers the files that draw it. #506 **MERGED #506**
6. Exported DOCX, PDF, SSA and VTT carry the person's markup as formatting, never as text. **QUEUED**
7. Blocked or copied lines never reach the exported subtitle: identical, or less than half, does not ship. **QUEUED**
8. Uninstall and upgrade are exercised in CI: silent install, launch, uninstall, then the folder, the registry entry and the shortcuts are gone and the data folder is untouched. **QUEUED**
9. A killed run leaves no `.part` in the output folder and the next output does not take `_2`. **QUEUED**
10. The quality gate fails on numbers: coverage, timing, word error rate and copy count on a locked split. **QUEUED**
11. The light theme is readable wherever text is unreadable today. **QUEUED**
12. The failed-file card, the batch summary card, the clipped two-line entry and the 150% overflow. **QUEUED**
13. Hygiene: the missing-tools repair can be cancelled on close, the FFmpeg download step is not duplicated, and the installer comment is not stale. **QUEUED**
14. main carries the verdict of the head it merged: a merge commit has a `verdict/code` and a `verdict/readiness` result, and the handover goes red when it does not. Proved already, with the refusal quoted rather than described: GitHub refuses a merge while the two checks are red (pull request 507, HTTP 405, "11 of 20 required status checks have not succeeded: 2 expected and 2 failing"), and cancelling a decision then re-running it stays red on a head with no records. The merge now runs its own verdict workflow: run 51876460252 on 993cbd32 went green, and the merge commit carries both layers, each printing "carried from the merged head". Two things were open, and one was worse than it looked: a cancelled decision writes a red that reads like a real one, and a comment on a merged pull request wrote a skipped `verdict/code` and `verdict/readiness` onto main's tip beside the real rows, so one commit carried two producers of one name and a reader that took the newest row took the one that judged nothing. The reader now ignores rows that never completed and rows that are skipped. Still open: the carrier writes the verdict as a commit status rather than a red, and a cancelled decision stops writing anything. #510 **MERGED #510**

**Deferred, both cleanup rather than leaks.** Two gate changes are held by the
rule that the queue runs the repair list and nothing else. Neither is a leak:
#512 already made the reader ignore skipped rows, so a merge cannot read "nothing
was judged" while a judgement exists. They go back on when the repair list is
further along, in this order.

- D1. The merge workflow publishes `merge-verdict/code` and `merge-verdict/readiness`, so a merge context says what it is; the new names become required on main only after a merge commit has produced them. Deferred: a name that says what it is does not stop a merge that has no verdict, so it is visibility rather than protection, and visibility is not the repair list.
- D2. The comment path moves out of the gate so a comment writes no verdict row under any name, which is what put a skipped `verdict/code` beside a real one on main's tip. Branch `gate/the-comment-path-is-not-a-producer`, pull request 516, built and green except its readiness record. Deferred: with #512 in place the reader ignores the skipped rows, so the double row is untidy rather than unsafe.

## THEN - the pre-trial features

The trial comes after every item in this section, not after some of them.

15. Undo/redo: reverses an edit or redoes it, across every screen, on one stack. First in this section, because a stack that exists before a feature means that feature gets undo for free; built last, every screen before it gets revisited. **QUEUED**
16. Burn style before burning: the font, its style, and where it sits. The preview, the panel and the burn read one style object, so a property added later cannot be read from a second literal. Fonts are the ones actually installed plus the ones shipped with the program, and a font that is not present says so instead of silently falling back to another, because that is the case that produces a file that looks right on one machine and wrong on another. Position is the nine alignments plus margins; dragging on the preview comes after if he wants it, and per-line overrides stay an exception rather than the base model. **QUEUED**
17. Fix common errors: cleans overlapping lines and separators. Bridge gaps: closes small gaps between lines. One branch, because both walk the lines. The engine takes a named rule set as input, every rule reports what it changed and why per line, and each report goes into the undo stack from the first commit rather than being wired in later. **QUEUED**
18. Shortcuts; merge and split. **QUEUED**
19. Netflix checks: the second named rule set on the same engine, carrying the wider rules that "overlapping lines and separators" does not cover. **QUEUED**
20. Waveform: shows the audio waveform. Shot changes: shows the scene boundaries. The biggest remaining work, not the least important. **QUEUED**
21. Point sync: moves the subtitle against the video, from a point the person picks. **QUEUED**
22. Visual sync: moves the subtitle against the video. Depends on the waveform, so it stays behind it. **QUEUED**

## AFTER THE TRIAL

23. Batch convert. **QUEUED**
24. OCR. **QUEUED**
25. Text to speech. **QUEUED**
26. The wider format list. **QUEUED**
