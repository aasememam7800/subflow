# The eight gate-day classes, and the step that closes each

The authority for the class map behind the gate-day verification work (#184).
When a category is in dispute, it is settled on this file's text, not on a
comment and not on memory.

Transcribed from the comment on #184 dated `2026-12-19T07:41:59Z`, signed
"Mohamed". Nothing here is added to it, and nothing is re-derived from the code
or from another issue. Where the comment does not state a field, the cell says so
rather than being filled in.

The numbering is fixed at 1 to 8. No class is renumbered: not when it closes,
not when it turns out to be uncovered, and not when a new one is proposed.

## How a dispute is settled here

This file is the authority for the class ids, names and coverage limits. A
dispute about a category is settled on this text.

A cell marked "Not stated in the source comment." is not evidence in either
direction: it means the source was silent. A dispute about one of those cells is
a decision, not a reading, and the decision is written into that cell with the
date it was made.

Where this file and a comment on an issue disagree, this file wins, and the
comment is corrected rather than quoted.

## The eight classes

| id | name | what evidence closes it | what it cannot close |
|----|------|-------------------------|----------------------|
| 1 | close/lock/queue and lines lost | Step 3, quit during transcription: item back as Waiting, no auto-start, queue and partial lines survive. Step 4, quit during sync: the close path again, on the sync half. | Not stated in the source comment. |
| 2 | bring-forward and right-click handoff | No step in the protocol. The comment names 2, 4, 5, 6 and 8 as the five classes with no step at all. It also describes one step that "closes it and costs nothing extra": with the app closed, right-click a video and expect the window to open with the file; then with the app open and behind another window, right-click a second video and expect the existing window to come forward with the new file and no dialog about another copy. That is one observation on Aasem's desktop, and the comment opens by calling itself a proposal, not a change to the protocol. | Not stated in the source comment. |
| 3 | surface and first frame and sync | Step 1, first frame before play: the first-frame half only. Step 4, quit during sync: the close path again, on the sync half. | Live burn and line-follows-clock are not covered, and no test for them exists on main either. |
| 4 | layout and RTL | No step in the protocol. The comment names 2, 4, 5, 6 and 8 as the five classes with no step at all. | Not stated in the source comment. |
| 5 | a visible entry per feature | No step in the protocol. The comment names 2, 4, 5, 6 and 8 as the five classes with no step at all. | Not stated in the source comment. |
| 6 | drag and drop | No step in the protocol. The comment names 2, 4, 5, 6 and 8 as the five classes with no step at all. | Not stated in the source comment. |
| 7 | silent errors | Step 2, no-speech result: the no-speech result only. | The other silent-error signals, completeness and confidence, are not exercised. |
| 8 | quality | No step in the protocol. The comment names 2, 4, 5, 6 and 8 as the five classes with no step at all. | Not stated in the source comment. |

The comment does not say, for classes 1, 2, 4, 5, 6 and 8, what part of the class
stays open. Those cells are marked rather than filled.

## The steps against the classes

From the same comment, unchanged. The four desktop steps are steps 1 to 4 of
section 1 of #184; "part 2" is the packaging smoke test in section 2.

| step | closes | how far |
|------|--------|---------|
| 1, first frame before play | class 3 | the first-frame half only. Live burn and line-follows-clock are not covered, and no test for them exists on main either |
| 2, no-speech result | class 7 | the no-speech result only. The other silent-error signals, completeness and confidence, are not exercised |
| 3, quit during transcription | class 1 | the strongest step in the protocol: item back as Waiting, no auto-start, queue and partial lines survive |
| 4, quit during sync | class 1 and class 3 | the close path again, on the sync half. This is the step written as expected to fail |
| part 2, packaging smoke | none of the eight | it runs on the runner, not on a desktop, and it says so itself. It is packaging validation and should not be counted as device evidence |

## What the comment concludes from the table

> So the four desktop steps reach parts of three classes. **Five classes have no
> step at all: 2, 4, 5, 6 and 8.** If gate day is meant to close all eight on
> real Windows, this protocol cannot do it as written.
