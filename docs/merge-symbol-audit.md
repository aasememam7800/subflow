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
| `subflow_qt/widgets.py` | `DropZone` | the class went when the shell made the whole window a drop target; `tests/test_window_drop.py` asserts the old frame is not built |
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

### Bucket 3 - a gate artifact, said plainly

`tests/stress_qt.py` is a script run by hand. Its module-level variables
(`app`, `eng`, `vids`, ...) are locals of a script, and the gate reads them as
public names because it cannot tell a script from a library. One entry covers
the module, and says so.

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
