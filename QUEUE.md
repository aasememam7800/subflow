# The queue

This is the ordered list of what is being built, in the order it will be built.
It is the single place the order lives. An item's state here is the truth about
that item, and it is updated in the same pull request that changes the state.

States, and only these: **QUEUED**, **OPEN PR #n (head sha)**, **RED (reason)**,
**MERGED (sha)**, **BLOCKED on what**.

## NOW - the repair queue

1. The version the tree carries is ahead of the last published release, and CI says so when it is not. **MERGED (94778756)**
2. A resumed transcription keeps what the first attempt already transcribed instead of overwriting it with the tail. **MERGED (b9340a47)**
3. The completeness check on a resumed run judges the whole file, not only the tail it resumed from. **QUEUED**
4. The burn uses the font size the panel shows, from one constant. **OPEN PR #499 (e786a6ee)**
5. Exported DOCX, PDF, SSA and VTT carry the person's markup as formatting, never as text. **QUEUED**
6. Blocked or copied lines never reach the exported subtitle: identical, or less than half, does not ship. **QUEUED**
7. Uninstall and upgrade are exercised in CI: silent install, launch, uninstall, then the folder, the registry entry and the shortcuts are gone and the data folder is untouched. **QUEUED**
8. A killed run leaves no `.part` in the output folder and the next output does not take `_2`. **QUEUED**
9. The quality gate fails on numbers: coverage, timing, word error rate and copy count on a locked split. **QUEUED**
10. The light theme is readable wherever text is unreadable today. **QUEUED**
11. The failed-file card, the batch summary card, the clipped two-line entry and the 150% overflow. **QUEUED**
12. Hygiene: the missing-tools repair can be cancelled on close, the FFmpeg download step is not duplicated, and the installer comment is not stale. **QUEUED**
13. main carries the verdict of the head it merged: a merge commit has a `verdict/code` and a `verdict/readiness` result, and the handover goes red when it does not. **QUEUED**

## THEN - the pre-trial features

The trial comes after every item in this section, not after some of them.

14. Undo/redo: reverses an edit or redoes it, across every screen, on one stack. First in this section, because a stack that exists before a feature means that feature gets undo for free; built last, every screen before it gets revisited. **QUEUED**
15. Fix common errors: cleans overlapping lines and separators. Bridge gaps: closes small gaps between lines. One branch, because both walk the lines. The engine takes a named rule set as input, every rule reports what it changed and why per line, and each report goes into the undo stack from the first commit rather than being wired in later. **QUEUED**
16. Shortcuts; merge and split. **QUEUED**
17. Netflix checks: the second named rule set on the same engine, carrying the wider rules that "overlapping lines and separators" does not cover. **QUEUED**
18. Waveform: shows the audio waveform. Shot changes: shows the scene boundaries. The biggest remaining work, not the least important. **QUEUED**
19. Point sync: moves the subtitle against the video, from a point the person picks. **QUEUED**
20. Visual sync: moves the subtitle against the video. Depends on the waveform, so it stays behind it. **QUEUED**

## AFTER THE TRIAL

21. Batch convert. **QUEUED**
22. OCR. **QUEUED**
23. Text to speech. **QUEUED**
24. The wider format list. **QUEUED**

---

A merge that changes an item's state without updating this line is an incomplete
merge, and the reviewer treats it as one.
