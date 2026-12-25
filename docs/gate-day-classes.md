# The eight gate-day classes, and the step that closes each

The readable record of the class map behind the gate-day verification work
(#184), so the count can be checked against a file instead of argued from a
thread.

The table is transcribed from the comment on #184 dated
`2026-12-19T07:41:59Z`, signed "Mohamed", and it calls itself a proposal.
Three comments after it changed parts of it, and those changes are recorded in
the cells with their dates and the comment that made them:

- `14:46:26Z` (comment 7869055648): the class-2 right-click step is adopted,
  and steps 5-8 for layout/RTL, visible entries, drag-and-drop and quality are
  adopted as written.
- `14:49:06Z` (comment 7869093250): class 8 cannot close on gate day as written.
- `15:55:30Z` (comment 7870070687): the count "classes 2, 4, 5, 6 and 8 have no
  step" is withdrawn as unsourced; missing steps are 4, 5, 6 and 8, with class 2
  treated as covered. Class 8's judgement half stays open.

Nothing here is re-derived from the code or from another issue. Where neither
the proposal nor a later comment states a field, the cell says so rather than
being filled in.

The numbering is fixed at 1 to 8. No class is renumbered: not when it closes,
not when it turns out to be uncovered, and not when a new one is proposed.

## How a dispute is settled here

This file records what the thread settled, with the date and the comment for
each change, so a dispute can be settled by reading rather than by re-reading a
thread.

A cell marked "Not stated in the source comment." is not evidence in either
direction: it means the source was silent. A dispute about one of those cells is
a decision, not a reading, and the decision is written into that cell with the
date it was made.

This file does not claim precedence over the issue thread. Whether a later
comment can change a class is Aasem's decision; when he makes one, it is written
into the cell with its date, the way the three changes above were.

## The eight classes

| id | name | what evidence closes it | what it cannot close |
|----|------|-------------------------|----------------------|
| 1 | close/lock/queue and lines lost | Step 3, quit during transcription: item back as Waiting, no auto-start, queue and partial lines survive. Step 4, quit during sync: the close path again, on the sync half. | Not stated in the source comment. |
| 2 | bring-forward and right-click handoff | Covered by the right-click step, adopted at `14:46:26Z` (comment 7869055648): with the app closed, right-click a video and expect the window to open with the file; then with the app open and behind another window, right-click a second video and expect the existing window to come forward with the new file and no dialog about another copy. The proposal's count "2, 4, 5, 6 and 8 have no step" was withdrawn at `15:55:30Z` (comment 7870070687): missing steps are 4, 5, 6 and 8, with class 2 treated as covered. | Not stated in the source comment. |
| 3 | surface and first frame and sync | Step 1, first frame before play: the first-frame half only. Step 4, quit during sync: the close path again, on the sync half. | Live burn and line-follows-clock are not covered, and no test for them exists on main either. |
| 4 | layout and RTL | No step in the protocol. Missing steps are 4, 5, 6 and 8 (`15:55:30Z`, comment 7870070687); the earlier count that included class 2 was withdrawn. | Not stated in the source comment. |
| 5 | a visible entry per feature | No step in the protocol. Missing steps are 4, 5, 6 and 8 (`15:55:30Z`, comment 7870070687); the earlier count that included class 2 was withdrawn. | Not stated in the source comment. |
| 6 | drag and drop | No step in the protocol. Missing steps are 4, 5, 6 and 8 (`15:55:30Z`, comment 7870070687); the earlier count that included class 2 was withdrawn. | Not stated in the source comment. |
| 7 | silent errors | Step 2, no-speech result: the no-speech result only. | The other silent-error signals, completeness and confidence, are not exercised. |
| 8 | quality | No step in the protocol. Missing steps are 4, 5, 6 and 8 (`15:55:30Z`, comment 7870070687); the earlier count that included class 2 was withdrawn. | Only the on-the-spot part of step 8 can close. The judgement half - Japanese output quality, the 0 dB noise, the 139.55-second line - and the two missing non-personal fixtures stay open, and gate day records class 8 as **not covered** (`14:49:06Z` comment 7869093250, confirmed `15:55:30Z` comment 7870070687). |

The proposal does not say, for classes 1, 2, 4, 5 and 6, what part of the class
stays open, and no later comment states it either. Those cells are marked rather
than filled. Class 8's limit was stated later and is recorded above.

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

That count was withdrawn at `15:55:30Z` (comment 7870070687): missing steps are
4, 5, 6 and 8, with class 2 treated as covered by the adopted right-click step.
