# SubFlow: the feature tree

Read against main at `7b2d058` on 18 December 2026. That is the only line in this file that expires. Everything below is a capability, a decision or open work, and none of it is a status readout.

Agreed on 17 December 2026. This file is the single written copy of what was agreed in conversation. It exists so that everyone building or advising works from the same ordering instead of their own.

Source: the tiered list proposed at 02:50 on 17 December, after distributing it to UX, quality and success reviewers, and its confirmation at 03:19 of the agreed shape.

How to read it. This file mixes three kinds of statement and they must not be treated alike. **Confirmed** means the owner or the group agreed it and it is recorded. **Proposed** means someone suggested it and nobody has agreed. **Observation** means someone measured or watched it. Where a line does not say which it is, treat it as proposed rather than confirmed. This is a coordination reference, not a signed agreement, and nothing in it should be quoted as one.

**The constitution is the source for the rules, the ordering and the merged list.** It is `docs/CONSTITUTION.md` in the repository. Where this file used to restate one of its articles, it now points at the article and keeps only what the article does not carry: the decisions taken in conversation, the dated additions, and the work that is open. Two copies of an ordering is how the two drift apart, and the article is the one that gets reviewed.

## The golden five, and the order

Article 1 of the constitution holds the golden five and the list that is deferred rather than dropped; Article 4 holds the order the work is done in; Article 3 holds where each of the five stands. In one line, the five are pipeline health and resume; re-translate without wiping edits; confidence without a number plus a review queue; timing offset with frame preview; engine transparency and first run. The article carries the wording, and where this file used to carry a longer or different version, the article wins.

## 1.1

Article 1's 1.1 list: a visible glossary with term extraction for the user to approve, CPS with preview and undo, multi-target translation, basic ASS templates. Multi-script PDF export is recorded there as open work, added by Aasem at 17:19 on 18 December and described below. Chapters and description are cut, and watch folder is not in 1.1 because it is already merged and frozen.

## Previously unplaced, now placed

- **Platform presets.** The first tiered list put these in golden and the agreed five do not mention them. They are part of vertical output, which is merged and frozen, so they are merged and frozen with it rather than sitting unplaced.
- **Basic ASS templates.** Now in 1.1.

## Open decisions that need Aasem

- **The parity mapping table.** It is keyed to the pre-merge Tk surface, one row per old control, and main is now the one-window shell, so 43 of its rows name capabilities main never had. The gate now reports those rows by name as stale instead of failing on them, and still fails on a capability main has that a branch drops. Whether the table is rewritten for the new shell or removed is Aasem's call, and it is the one decision from 18 December that changes a rule rather than a file.

## Added by Aasem, 18 December 04:30

**A run continues when the window is closed, and a floating indicator shows its progress.** Aasem asked at 04:30 that dropping several files and leaving the app should not lose the work. Article 4 carries the mechanism and its sequencing; the state of its two halves is recorded here because the article is shorter than the record.

**Confirmed:** closing the window during an active job hides it to the tray and the queue keeps running, instead of asking and cancelling. Aasem confirmed this behaviour directly in the app at 04:41. It replaces four existing tests that guard the current cancel-on-close behaviour; those are replaced with tests that prove the queue continues after the close, with a written reason rather than a quiet deletion.

**Proposed and not agreed:** the indicator. A small frameless always-on-top window showing per-file progress, with a click that restores the main window, rather than a Windows toast, because Focus Assist suppresses toasts and they cannot show live progress. Its shape and details are not part of the 04:41 confirmation.

## Added by Aasem, 18 December 17:19

**Multi-script PDF export.** The PDF export draws the whole document in one font, chosen from five candidates on the machine, and refuses with a clear error when that font cannot draw every script in the text. Arabic and English render correctly and that path is tested, including Arabic joining, right-to-left order, preserved source line breaks and vowel-mark positioning. Korean and Japanese do not: none of the five candidates carries CJK glyphs, so a Korean or Japanese subtitle is refused rather than exported as empty boxes. The app already translates into Korean and Japanese, so this is a gap between what it produces and what it can hand over as a document.

The fix is bounded: a PDF can carry more than one font and switch per line, so it needs a bundled CJK face (Noto, open licence) and a per-line font choice. Most subtitle lines are one language, so per-line is enough in practice; a single line mixing Arabic and CJK would need a run-level split.

Aasem added this at 17:19 on 18 December, with the note that it could matter for marketing. It is not one of the golden five. It sits in 1.1, and Article 1 records it as open work rather than as a working export capability.

## What exists now, and what that changed

- **The one-window shell is merged.** One workspace instead of five pages: queue, lines, burn panel and export bar in one window, with the delivery check measuring each file against its own family's profile. It is in main, and Article 5 records it as merged at its own merge commit, kept distinct from a green main and from a release.
- **The work it unblocked is open, not done.** Two decisions in this file waited on the shell landing before anything could start on them: the close-to-tray behaviour and the indicator above, and the drop routing below. The shell has landed; the waiting is over, and what remains is the work itself.
- **The merged and reachable list** is Article 5 of the constitution. It is not repeated here. It records the shell as merged, and it separates each row's status from how fresh its verification is.

## Open work, and what blocks what

None of this is merged. Each line says what it is and what it waits on, and nothing here is a date.

- **The whole-window drop surface.** The whole main window accepts a drop of any supported file, wherever on the window it lands, and routes each file to its own destination; a mixed drop of several kinds is handled in one go, and an unsupported type is refused with its reason. Aasem asked for it on 18 December, in those terms. It absorbs the subtitle-format and glossary routing that was being built separately, so that work does not land twice: vtt and ssa join srt and ass as subtitles that open in the editor; csv, tsv and txt in pairs shape go to the glossary importer; non-pair csv and tsv stay documents; non-pair txt stays refused; tmx is classified as memory and gets a notice naming the Import memory button in the settings glossary section. This is map item 8 in Article 4.
- **A layout that fits 1060x760.** The bottom bar does not fit at that size today; a render review on 18 December found the editor toolbar clipping and the table header disappearing there, with 1366 fine. Work is open to fit it and to add a geometry test so a later change cannot quietly undo it. This is map item 7 in Article 4.
- **The gate on a push to main.** The parity gate compares the previous main with the new one on a push, which is why the merge passed while the table was stale. Work is open to make it run its own comparison on a push and to say when it compared nothing, rather than reporting a pass for measuring nothing.
- **Rules 36 and 37 in the constitution.** Written and open: a check that did not run is not a check that passed, and every repository comment names its author. The third item in that draft - a cap on the open-work queue and a merge on the SHA that passed - went into rules 13 and 25 instead of becoming a rule of its own, so there is no rule 38 and the count here is two.
- **Audio input formats.** mp3, m4a and flac do not yet go end to end through the normal pipeline with a regression test behind them.
- **The PDF text layer.** A PDF's text layer carries glyphs rather than the logical text, so copying out of it does not give text. This is not the multi-script item above: it changes what the text layer holds, not which font draws it.
- **Older open work, none merged:** the merge-symbols gate, TM provenance, the exe plan document, and the Argos default change.

Exact pull requests, heads and commit history live in the repository. This file records capability and decision, not commit history.
