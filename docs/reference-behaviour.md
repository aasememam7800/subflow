# Reference behaviour

This file is the behaviour bar we adopt, taken from a mature competitor's recent
changelog that the user sent as a reference. It is written as acceptance checks so a
reviewer can mark each one pass or fail against a build, not as a feature wish list.

It measures two branches, because the product is split across them right now:

- **engine** = `feat/argos-default-multilang` (engine, translation, the older
  tab-per-step Qt pages including `pages_editor.py`).
- **workspace** = `feat/one-workspace-ui` (the single-screen UI: queue, line list,
  waveform, pipeline stages, pre-flight).

Where a check lands differently on the two branches, it says so. That difference is
the merge question we still have to settle, so a reviewer should read "engine: have /
workspace: missing" as "this has to be carried across in the merge", not as a defect
in either branch.

Status tags: **have**, **partly**, **missing**, **n/a**.

## Editing ergonomics

1. **Row operations from the line list, in a context menu, with shortcuts**:
   duplicate, merge, split, delete.
   - *engine: partly.* `EditorPage` has add, delete, merge and split as buttons, plus
     nudge earlier/later, tidy and check (`subflow_qt/pages_editor.py`, the
     `op_buttons` row). There is no duplicate operation, the operations are not in a
     context menu, and the only shortcuts are save, undo, redo and find.
   - *workspace: missing.* `LineSet` (`subflow_qt/state.py`) has select, set text, set
     time, toggle flag, replace all, tidy, undo and redo. There is no merge, split,
     duplicate or delete-row operation, and no context menu in the pages inspected
     (`lines.py`, `queue.py`, `media.py`, `workspace.py`, `pipeline_view.py`).
2. **Pointer motion across the waveform must not move focus away from the line being
   edited.**
   - *workspace: have.* `Waveform.mouseMoveEvent` only sets a tooltip and never takes
     focus (`subflow_qt/media.py`; no `setFocus` anywhere in that module). Clicking the
     waveform selects the line under the pointer, which is the intended behaviour, not
     a focus steal.
   - *engine: n/a.* No waveform on that branch.
3. **Waveform and line list keep their own scroll and selection state when the window
   is undocked or the app switches.**
   - *undocking: n/a on both.* Neither branch uses `QDockWidget`; there is no undock.
   - *selection: workspace has it.* The selection lives in `LineSet.select`, and the
     line list and the waveform are both driven from it (`LinesPanel.select_source` ->
     `Workspace.show_line` -> `Waveform.set_selected`), so a file switch keeps the
     selected line.
   - *scroll: missing on both.* No code saves or restores a per-view scroll offset, so
     a rebuild or a switch resets it.

## Batch and formats

4. **A batch-level find and replace across every file in the queue.**
   - *engine: partly.* `EditorPage.find_next` / `replace_all` work on the open file
     only (`self.rows`).
   - *workspace: partly, differently.* `LineSet.replace_all` exists as a model-level
     bulk replace with undo, but there is no find/replace surface in the one-workspace
     UI yet.
   - *queue-wide: missing on both.* Nothing reaches past the current file.
5. **Remove empty tag pairs while preserving the line breaks they wrapped.**
   - *missing on both.* No tag cleanup exists in either branch (`tidy` in
     `subflow_qt/state.py` and the engine's tidy pass adjust timings and spacing, not
     ASS tag pairs).
6. **Encoding names in the menus are localised, not raw identifiers.**
   - *n/a on both.* SubFlow never asks: `subtitles.py` tries `utf-8-sig`, `utf-16`,
     `cp1256`, `latin-1` in order and writes `utf-8-sig`. There is no encoding menu to
     localise.

## Rendering

7. **Waveform thumbnails shown alongside the line list.**
   - *workspace: the waveform exists, the thumbnails do not.* `Waveform`
     (`subflow_qt/media.py`) draws real peaks loaded from `engine.audio_peaks` through
     `MainWindow._load_peaks` -> `Workspace.set_waveform_peaks`, derives cue spans from
     the lines, and draws a playhead through `set_position`; when a file has no peaks
     yet it falls back to a deterministic placeholder shape so the pane is never empty.
     What is missing is the strip beside the rows: `LineDelegate.paint` draws the index,
     the text, the two timecodes, a confidence chip and a flag dot, and no waveform
     thumbnail per row.
   - *engine: n/a.* No waveform on that branch at all.

## Not applicable to us

The changelog also covers OCR, mpv playback, WebDAV sources and batch conversion.
SubFlow has none of those surfaces on either branch: no OCR, no mpv, no remote
storage, no convert-queue. Those checks are out of scope by construction rather than
by choice, and a reviewer should not score them.

## Judgment

Most of that changelog is edge-case repair, not new capability: context menus, focus
that stays where the person put it, scroll state that survives a layout change, find
and replace that reaches the whole queue, cleanup that does not silently eat a line
break. Read together, it says the bar in this category is "editing never surprises
you", not engine count or feature count. SubFlow is honest about where it stands, and
the honest picture is a split one: the editing operations that exist (add, delete,
merge, split, tidy, per-file find and replace, undo/redo across every edit) live on
the engine branch's editor page, while the surface the reference is really about (one
screen, queue, line list, real waveform with cue spans and a playhead, pipeline
stages) lives on the workspace branch. Neither branch alone passes the bar: the merge
has to carry the row operations and the shortcuts into the one-workspace editor, and
add the context menu and duplicate that neither has today. The thumbnail strip is the
one item that is a feature rather than a repair, and it is cheap once the waveform and
the row delegate are in the same window, which the merge gives us. Nothing here is
implemented in this patch; it is the bar, written down so the next review has
something concrete to measure.
