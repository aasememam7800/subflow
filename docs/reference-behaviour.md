# Reference behaviour

This file is the behaviour bar we adopt, taken from a mature competitor's recent
changelog that the user sent as a reference. It is written as acceptance checks so a
reviewer can mark each one pass or fail against a build, not as a feature wish list.

Status tags used below:

- **have** - SubFlow does this today; the check should pass on the current build.
- **missing** - SubFlow does not do this; the check fails today.
- **n/a** - SubFlow has no surface for this, so the check cannot apply.

## Editing ergonomics

1. **Row operations from the line list.** Right-clicking a row in the editor's line
   list offers duplicate, merge, split and delete, and each has a keyboard shortcut.
   *Status: missing.* The editor has add, delete, merge, split and nudge earlier/later
   as buttons only (`subflow_qt/pages_editor.py`, the `op_buttons` row). There is no
   context menu anywhere in the Qt interface and no duplicate operation. Shortcuts
   exist only for save, undo, redo and find.
2. **Pointer motion does not steal the edit.** Moving the pointer across the waveform
   must not move focus away from the line the person was editing.
   *Status: n/a.* The Qt interface has no waveform; the editor is a line table plus a
   preview.
3. **Independent scroll and selection state.** The waveform and the line list keep
   their own scroll and selection state when the window is undocked or the app
   switches.
   *Status: n/a.* There is no waveform and no undocking (`QDockWidget` does not appear
   in `subflow_qt/`).

## Batch and formats

4. **Batch find and replace.** One find and replace across every file in the queue,
   not just the open file.
   *Status: missing.* `EditorPage.replace_all` walks `self.rows`, which is the open
   file only, and the queue has no find surface.
5. **Empty tag pairs removed without eating line breaks.** Removing an empty pair such
   as `{\i1}{\i0}` must keep the line break it wrapped.
   *Status: missing.* No empty-tag cleanup exists.
6. **Localised encoding names.** Where a menu offers an encoding, it shows a localised
   name, not a raw identifier such as `cp1256`.
   *Status: n/a.* SubFlow never asks: `subtitles.py` tries `utf-8-sig`, `utf-16`,
   `cp1256`, `latin-1` in order and writes `utf-8-sig`. There is no encoding menu to
   localise.

## Rendering

7. **Waveform thumbnails beside the line list.** The line list shows a waveform
   thumbnail so timing can be judged without opening a second view.
   *Status: missing* in the sense that nothing renders it, and **n/a** in the sense
   that SubFlow has no waveform at all today. Worth deciding explicitly: this is the
   one check that is a feature, not a repair.

## Not applicable to us

The changelog also covers OCR, mpv playback, WebDAV sources and batch conversion.
SubFlow has none of those surfaces: no OCR, no mpv, no remote storage, no
convert-queue. Those checks are out of scope by construction rather than by choice,
and a reviewer should not score them.

## Judgment

Most of that changelog is edge-case repair, not new capability: context menus, focus
that stays where the person put it, scroll state that survives a layout change,
find and replace that reaches the whole queue, cleanup that does not silently eat a
line break. Read together, it says the bar in this category is "editing never
surprises you", not engine count or feature count. On that bar SubFlow is honest
about where it stands: it already keeps the edit safe in the ways that matter most
(undo and redo across every edit, save and find shortcuts, a per-line preview, tidy
and check passes), and it is missing the ergonomics that make a long subtitle file
comfortable (context menu with shortcuts, duplicate, queue-wide replace, empty-tag
cleanup). The waveform checks are the one place where the reference is asking for a
surface we do not have, so they are a product decision rather than a defect. Nothing
here is implemented in this patch; it is the bar, written down so the next review has
something concrete to measure.
