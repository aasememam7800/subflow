# Merge-symbol audit, one-workspace branch

The merge-symbol gate (`tools/merge_symbols.py`) asks, for every merge in a
range and every module both parents touched, whether each public name either
parent defined is still there - or whether its absence is written down with a
reason.

## The range is frozen

**Range: `169f82f..6155bc9`, frozen 2026-12-18.**

Main moved four times in one night while this branch's CI was running, and each
move pulled more of main's merges into the range. A range that grows while you
read it can never close, and the count going 144 -> 189 was the range telling us
the design was wrong, not the branch getting worse.

So the range is picked once, written here, and every loss in it is accounted for
exactly once. After this branch merges, the watermark in
`tools/merge_symbols_since.txt` moves to its merge commit and the range stays
small for every PR after it.

## What the frozen range contains

498 loss events, 48 unique names, 15 modules. They fall into three buckets, and
every one of them is in `tools/merge_symbols_allowlist.txt` with its reason.

### Bucket 1 - a real change, named

| module | name | what happened |
|---|---|---|
| `subflow_qt/widgets.py` | `DropZone` | the class went when the shell made the whole window a drop target; `tests/test_drop_routing.py` drives every drop destination, and `tests/test_qt_workspace_drops.py`'s `test_dropping_files_on_the_window_fills_the_queue` asserts a dropped file lands in the queue |
| `memory_io.py` | `ARABIC_RANGE`, `LATIN_TELLS` | both ranges are inline in the detection function now; the behaviour is the same and only the names went |

### Bucket 2 - page-shell deletions, explained

Ten page-test modules were deleted or split when the pages became one workspace.
Each has one entry naming the test that covers the behaviour now:

`test_qt_auto.py`, `test_qt_burn_check.py`, `test_qt_check.py`,
`test_qt_editor.py`, `test_qt_editor_protection.py`, `test_qt_export.py`,
`test_qt_lastrun.py`, `test_qt_music.py`, `test_qt_phase2.py`,
`test_qt_precheck.py`, plus two renames inside files that stayed
(`test_qt.QtUi` -> `WorkspaceTest`, `test_qt_cue_preview.CuePreviewPage` ->
`CuePreviewRules` + `CuePreviewFrames`) and one helper that lost its caller
(`read_simple_srt`).
<!-- not-in-tree: test_qt_auto.py, test_qt_burn_check.py, test_qt_check.py, test_qt_editor.py, test_qt_editor_protection.py, test_qt_export.py, test_qt_lastrun.py, test_qt_music.py, test_qt_phase2.py, test_qt_precheck.py | the ten modules above were deleted when the pages became one workspace; tools/merge_symbols_allowlist.txt carries one entry per module naming what covers the behaviour now -->

### Bucket 3 - a gate artifact, said plainly

`tests/stress_qt.py` was a script run by hand, not a library. Its module-level
variables (`app`, `eng`, `vids`, ...) were locals of a script, and the gate read
them as public names because it cannot tell a script from a library. One entry
covers the module and says so; the file itself went with the page suite.
<!-- not-in-tree: tests/stress_qt.py | tests/stress_qt.py was deleted in the page-suite retirement; the allowlist entry stays because it records why the gate saw those variables as public API -->

## What this audit does not cover

The gate compares names. It cannot see a call to an attribute of a class that no
longer exists: main deleted `DropZone`, and a line still calling it would have
surfaced as an `AttributeError` at runtime rather than as a lost name. That limit
is written in the tool's own docstring as well, because a check that says what it
does not measure is worth more than one that leaves a reader to find the hole.

### Added when main was merged again (c7c21d9)

Main's `test_progress_moves_instead_of_jumping` has no shell counterpart and was
not carried over: it drives the transcribe page's progress bar, and the shell has
no such bar - a run's progress lives on its queue row. The fade test was kept and
pointed at the shell's own widget (the lines header title), because the shell does
animate, and leaving motion untested would be the loss this audit exists to stop.
<!-- not-in-tree: test_progress_moves_instead_of_jumping | test_progress_moves_instead_of_jumping was main's, drove the transcribe page's progress bar, and was not carried over when the page went -->

## A user-facing bug the gate could not see, and how it was found

A user with a stored API key was being told there was no key. Two causes, both
the same shape:

- `engine.engine_blocker` answered "is there a key?" without asking the vault.
  `_ensure_keys` existed, with a docstring saying a "is there a key?" question
  must never be answered "no" without asking the vault first - and nothing
  called it.
- `translate.configure(keys)` cleared the vault state even when it was not given
  one, so the first key load turned "the vault could not be read" into "there is
  no key".

Both are fixed, and `tests/test_key_sources.py` and
`tests/test_engine_reason.py` name them. This belongs in a release note: it is
not a test that went red, it is a wrong answer a user would have acted on.

## The family these belong to

Four times tonight, the same thing: a helper was written, reviewed and merged,
with a docstring that said it must be called, and nothing called it.

- `set_key_state` - the writer for the vault state, dropped in a merge.
- `_ensure_keys` - the loader that answers "is there a key?" honestly, never called.
- the watch panel and its tray entries - built, never placed.
- the burn panel's preset row - built, never placed.

They are one family, not four accidents: **code that was written, reviewed and
merged without anything reaching it**. Every gate we have is blind to it,
because a gate checks what runs, not what was supposed to run. The capability
gate sees a control that exists; the merge-symbol gate sees a name that survived;
the tests see the behaviour someone thought to call. Only two things found them:
reading the call sites, and a question asked in the right words - "is the thing
that was supposed to call this actually calling it?".

### The fifth, and where it was caught

`MainWindow.open_paths` - the Explorer right-click entry point - was resolved
wrong when the shell was merged. The one-workspace version queued every path it
was handed as media and then read two names, `folders` and `files`, that were
never bound in that function. A right-click open on a subtitle therefore queued
the subtitle and started a batch on it, which is what hung two CI shards for
thirteen minutes with no output, and a right-click open on anything else raised
`NameError` on its way to its place.

It never reached users. On main, `TranscribePage.add_paths` filters the paths
against `engine.INPUT_EXTS` and hands the rest to `route_paths`; the branch's
`open_paths` did the queuing itself and lost that filter. Checked against main
(`d285ed1`), not inferred from where the change was made. The sentence for the
release note is "caught before merge", and the bug is in this branch's merge
resolution, not in a shipped build.

How it was found, precisely, because the difference matters for the gate that
should catch the next one. The hang named the file: shard 2 stopped after five
tests of `tests/test_subtitle_format_reimport`, and the sixth calls
`open_paths`. Reading that call is what found the bug. The merge-symbol gate
played a different and also real part: it flagged the deleted
`tests/test_window_drop.py:WindowDropTests` as a loss with nothing said about
it, and writing that reason meant naming the tests that now carry each drop
behaviour - which is the claim the fixed `open_paths` had to be checked against.
It is a gate that produced a lead rather than a verdict, and the first time one
of ours did.
<!-- not-in-tree: tests/test_window_drop.py | this paragraph is about the file before it was deleted; tests/test_window_drop.py went with the page window in 2fa321b -->

The habit this earns: every file and symbol named in an allowlist reason gets
opened before the reason is written. The first version of that reason named
`tests/test_qt_drop.py`, which does not exist. A reason that reads specific and
is wrong is worse than no reason, because it stops the next person looking.
<!-- not-in-tree: tests/test_qt_drop.py | this sentence is the example of the wrong reason, so the name has to stay in it as a name that does not resolve -->

### Ten tests that named a page the shell does not have

Shard 4 named sixteen failures on the merged head. Three were real code, fixed
in the same push: the window's `dropEvent` split the paths into folders and
files and then never handled the files, so a drop filled nothing; `open_paths`
queued a subtitle as media and started a batch on it; and the settings toggle
saved twice where the old page saved once. The other thirteen were tests that
still spoke to the old shell.

What changed in each, and why it is a port rather than a rewrite to match the
code:

- A dropped `.docx`, a plain `.txt` and a glossary used to land on the translate
  page (text mode) or the settings page. The one-workspace shell has neither
  destination yet, so the tests now assert what the shell does say: the file is
  named in the reason and it never enters the queue. The capabilities are parity
  rows, not quietly dropped behaviours.
- A dropped subtitle used to open the editor page; it now opens the lines panel,
  and the test asserts the same two lines in the same order.
- A handed-over video used to be checked against the transcribe page's queue; it
  is now checked against the batch and the engine call count, which is what "it
  started" means in the shell.
- A file the app cannot use used to be refused with a message box; the shell
  refuses in the status bar. The assertion that survived is the one that matters:
  the refusal names the file and nothing starts.
- The start button's disabled tooltip has no shell counterpart, because the shell
  has no start button - starting is an action on the queue. The test keeps the
  two behaviours that still exist: an empty queue does not start, and a file
  lands in the queue.

One helper was also missing rather than wrong: `WorkspaceTest.files` was called
in seven places and defined nowhere, so the helper is restored with the shape
the callers already assumed.

### The status line, and the one test that went

`test_the_status_colour_follows_the_outcome` asserted that the status line's
colour followed the run's outcome. The one-workspace shell has a status strip
with no colour states - the queue rows carry each file's state - so the test had
nothing left to assert. It is gone, its behaviour is a parity row, and the test
beside it (`test_the_status_line_names_the_first_failure_and_its_reason`) was
ported to the window's own `_say_batch_outcome` and still asserts the part that
matters: the line names the first failure and its reason.
<!-- not-in-tree: test_the_status_colour_follows_the_outcome | test_the_status_colour_follows_the_outcome was deleted with the status strip's colour states; the paragraph is its record -->

The baseline drops from 136 to 135 methods in `tests/test_qt.py` for that one
removal, and nothing else in the file changed count.

### One assertion moved from the More menu to the toolbar

`test_switching_the_language_rewrites_the_visible_labels` read the Add label
through `ws.lines.menu_actions["add"]`, which is where Add lived before the
toolbar change. Add is on the bar now (`tool_buttons["add"]`, from
`BAR_ACTIONS`), so the lookup raised `KeyError: 'add'` instead of failing an
assertion - the test was not wrong about the behaviour, it was pointing at the
control that moved. It is the shape rule 31 warns about seen from the other
side: the test stayed in place, kept its name, and stopped proving anything the
moment the code moved under it.

The capability is the same one and the test still carries it, with more than
before: after the switch to English the toolbar's Add button carries the English
label, the button is on the bar, clicking it runs the add action (captured from
`run_editor_action`), and `"add"` is asserted *absent* from the More menu - so
the test proves Add works from its new place and cannot quietly drift back into
the menu. Nothing was lost and nothing moved to another test; `tests/test_qt.py`
stays at 136 methods.

### Two more controls that changed places, named

The same change moved two other controls, and the test that carried them was
renamed, which is exactly the case rule 31 is about: a rename says nothing to a
reader who was not in the change.

- **Save as** was its own toolbar button and still is - it stays on the bar as a
  direct button (`BAR_ACTIONS`, `tool_buttons["saveas"]`) rather than moving into
  the More menu. What the test had to stop asserting is that `timing` sits
  beside it; it now asserts `"saveas"` is on the bar and *not* in the menu.
- **Timing** left the bar for the More menu (`MENU_ACTIONS`,
  `menu_actions["timing"]`). Its job is unchanged - it opens the earlier/later/
  shift moves - and the test asserts the menu action exists, has text and is
  enabled, that `"timing"` is not on the bar, and that `earlier` and `later` are
  in neither place, since they are reached through it.

The controls test is now
`test_save_as_is_on_the_bar_and_timing_lives_in_the_more_menu`, and it keeps the
last two lines it always had: `nudge()` and `shift_all()` still run, so the
moves are proven to work from where they now live rather than only to exist.
The rename itself is recorded in `tools/test_removals.json`, with the reason,
so the loss guard and the reader both see it.
Save as's own behaviour is still covered end to end by
`test_save_as_writes_a_new_file_and_leaves_the_original_alone`, which writes a
file and checks the original is untouched. No capability was dropped and no
assertion moved to another file; `tests/test_editor_rows.py` keeps its 48
methods.

## Why the parity count grows as the port proceeds

The capability gate on this head reports **43 open, 7 allowlisted and 11 rebuilt under a new name** out of 142 capabilities derived from main. The mapping for every one of those 43 is in `docs/parity-mapping.md`, in the tree, one row per old Tk control with the shell control that carries it or the word gap and what it would take. There is one number for this subject and this paragraph uses it.

The table grew while the port proceeded, and that is the honest direction.
Every new row is a destination the shell does not have, found by porting a test
that used to exercise it: the translate page in text mode, the glossary
destination, the start-button reason, the status line's colour. None was found by
reading the code; each was found by a test that had somewhere to go and now has
nowhere.

The distinction that has to stay explicit in every row, because it is the
difference between a debt and a lie: **a capability the shell genuinely lacks is
a row; a test rewritten to match whatever the code now does is a silent loss
wearing a row's clothes.** The rows added tonight are the first kind. A reviewer
seeing 43 open should read it as the port finding the shell's missing
destinations, not as scope creep and not as the port failing.

The closure plan, decided by Aasem on 18 December: **no 42-entry allowlist.**
An entry per old Tk control saying the shell has no widget of that name is a
blanket allowlist with more words - the same true sentence 42 times, which makes
the gate pass and teaches it nothing. What replaces it is a mapping table, one
row per old control, naming the Qt control that carries the same capability now,
or the word "gap" and what it would take. The gate then reads the mapping
instead of comparing widget names across two toolkits, and a row with no Qt
counterpart becomes a capability to build or a scope decision for Aasem - never
a line written to make a number go down. The per-control reasons for parity live
in `tools/capability_parity_allowlist.txt`; the merge-symbol allowlist in
`tools/merge_symbols_allowlist.txt` is a different gate and does not take parity
rows. No row is closed by editing its test.

### The toggle's write count was counted from the wrong zero

`test_toggle_saves_once_and_warns_on_a_real_write_failure` was written against a
stub whose checkbox flipped a flag and called `set_enabled`. With the real
settings page the count moved, and the cause was the test's own arithmetic: it
asserted an absolute `save.call_count == 3` for three toggles, while the run
recorded four. Four for three toggles means one write happened before any
toggle. The test never captured where that write came from, and this document
does not claim to know: what it can say is that counting from zero made the
assertion depend on it.

The test now counts from a captured `before` and asserts the increments exactly:
one save per toggle, three toggles, three saves. The absolute number is gone
because it depended on a write that happened before the test's first toggle,
which is not what the test is about. Where that write comes from is still
unlocated, and the test no longer depends on it either way.
