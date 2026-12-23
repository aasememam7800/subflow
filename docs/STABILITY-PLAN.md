# SubFlow: the stability plan

Written 19 December 2026 at Aasem's instruction of 06:34. No dates and no durations: the order and the gates govern, not the calendar.

## What this document is

The tree already exists. `docs/CONSTITUTION.md` holds it: Article 1 (the feature tree), Article 4 (the map, in order), Article 3 (where the golden five stand), Article 5 (what is merged). `docs/FEATURE-TREE.md` on PR #129 is the same tree in file form, and it is not on main yet.

This document adds only three things: the slicing, the layers of test each slice carries, and the gate that must be green before the next slice starts. Where it disagrees with the constitution, the constitution wins and this file is corrected.

Nothing here is a status readout. Status lives in Article 5 and in the repository.

## The five layers

| layer | what it is | where it runs today | what it can prove | what it cannot |
|---|---|---|---|---|
| L1 unit | pure functions, fixtures, no ffmpeg, no Qt | any machine, `python tools/run_tests.py` | the logic and its edge cases | that the logic is called |
| L2 integration | real ffmpeg, real files, stub engine, 3 to 5 second clips | CI, `windows-latest`, four shards | the pipeline end to end on a real file | anything about a window |
| L3 Qt/UI | real `MainWindow`, `QT_QPA_PLATFORM=offscreen` | CI, `windows-latest`; locally only where PySide6 is installed | widget state, geometry, text, enabled flags | that a window draws, flashes, raises or fits a real screen |
| L4 gates | `check_release.py`, the AST baseline guard, the shard-coverage guard, capability parity, merge-symbols (#100), preview-pane | CI, every push and pull request | that the other layers are not measuring nothing | any user-visible behaviour |
| L5 Windows desktop | install, uninstall, shell menu, single instance, console window, exe version, code signing, real video decode | nowhere automatic. A person, on a real machine | what a user meets | nothing, when it has run |

The honest sentence: **CI runs on Windows with the window offscreen.** It installs the build silently, then runs the installed exe with `--e2e` on a committed Arabic clip. It never opens the window, and it never uninstalls. So Windows is covered as an operating system, not as a desktop.

## The rules for every piece

1. **One piece, one owner.** The next piece is handed to that owner only when the current one is green. Nobody carries two.
2. **Green means all of:** the piece's own tests at every layer that can run here; the full suite green; no baseline count drift without a written reason; and each new guard shown red with the change removed (rule 3).
3. **Every piece carries a "what was not tested" section** (rule 15). A layer that could not run here is named, not skipped.
4. **A Windows-only check that has not run is written as unproven.** It does not block the piece, it blocks the candidate. Phase 4 is where every unproven line has to come back with a result.
5. **Nothing is claimed from a merged PR.** A merge is not a working feature until a test at the layer that matters calls the code.
6. **Green means the test breaks when the behaviour breaks.** Not that the test passes. For every piece: deliberately break the behaviour, watch the test fail, restore it, watch it pass, and record both runs in the PR body. A test that stays green with the guard removed is not coverage and counts against the piece. The evidence is three incidents from one night, not a hypothetical: an `assertTrue(True)` that passed with the guard out, twelve green tests while the real command raised `NameError`, and five tests claiming a case they never touched.
7. **The total test count never goes down after a merge, and no test disappears.** A test was genuinely lost in #137 and nobody noticed until someone went looking. The baseline check is a hard post-merge comparison with the numbers stated in the report, not a drift note, and a lost test is restored as its own small piece.

## Who owns what

Every piece below names exactly one owner. Where a piece needs a second pair of hands, the second name is a sign-off, not a co-owner: the owner is the one who is not finished until it is green.

| owner | owns | is not responsible for |
|---|---|---|
| **the queue agent (Murad / Instinct)** | the push route and the order of the queue, one piece at a time with one owner each; the merge, only after Mohamed's verdict on that exact head and after re-reading head, checks and mergeable state live; the gate check that a piece arrives carrying its red-without-the-fix proof; the report to Aasem; the thread with Serag | writing product code - the task agents do that, one piece at a time; the content or quality of a piece; and any comment under Aasem's login that he has not seen |
| **Mohamed** | the independent review on the exact head: running the tests, proving the guard bites, naming coverage gaps before a merge, a signed verdict on the full SHA, and the post-merge check that no test disappeared and no count dropped without a written reason. **The verdict on a PR head is his alone** - a second verdict on the same head is not extra safety, it is two gates that can disagree with nobody deciding between them | writing the change, and deciding whether a candidate is fit for a real machine - his verdict covers code and tests at a SHA, explicitly not that |
| **Serag** | stability judgment, pipeline coverage and timing, CI, QA, the #29 documentation, the real-Windows desktop checks, and the technical verdict on a candidate after the device check. **He holds the right to object**: if he sees a merge that destabilises, he says so and it stops until it is answered - that is a stability objection, recorded as one, not a code verdict on a head. The desktop checks run **remotely on Aasem's machine**, which Serag can control directly, so he sees the screen rather than reviewing photos of it - at a time Aasem sets, and nothing runs on that machine without Aasem's go | merging, writing UI, and scheduling that machine himself |
| **the measurement agent** | the numbers on the fixed reference set: WER, start-timing error, coverage | what the app does with those numbers |
| **Aasem** | every decision that changes what a user sees or pays, and the final call on anything that goes on his own machine | execution of any piece |

There is no arbiter between the queue agent and Mohamed except Aasem: the queue agent orders the queue, Mohamed rules on the code, and a disagreement between them goes to Aasem rather than to a third gate.

One gap these statements leave open, written here so nobody discovers it mid-phase: **Serag judges the pipeline and the stability, but he does not write that code.** The core and pipeline fixes are written by our agents and judged by him. That is a review relationship, not a co-ownership, and the owner of such a piece is still the agent who wrote it.

A piece is handed out one at a time. The next one goes to the same owner only when the current one is green, so "who is working on what" is always one line per person.

### Pieces with no owner today

| what | why nobody has it | what it costs |
|---|---|---|
| a second Windows machine, 8 GB and no GPU, running 30 minutes | issue #29 asks for two machines; only Serag's exists | the candidate is proven on one machine, and the low-memory path is a claim |
| a long Arabic file with cards between 18 and 20 CPS | nobody has recorded one | the 20 CPS decision has no case that distinguishes it from 18 |
| CER, start bias and coverage from run 50425011187 | not transcribed, and the artifacts expire seven days after the run | the quality claim rests on WER alone |
| the signing certificate and the licence decision | neither exists | release blockers 3, 4 and 5 stay open, and signing stays deferred |
| a behaviour test for the live-lines path | the existing proof is "the feature is missing", not "the behaviour is wrong" | a change to the batching could regress it with every test green |

These five are the honest part of the map. None of them blocks a Phase 1 piece. All five block the candidate.

## Phase 0: close what is in flight

### 0.1 The build that was tested

`v4.0.0` is `b228631`. Main is `634b49c`. Everything below landed after the build he and Serag tested:

- close, lock and recovery: #148 (queue and lines survive closing), #161 (a test's lock is released), #158 (a shard that dies names its file)
- launch: #146 (no console window, first paint after the tool check), #147 (cues appear while transcribing)
- hand-off: #145 (the file is handed over, the window comes forward)
- output and surfaces: #119 (PDF text layer carries logical text), #137 (the selected cue reads in full), #135 (the audio slice folder is removed by its caller)
- tests: #152 (a double for `process_one` accepts the real parameter names)

Ten merges. Everything else that the tree records as merged was already inside `b228631`.

Owners in this phase: the queue agent for the queue, the code agent for the code half of every defect, Serag for everything that has to be watched on a desktop, and Aasem for any wording a user reads.

### 0.2 The queue: 20 open pull requests

Reviewed in the constitution's order, data loss first, then wrong output, then cosmetic. Batches of five (rule 13).

| group | pull requests | what it closes |
|---|---|---|
| close, lock, recovery | #163, #164 | the close completes and releases the lock; one heartbeat per process; the wedged copy stands down |
| wrong or missing output | #155, #153, #144, #151 | video surface and live burn, RTL clipping, large-v3 vocabulary, no-speech state, one stored translation direction |
| unproven on a desktop | #149, #150 | each program owns its shell key; the exe carries its version |
| usability | #157, #143, #142, #141, #140 | reachable entries, Arabic plurals, cue preview header, undo strip, toolbar fits |
| the gates themselves | #138, #128, #100, #156, #121, #129, #81 | one CI run per head, parity compares something, merge-symbols, shard split, audio formats end to end, Rule 36 and the tree in the repo, TM provenance |

Gate for 0.2: no open pull request. Each is merged or closed with a written reason, and the reason names what the user loses if it is dropped.

### 0.3 Serag's nine, by area

| area | state today |
|---|---|
| close hangs, ghost copy, queue and lines lost | queue and lines: merged (#148). The close, the ghost and the lock: open (#163), with the hang itself not reproduced on Windows |
| no persistence | merged (#148), by a session file rather than the project layer |
| window does not come forward, no argv in the log | merged (#145). The raise is not proven: the tests replace the three window calls |
| silent failures (confidence traceback, translation skipped, dropped srt ignored) | partly open. The dropped srt and the translation message are in #163 and #144. The confidence traceback is in no open PR |
| long file: VAD kept 248 of 1420 seconds, progress stuck, confidence 0 against 15 of 158 | open work. #155 covers the surface, not the coverage. This is golden 1 and it is Phase 1 |
| right-click job produced no output | #163 |
| video surface red, no live burn, no line follow | open (#155) |
| layout and RTL: rows overlap, Arabic preview garbled, buttons crowded | open (#140, #141, #142, #143, #155) plus the twelve in #127 |
| discoverability: folder watch, vertical export, update check | open (#157) |

Gate for 0.3: every line above is merged with a proof, or carries a piece number from Phase 1 or 2.

### 0.4 The two that are proven in a test and not on a desktop

- **The right-click raise.** #145 proves the file is handed over on real sockets and that the receiving window is asked to come forward. It replaces `_find_window_for_pid`, `_raise_window` and `_allow_foreground`, so the real window selection and the real raise never run.
- **The white window at open.** #146 proves the tool check runs after the first paint, by mutation. Nobody has watched the window on a desktop.

Both go to Serag as numbered steps in the Phase 4 bundle. Neither is called fixed before then.

## Phase 1: the core, piece by piece

Each piece is one thing a person can call done. Each starts only when the one before it is green.

| # | piece | done means, in behaviour | owner | signs off | tree | layers | gate |
|---|---|---|---|---|---|---|---|
| 1.1 | Intake | Every supported file enters by one door (drop, open, right-click, CLI), is classified, and reaches its own surface. An unsupported file is refused with its reason. | code agent | Mohamed | Art. 4 item 8; folder watch frozen | L1, L2, L3 | every accepted extension has a test that it lands where it says, and every refused one has a test for its reason |
| 1.2 | Preflight and engines | The machine is checked before work starts: ffmpeg, model, disk, memory. Every engine is listed with why it cannot run. A first run runs one sample before Start. | code agent | Mohamed, Aasem on the words | golden 5 | L1, L2, L3 | no engine appears without a reason, no Start without the check |
| 1.3 | Audio | Decode, waveform peaks, music separation, temp folders that are removed. A failed decode names its file and its reason. | code agent | Mohamed | golden 1 | L1, L2 | every audio extension end to end; no temp folder left behind |
| 1.4 | Transcription | Model loads or says why not. VAD, language, segments, cues that appear while it runs, no invented lines on silence. | code agent | Mohamed, measurement agent on the numbers | golden 1 | L1, L2 | the no-speech and the corrupt-file paths are red without the fix; a long file reports its own coverage |
| 1.5 | Segmentation and reflow | Word boundaries, the 7 second cap, CPS 20, line width and bidi come from one place. Silent coverage loss is a failure. | code agent | Mohamed | golden 1, 1.1 CPS | L1, L2 | one number per limit (rule 10); a file that loses speech fails |
| 1.6 | Translation | One direction, the preset. Engine routing by pair, with the engine named in the output. Re-translate keeps hand edits. TM and glossary agree with the export. | code agent | Mohamed | golden 2, 1.1 | L1, L2, L3 | a hand-edited line survives re-translate, proven by mutation |
| 1.7 | Editing and timing | Locks, undo, split, merge, find, and an offset that shows the frame it lands on plus the protected-line count. | code agent | Mohamed | golden 3, 4 | L1, L2, L3 | the frame at the shifted time is asserted, not the shift alone |
| 1.8 | Burn and render | ASS writer, ffmpeg burn, RTL shaping, vertical output. The burned file plays what the preview showed. | code agent | Mohamed, Serag on a desktop | golden 4; vertical frozen | L1, L2 | burn on a real clip in CI; the preset delivery gate passes on our own output (rule 9) |
| 1.9 | Export and delivery | Every format, one naming rule, a delivery check that measures each file against its own family, and a PDF that refuses a script it cannot draw. | code agent | Mohamed | 1.1 multi-script | L1, L2 | the app's own check passes every shape the writer produces (issues #107, #108) |
| 1.10 | Session and recovery | One copy runs. The lock is released on every exit path. The queue and the lines survive a close, a crash and a reopen. A wedged copy cannot lock the user out. | code agent | Mohamed, Serag on a desktop | golden 1 resume; Art. 4 items 1 and 2 | L1, L2, L3 | close during a job, kill the process, reopen: all three restore |
| 1.11 | Memory and project | The project store, per-project memory and TM provenance answer one question each, and the export agrees with them. | code agent | Mohamed | 1.1 | L1, L2 | a round trip that changes nothing, and one that changes a pair, both asserted |
| 1.12 | Updates and packaging | The updater, the version stamp, both specs, both installers, the shell entry, and an uninstall that leaves nothing behind. | code agent | Mohamed, Serag on install and uninstall | Art. 5 updater; release blockers 3, 4, 5 | L1, L4, L5 | the installed exe reports its version; uninstall leaves no key, file or shortcut |

## Phase 2: the shell on a green core

| # | piece | done means | owner | signs off | layers | gate |
|---|---|---|---|---|---|---|
| 2.1 | Window and layout | One workspace fits 1060x760 with the burn panel open and closed, in both languages, and a geometry guard keeps it. | code agent | Mohamed, Serag on a desktop | L3 | measured at three sizes, both languages |
| 2.2 | Queue and status | A row says which stage it is on, one stage rendering, filters that appear, counts that agree with the lines. | code agent | Mohamed | L1, L3 | every count has one source |
| 2.3 | Lines and editor | The selected cue reads in full, rows end on a boundary, the list stays in its panel, the toolbar fits. | code agent | Mohamed | L3 | geometry asserted, not eyeballed |
| 2.4 | Burn panel and export bar | The preview is the burn, one primary action, the empty state does not lie. | code agent | Mohamed, Serag on a desktop | L3 | a rendered frame compared with the burn |
| 2.5 | Settings and first run | Every setting reachable, the model and language visible where a user looks, the first run on one path. | code agent | Mohamed, Aasem on the words | L1, L3 | the shipped defaults are the tested defaults (issue #132) |
| 2.6 | Language and RTL | Every string in both languages, four Arabic plural forms, mirroring, no clipped label. | code agent | Mohamed, Aasem on the words | L1, L3 | a screenshot per page in both languages |
| 2.7 | Reasons and errors | Every disabled control says why in text, every failure names its cause and the way out. | code agent | Mohamed, Aasem on the words | L1, L3 | no tooltip-only reason; no silent skip |

## Phase 3: the review, part by part

Each of the 19 pieces gets one pass, in the order above. For a piece: read the code against the claim the tree makes, list every detail, and give each detail a test at the layer that can hold it. A detail that cannot be tested here gets a written substitute and a line in the Phase 4 bundle. Any detail that is not green reopens its piece, and the phase does not move on.

Gate for Phase 3: every line of Article 1 and every item of Article 4 has a test or a written substitute. The count of substitutes is the honest measure of what is still unproven.

## Phase 4: one candidate on a real machine

1. One build from one commit, installed on clean Windows, against the checklist in Article 7 rule 12: install, run, import, translate, burn, export, close during a job and recover, check for updates, uninstall.
2. The Windows bundle: every "unproven" line from Phases 1 to 3, numbered, with the step that proves it, run by Serag and answered on the issue.
3. The quality measurement on the fixed reference set: modern standard Arabic, Egyptian, English, noise, a long file, with WER, start-timing error and coverage (rule 16). The CI run already has MSA and Egyptian numbers at three sizes; CER, start bias and coverage from that run were not transcribed and the artifacts expire.
4. Signing, licence and notices last, and only on a build that works. Aasem deferred signing until then.

Gate: every line green, on one build, from one commit. Any single failure means no candidate.

## What "every detail green with no exceptions" needs that we do not have today

Five of these have no owner and are named with their cost in the ownership table above. The rest have an owner and no machine.

- **A Windows desktop we can drive.** CI builds, installs and runs the pipeline on Windows, offscreen. Nothing opens a window there, so no drawing, raising, flashing, tray or focus behaviour is proven by CI.
- **A second machine.** The install and uninstall check is one person on one machine today. Issue #29 asks for two machines, one of them 8 GB with no GPU, running 30 minutes.
- **A behaviour layer for live paths.** Several proofs are "the feature is not there without the patch" rather than "the behaviour is wrong". Live lines is the known one.
- **A long Arabic file with cards between 18 and 20 CPS.** Without it the 20 CPS decision has no case that distinguishes it.
- **The rest of the reference numbers.** CER, start bias and coverage were not transcribed from run 50425011187, and its artifacts expire seven days after the run.
- **A signing certificate and the licence decision.** Neither exists yet, and signing is deferred by Aasem's instruction until there is a build that works.

## What stands in for the checks that cannot run here

| cannot run here | stands in as | what it does not prove |
|---|---|---|
| a real window on a desktop | offscreen Qt in CI, geometry asserted | that it draws, raises, or fits a real screen |
| install and uninstall | a silent install plus the installed exe's pipeline in CI | the installer's UI, the uninstall, SmartScreen |
| the shell menu key | readback tests on the registry calls | that Explorer shows one entry |
| no console window | an AST guard over every subprocess call site | that no console appears at launch |
| the exe version | the workflow reads VERSIONINFO back | nothing further, this one is provable in CI |
| real video decode | a committed clip through ffmpeg in CI | a GPU, a codec, a long file |
| code signing | nothing | anything |

## Open questions for the owner

1. The parity mapping table is keyed to the old Tk surface and 43 rows name capabilities main never had. Rewrite it for the new shell, or remove it. This changes a rule, not a file.
2. The Qt shell entry label reads "Extract with SubFlow 4" so the two entries can be told apart (#149). That is a product decision.
3. Folder watch and vertical output are merged and frozen, and neither has a visible entry. Frozen means hidden, so the plan keeps them out of the window and out of the README until an unfreeze decision names the SHA and the evidence.
