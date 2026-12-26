# The queue

This is the ordered list of what is being built, in the order it will be built.
It is the single place the order lives.

An item's state is not typed by hand. Each line carries the pull request number
it is on, and `tools/queue_state.py` reads the file, asks GitHub about that pull
request, and writes the state word: **QUEUED** when the line has no number,
**OPEN PR #n**, **MERGED #n** or **CLOSED #n** when it has one. Nobody types
OPEN or MERGED, so the file cannot drift from the pull request in either
direction.

**An item that has to point at another item points at its words, not its number.** A number breaks every time the list is renumbered, and this file has already had a line point at the wrong item once, which is worse than pointing at nothing: a reader follows it and lands somewhere that says the opposite.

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
6. Exported DOCX, PDF, SSA and VTT carry the person's markup as formatting, never as text. #519 **MERGED #519**
7. Blocked or copied lines never reach the exported subtitle: identical, or less than half, does not ship. #518 **MERGED #518**
8. The markup follow-up: a tag with no close is decided rather than half-written, a line that is only tags is decided rather than shipped empty, and the PDF is asserted through a written file's text layer instead of a helper's return value. The decision taken: an unmatched tag is text in every format - VTT escapes it so its cues stay balanced, SSA writes it `<{}i>` so libass cannot read it as markup, DOCX escapes it, and PDF never had a tag to print; a line of tags only stays the text the person wrote, because an empty cue in every format looks like a file that was tidied. #521 **MERGED #521**
9. SSA closes what it opens: a plain segment between two styled runs carries the reset, because ASS keeps the last state until something closes it, and today `<i>a</i> plain <i>b</i>` renders `plain` italic. The guarantee itself was failing rather than a gap in coverage - the test asserted the styled runs were present and never that the plain segment between them was plain. The test now asserts the reset on the plain segment and at the end of the line. #522 **MERGED #522**
10. A marked span that crosses a line break keeps its markup in VTT and DOCX: both print the tag as text on the second line, because each writer works line by line while the parser works cue by cue. SSA already carries the span and closes it at the break, so what is left is the same reading for the other two, and a written file read back for a span that starts on one line and ends on the next. #524 **OPEN PR #524**
11. The product says Sardoon, سَردون, everywhere a person sees it: the Tk surface, the Qt surface, the installer display names, the tray, the dialogs, and both languages. The identity set does not move: the exe and installer file names, the AppId, the data folder, the uninstall keys, the mutex, the `.subflow` extension, and the repository name. The product name becomes one constant and no module in the surface writes it as a literal, with the census shape the font size work used: the title and the installer display names read the constant, and a test fails when a module writes the name as a string, so a partial rename cannot pass. Aasem's words on why this is next rather than waiting for the trial: the shortcut observation the old order was waiting for does not need the trial, only an older install, and he has one on his machine - installing Sardoon over it gives the same observation without the trial first. **QUEUED**
12. The burn and the export read the person's markup through one function, and both call it. Today the burn hands the tags to libass and the export interprets them itself, so the two readings can drift apart exactly as the preview and the burn did over the font size. **QUEUED**
13. Uninstall and upgrade are exercised in CI: silent install, launch, uninstall, then the folder, the registry entry and the shortcuts are gone and the data folder is untouched. **QUEUED**
14. A killed run leaves no `.part` in the output folder and the next output does not take `_2`. **QUEUED**
15. The quality gate fails on numbers: coverage, timing, word error rate and copy count on a locked split. **QUEUED**
16. The light theme is readable wherever text is unreadable today. **QUEUED**
17. The failed-file card, the batch summary card, the clipped two-line entry and the 150% overflow. **QUEUED**
18. Hygiene: the missing-tools repair can be cancelled on close, the FFmpeg download step is not duplicated, and the installer comment is not stale. **QUEUED**
19. main carries the verdict of the head it merged: a merge commit has a `verdict/code` and a `verdict/readiness` result, and the handover goes red when it does not. Proved already, with the refusal quoted rather than described: GitHub refuses a merge while the two checks are red (pull request 507, HTTP 405, "11 of 20 required status checks have not succeeded: 2 expected and 2 failing"), and cancelling a decision then re-running it stays red on a head with no records. The merge now runs its own verdict workflow: run 51876460252 on 993cbd32 went green, and the merge commit carries both layers, each printing "carried from the merged head". Two things were open, and one was worse than it looked: a cancelled decision writes a red that reads like a real one, and a comment on a merged pull request wrote a skipped `verdict/code` and `verdict/readiness` onto main's tip beside the real rows, so one commit carried two producers of one name and a reader that took the newest row took the one that judged nothing. The reader now ignores rows that never completed and rows that are skipped. Still open: the carrier writes the verdict as a commit status rather than a red, and a cancelled decision stops writing anything. #510 **MERGED #510**

**Deferred, both cleanup rather than leaks.** Two gate changes are held by the
rule that the queue runs the repair list and nothing else. Neither is a leak:
#512 already made the reader ignore skipped rows, so a merge cannot read "nothing
was judged" while a judgement exists. They go back on when the repair list is
further along, in this order.

- D1. The merge workflow publishes `merge-verdict/code` and `merge-verdict/readiness`, so a merge context says what it is; the new names become required on main only after a merge commit has produced them. Deferred: a name that says what it is does not stop a merge that has no verdict, so it is visibility rather than protection, and visibility is not the repair list.
- D2. The comment path moves out of the gate so a comment writes no verdict row under any name, which is what put a skipped `verdict/code` beside a real one on main's tip. Branch `gate/the-comment-path-is-not-a-producer`, pull request 516, built and green except its readiness record. Deferred: with #512 in place the reader ignores the skipped rows, so the double row is untidy rather than unsafe.

**The design rule behind every item in this section.** Aasem's words: always give the person variety and freedom of choice, and never make them feel constrained, in the interface or in using the program's tools. What that means to build to: offer choices generously, and never impose a default without showing it and making it changeable. The burn style offers family, size, weight, colour, outline, shadow, alignment and margins as things a person sets, not only as presets, and the default is visible and changeable. The export lets them choose the format and what goes into it. The translation language is independent of the interface language. Batch is the same surface for one file or ten, not two different modes. And the boundary, because the two rules can look like they fight: freedom in what the person chooses, not in what the program does silently. One constant for the font size, failing closed on a missing verdict, no silent font fallback - those are not restrictions on the person, they are what makes their choice come out the way they saw it. Nobody should read "freedom" here as licence to add a silent default.

## THEN - the pre-trial features

20. Direction in the export: what the person's text must look like in each of the four formats, for Arabic and for a mixed Arabic-Latin line, and the test that proves it is a written file read back rather than a helper's return value. SSA adds RTL marks and is covered; VTT leaves direction to the player, so a cue needs a direction setting or the player guesses; DOCX never sets the RTL property on the run, which is very likely the same root as the left-aligned Arabic DOCX in the audit; PDF has one font face and no shaping, so Arabic may not be shaped at all. One item, because these are three symptoms of one thing and fixing them one at a time produces three partial fixes. The language work is not finished until this is right: when the languages item lands, nine languages translate and four are in the interface, and a product that translates Arabic correctly and then exports it left-aligned has not done the language work. The Chinese interface is the second case this work is tested against, not only Arabic: a Simplified Chinese interface with Arabic direction handling is exactly the combination nobody will test by accident, so the direction test names both scripts. **QUEUED**
21. Today the interface is Arabic and English, and translation is seven languages in the engine's own table - Arabic, English, French, German, Turkish, Korean, Japanese - though the picker offers four of them, Arabic, English, Korean and Japanese. This item adds Spanish and Chinese to both, which takes translation to nine and the interface to four: Arabic, English, Spanish and Chinese. Spanish and Chinese are in the interface because they are among the most widely spoken languages in the world, and the line names them for that reason: a line that says "four" gets re-derived by the next reader, and the next reader picks French. The other five interface languages - French, German, Turkish, Korean and Japanese - come after the stable release. The Chinese is Simplified in both lists and is written `zh-Hans`, never a bare `zh`, so the interface locale and the translation target cannot end up as two spellings of one language. The tables that key on the recognizer's own `zh` (`qc.MODEL_FOR_LANGUAGE`, `tm` and `translation_qa`) keep the engine's code, because those are keys into what the engine emits; `zh-Hans` is what the product writes to a person, and the one place the two meet is a mapping written down rather than a rename. The picker and the engine already disagree, and that is the constraint Aasem asked to remove in its exact form: the engine translates seven and the picker offers four, so French, German and Turkish work and are simply not shown. The person is not limited because the capability is missing but because nobody offered it. This item offers what the engine actually supports, and where the picker deliberately offers less the reason is visible to the person rather than silent, because a hidden capability and a missing capability look identical from outside and only one of them is honest. The three lists - the interface languages, the translation languages and the languages the installer offers - are checked against each other here rather than left to drift: the installer offers Arabic and English today, the same two as the interface, and any difference that remains between the three has to say why it exists. The languages come after the repairs and before the trial build, so they are pre-candidate and the candidate is not cut until they land. This line and the direction item close together or not at all: neither is done while the other is open, because a product that translates nine languages and exports Arabic left-aligned has not done the language work. **QUEUED**
22. Undo/redo: reverses an edit or redoes it, across every screen, on one stack. First in this section, because a stack that exists before a feature means that feature gets undo for free; built last, every screen before it gets revisited. **QUEUED**
23. Burn style before burning: the font, its style, and where it sits. Every property is offered on its own - family, size, weight, colour, outline, shadow, alignment and margins - and not only as presets, with the default visible and changeable. The preview, the panel and the burn read one style object, so a property added later cannot be read from a second literal. Fonts are the ones actually installed plus the ones shipped with the program, and a font that is not present says so instead of silently falling back to another, because that is the case that produces a file that looks right on one machine and wrong on another. Position is the nine alignments plus margins; dragging on the preview comes after if he wants it, and per-line overrides stay an exception rather than the base model. **QUEUED**
24. Fix common errors: cleans overlapping lines and separators. Bridge gaps: closes small gaps between lines. One branch, because both walk the lines. The engine takes a named rule set as input, every rule reports what it changed and why per line, and each report goes into the undo stack from the first commit rather than being wired in later. **QUEUED**
25. Shortcuts; merge and split. **QUEUED**
26. Netflix checks: the second named rule set on the same engine, carrying the wider rules that "overlapping lines and separators" does not cover. **QUEUED**
27. Waveform: shows the audio waveform. Shot changes: shows the scene boundaries. The biggest remaining work, not the least important. **QUEUED**
28. Point sync: moves the subtitle against the video, from a point the person picks. **QUEUED**
29. Visual sync: moves the subtitle against the video. Depends on the waveform, so it stays behind it. **QUEUED**
The trial comes after every item in this section, not after some of them.

30. The export lets the person choose the format and what goes into it, rather than exporting what the program decides. **QUEUED**
31. The translation language is chosen independently of the interface language: the language the person reads the program in and the language they translate into are two choices, not one. **QUEUED**

## The trial checklist

Aasem runs every test that needs a real machine himself, at the trial build. So no item waits for a Windows observation before it can be built: each item is built so that the observation is one short list he runs once, not a series of questions over days.

1. Clean install on Windows 10 and 11, on an account without admin.
2. Upgrade over the version he has now, and settings and models survive.
3. Uninstall, then install again, and confirm the old shortcuts were removed rather than left beside the new ones.
4. Kill from Task Manager during extraction and during burn, and confirm no ffmpeg is left behind.
5. One hour of video with a real model: transcribe, translate, burn Arabic.
6. The measurement: three to five varied clips, the correct text written by hand, and the threshold fixed before he sees the result.
7. Does the app the installer opens say Sardoon, or still the old name?

Two rules follow for the items with a Windows half, the uninstall in CI and the `.part` cleanup among them: the record of such a change says exactly which half CI proved and which half waits for this list, and nothing is marked closed on the strength of the CI half alone.

## AFTER THE TRIAL

32. Batch convert: one surface for one file or ten, not two different modes. **QUEUED**
33. OCR. **QUEUED**
34. Text to speech. **QUEUED**
35. The wider format list. **QUEUED**
36. The repository stops being called `subflow`. It waits until here rather than sitting in NOW because it breaks paths rather than text: a renamed repository breaks every clone URL, the paths written inside the workflows, and the gate's own references, and GitHub redirects the URL but not a path written in a file. The sweep is every written path - workflows, scripts, docs and the gate - plus a check that a clone of the old URL still lands. The reason it is on the list at all: the URL is public, so `subflow` in the link is a dead name the moment anyone outside sees the product. It is not closed because the redirect exists; it is closed when the written paths have been found and changed and something fails if a new one appears. Aasem's GitHub account does not move with it, because it is his personal account rather than a product name. **QUEUED**
