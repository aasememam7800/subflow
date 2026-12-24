# UNIFIED - one engine, two interfaces (2026-12-14)

This tree is the single source of truth. The Tk app (`video_clean.py` / `SubFlow.vbs`) and the
Qt app (`subflow_qt_main.py` / `SubFlow4.bat`) both run on the same engine modules. The Qt
interface is named **SubFlow 4**, version **4.0.0**; the program version in `video_clean.py`
(`APP_VERSION`) stays **3.4.36** and is what the status bar, `setup.bat` and `apply-update.bat`
read. The two numbers are deliberately different so the two builds can never be confused.

## What was unified

Before this, the Qt zip carried its own copies of `video_clean.py`, `subtitles.py`,
`translate.py`, `i18n.py`, `ui.py`, `firstrun.py`, `musicpack.py`, `lang.json` (about 9,900
duplicated lines) forked from the pre-audit code. Those copies are gone: one file each.

Base: the shipped, audited 3.4.36 files (all seven audit fixes present).
Ported in from the Qt branch, because they are real improvements:

| from the Qt branch | where |
| --- | --- |
| `diag.py` + `diag.swallowed()` at every silent `except: pass` (86 sites in `video_clean.py`) | new module, wired to the log |
| `run_cmd` closes its pipe on every exit path (the ResourceWarning leak) | `video_clean.py` `run_cmd` / `_run_cmd` |
| DeepL and Google Cloud engines, `SUBFLOW_ALLOW_UNOFFICIAL` switch, `configure()`/`API_KEYS` | `translate.py` |
| tkinter-optional `i18n` | `i18n.py` |
| PDF/Word packages in the first-run check | `firstrun.py` |
| `run_cli_mode` (exe tool modes with real exit codes, `--selftest`) | `video_clean.py`, used by the Qt entry point |
| friendlier API-key/quota/file-not-found messages + their 4 strings | `video_clean.py`, `lang.json` |
| raw docstring in `_startup_error` (SyntaxWarning on 3.12+) | `video_clean.py` |

Kept from the audited 3.4.36 (and now live for both interfaces): `{\an8}` top placement,
`wrap_forced` line cap, `fix_timings` trimming the earlier cue, line-based SRT parser,
`MAX_FAILED_LINES` cutoff plus cancel in `after_transcribe`, `has_video_stream` burn guard with
partial-file deletion, ASS export at PlayResY 288, `clear_own_work`.

## Fixed while merging

- `engine.burn(..., top)` now carries the chosen position to the engine, so "Top" in the Qt
  burn page really burns at the top instead of relying on `Alignment=8`.
- The Qt layer now renders the engine's deferred messages (`("key", args)`) instead of printing
  tuples: status text and the remaining-time label (`pages.py` used to raise `TypeError` on
  every progress tick).
- `requirements.txt` no longer pins `pysubs2==1.9.1` (needs Python 3.12). It is `1.8.1`, which
  installs on 3.11. PySide6 moved to `requirements-qt.txt` so the Tk exe does not bundle Qt.
- Version identity: `subflow_qt/__init__.py` `UI_NAME`/`UI_VERSION`, shown in the sidebar,
  the window title and the log line ("SubFlow 4 4.0.0 starting on engine 3.4.36").

## Tests that changed, and why

Three Qt tests encoded the branch's own policy or the pre-audit behaviour, so they were updated
to the unified truth (not weakened):

- `test_core.GoogleEngineOption`: the default engine is Google, as in the installed Tk app
  (`translate.DEFAULT_ENGINE`); Google is still listed and can be switched off with
  `SUBFLOW_ALLOW_UNOFFICIAL=0`, which then makes Argos the default.
- `test_qt_real_engine`: `burn_style` is always `Alignment=2` and the position is carried by
  `top`/`{\an8}`; the old test asserted `Alignment=8`.
- `test_qt_phase2` + the fake engine: `burn()` takes the `top` flag, and the test checks it.
<!-- not-in-tree: test_qt_phase2 | this section records the state at the unification; test_qt_phase2 was deleted with the page suite -->

## Gates, all run in this tree

- `check_release.py`: 11 checks, 0 failed, READY.
- `selftest.py`: 14 tests, 0 failed (includes a real burned frame for top placement: bright rows
  43-65 of 360 at the top, 293-315 at the bottom).
- Qt suite: 119 tests, 0 failed (11 interface, 4 session stand-down, 16 phase 2, 8 last run,
  7 automatic next steps, 6 check page, 23 editor, 7 export page, 7 music pack, 9 pre-check and
  presets, 21 against the real engine).
- Engine and lock suite: 50 tests, 0 failed (18 core, 23 session lock, 4 install, 5 burn isolation).
  On a machine without PySide6 the test_qt* modules fail at import rather than skip (only
  `test_qt` has a skip guard), and the suite here is run with a tkinter stub on
  PYTHONPATH because tkinter is not installed in this box.
  Run it per module: `python -m unittest tests.test_qt tests.test_qt_editor ...`; one
  `discover` run of everything now takes over two minutes in a single process.
- `tests/stress_qt.py`: 12 randomised iterations, 0 leaked threads, 0 Qt warnings.
<!-- not-in-tree: tests/stress_qt.py | tests/stress_qt.py was deleted in the page-suite retirement; this line is the record of the run it did then -->
- Real flow through the Qt window on this engine: transcribe (faster-whisper tiny) ->
  translate en->ar (MyMemory) -> burn, on Python 3.11 as well as 3.10.

## Step 2 slices (Qt interface work on the unified engine)

### Slice 1: the fold, not an overlap
The result card was never drawn over the options panel. The options card lives inside the
scrolling area and the run/result bar is a fixed footer, so the card was cut exactly at the
footer's top edge with no visible boundary; two cards with the same fill and radius read as one
card sitting on another. Measured in the running window: viewport 472px, content 674px, scroll
range 0-202, footer top 472, scroll bottom 471.

Fix: the scroll area is named `ScrollArea`, the theme draws a 1px `$border` line where the
scrolling content ends, and the fixed footer has 10px of top padding instead of 0. Both the
transcribe page and the tool pages share it.

### Slice 2: exports
New page `subflow_qt/pages_export.py`, nav item "Export" (the sixth page), wired through
`engine.export_subs(path, kind)` and `engine.pdf_available()` so the UI still only talks to the
facade. Formats: WebVTT (`exports.write_vtt`), ASS (`video_clean.write_ass_file`, so the file
uses the same font/size/colour/position as the burn), Word (`exports.write_docx`), PDF
(`exports.write_pdf`). Output goes to the app's output folder as `<name>.<ext>` and never
overwrites (unique_path); the source file is not touched. The PDF button disables itself with a
note when fpdf2 is missing.

Verified by producing all four from the real Arabic srt of the burn test and opening each:
VTT starts with WEBVTT and has both cues, ASS has `[Script Info]`, `Dialogue:` and `PlayResY: 288`,
the DOCX opens with the title, timestamps and text, and the PDF renders shaped Arabic at 12KB.
Tests: `tests/test_qt_export.py` (7 page tests with the fake engine) and
`tests/test_qt_real_engine.py::test_exports_written_from_a_real_srt` (real files, signatures and
the source left byte-identical). Suite is now 58 tests.
<!-- not-in-tree: tests/test_qt_export.py | tests/test_qt_export.py was deleted when the pages became one workspace; the export behaviour is driven in tests/test_qt_workspace_export.py now -->

### Slice 3a: the editor
New page `subflow_qt/pages_editor.py` (deleted later - nothing constructed it; the editor is LinesPanel in Workspace), nav item "التحرير" (seventh page), mirroring the Tk
editor's behaviour:

- table of #, start, end, text with in-place editing; the text column is right-aligned for
  Arabic and the preview shows the selected line in the burn style;
- times are validated on commit (`_parse_time`), and an end that lands before its start is
  pushed 0.2s after it; a bad time restores the cell and says so in the status line;
- row operations: add, delete, merge with next, split, nudge -/+100 ms, with a 50-step undo and
  redo stack;
- "رتّب السطور" calls `engine.tidy_rows`, which is `subtitles.reflow(subtitles.fix_timings(rows),
  family)` with the family guessed from the text - the same pair, in the same order, as Tk;
- "افحص الجودة" calls `engine.check_rows` (subtitles.issues) and prints counts per kind;
- Save writes through `engine.save_subs`, which copies the existing file to `.bak` first, then
  writes, exactly like the Tk editor; Save as, and "Open in Subtitle Edit" via the engine helper.

Also fixed while building it: the table's size hint was forcing the whole page wider than the
window (which produced a horizontal scrollbar and pushed the buttons off-screen in Arabic), so
the table has an explicit minimum size and the operation buttons sit on two rows.

Tests: `tests/test_qt_editor.py` (12 page tests: load, edit, time validation, end-before-start,
merge/split/delete/add, nudge, tidy, check, save, save failure, undo/redo, broken file) plus two
real-engine tests (`save_subs` writes the `.bak` with the old text, `tidy_rows` clears the
overlap that `check_rows` reports). Suite is now 72 tests.
<!-- not-in-tree: tests/test_qt_editor.py | tests/test_qt_editor.py was deleted when the pages became one workspace; the editor behaviour is driven in tests/test_qt_workspace_editor_rows.py now -->

### Slice 3b: the rest of the editor
- Find and replace: next, replace one, replace all, case-insensitive, all through the row list
  with undo.
- "إزاحة كل التوقيتات (مللي)": one spin box and Apply, shifts every cue and keeps a 0.2s floor.
- Exports for the file being edited: the four buttons save first when there are unsaved edits
  (so the exported file always matches what is on screen, and the `.bak` is taken), then call the
  same `engine.export_subs` the Export page uses.
- Shortcuts: Ctrl+S save, Ctrl+Z / Ctrl+Y undo and redo, Ctrl+F focuses the find field.
- Closing the window with unsaved edits asks first instead of dropping them.
- Layout: the operation buttons are on two rows, the table has an explicit minimum size, and the
  shift/export strip sits above the preview, so at the 760px minimum window height everything
  except the bottom of the preview is visible without scrolling (on a taller window the preview
  shows whole).

Tests: 7 more editor tests (find, replace all, replace one, shift, export-saves-first,
export without a file, export failure). Suite is 79 tests, all pass. check_release 11/11 READY,
selftest 14/14.

Not done in the editor, deliberately: the ffsubsync "sync with the video" button. In Tk it builds
a command line and runs it from the tab; porting it means a new engine entry point plus a video
picker, and it belongs in its own slice rather than tacked onto this one.

### Slice 4: the music pack
New page `subflow_qt/pages_music.py`, nav item "فصل الموسيقى" (eighth page). It drives the same
`musicpack.MusicPack` the Tk check tab uses, through a new facade: `engine.musicpack_state()`,
`musicpack_busy/elapsed/phase/start/stop`, plus `musicpack_text` and `musicpack_failure` so the
status line is the engine's own Arabic wording rather than a copy.

- state: ready / model-missing / missing, with the size note and the reason the option is locked;
- one button that installs, finishes a half-done setup (`model_only` when the model is missing),
  and turns into Cancel while it runs; the page polls the pack every 250ms and shows the phase
  and elapsed seconds;
- "افصل الموسيقى قبل التفريغ" bound to `settings["demucs"]`, which is the switch `process_one`
  already honours; it is disabled and forced off unless the pack is ready, so it cannot look
  armed and then fail on the first video.

Verified: 7 page tests (missing/ready/model-missing, install, cancel, start failure, the toggle
being saved and cleared when the pack disappears) and a real-engine test that the state is
answerable and the phase text comes back translated. The install itself was NOT run here: it
downloads about 900 MB of torch and demucs, which is not something to do in this box. What that
means: the page, the state machine and the switch are tested; the download/install path and the
real separation are the engine's existing code, unexercised on this machine.

### Slice 5: the check / repair page
New page `subflow_qt/pages_check.py`, nav item "الفحص" (ninth page). It is the tab that answers
"why did it fail" without opening a console, so it lists what the engine actually found rather
than a copy of the tool list kept in the UI: `engine.check_status()` returns one row per tool
(name, state, path or version, and a note), and `CHECK_ROWS` is the same tuple `check_release`
checks, so the page and the release gate cannot drift apart.

- every tool row: ffmpeg (with the path it resolved), faster-whisper, pysubs2, tkinterdnd2,
  demucs, ffsubsync, Subtitle Edit (looked up on PATH, "not on PATH" when absent), and the
  transcription models folder, which reads "nothing downloaded" until a model exists;
- "افحص تاني" re-reads everything in a worker, so the window never freezes while ffmpeg is probed;
- "صلّح الناقص" is the repair half: `engine.missing_packages()` says what can be installed,
  `engine.fix_missing()` installs exactly those through the same pip path first run uses, and the
  button is disabled when nothing is missing so it cannot be pressed for no reason.

Verified: 6 page tests (all-ready, missing rows named, refresh, repair with the right package set,
repair disabled when complete, failure text) and a real-engine test that every tool in `CHECK_ROWS`
has an answer. One visual defect was found and fixed on the way: rebuilding the rows with
`deleteLater()` left the old labels painted until the event loop caught up, so a refresh showed two
sets of text on top of each other. Rows are now updated in place when the tool list is unchanged,
and detached with `setParent(None)` before deletion when it is not. The screenshot used for the
check was taken after the fix.

Suite is 94 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 6: the three processing toggles and the automatic next steps
On the Transcribe page, in the options card:

- "نشيل ضوضاء الخلفية" (`denoise`), "فيديو بصوت نضيف" (`clean_video`) and "الصوت لوحده (wav)"
  (`audio_only`) are the three switches the engine already reads in `process_one`. They write the
  same settings keys as the Tk tab, so a choice made in one version is there in the other. Short
  labels, with the full explanation in a tooltip, and the three of them on two columns so the card
  stays short enough to reach the start button;
- "اعمل الخطوات الجاية كمان" (`auto_flow`), with "ترجمة تلقائية إلى" (`auto_translate_to`, first
  entry is "من غير ترجمة") and "احرق بعد الترجمة" (`auto_burn`, on by default as in Tk). Both are
  disabled until the switch is on, so they cannot look armed when they are not;
- the result card now names the extra files the engine produced (the clean mp4 and the wav). Until
  now the Qt page threw that list away, so `clean_video` and `audio_only` looked like they did
  nothing.

The chain itself is one engine function, `engine.auto_after(video, srt, settings, on_status, job)`,
which does what Tk's `after_transcribe` does: tidy the lines (always), translate to the chosen
language (only when one is chosen, and skipped with a note when an Argos model is missing), then
burn the newest subtitle file onto the video when it has a video stream. It returns
`{"srt", "lines", "translated", "burned", "notes"}` so the UI reports what happened instead of
guessing. The transcribe worker calls it after each file, so it runs off the UI thread and the
window stays responsive; the burn of a queue of files happens one file at a time, in order.

Verified: 7 page tests (toggles saved with the engine keys, toggles start from saved settings, the
auto controls stay off until the switch is on, the language list starts with "no translation", the
worker really calls the chain and the result names the burned file, no chain when the switch is
off, and the summary lines for a skipped model / an audio input / the extra files) and 4 real-engine
tests (tidy only when auto is off, the burn skipped for an audio file, translation then burn with
the burn pointed at the translated file, and a failed translation that keeps the transcript).
A real run on this machine: `/tmp/jfk.mp4` transcribed with the tiny model (1 line), tidied to 2
lines, burned to `jfk_subtitled_6.mp4`, 7 seconds end to end; the frame was opened and the
subtitle is on it. The translation leg was NOT run live here (it needs the network); it is covered
with a stub, and the Argos "model missing" path is the real code.

Suite is 105 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 7: presets, and the model and disk pre-check

Presets, on the Burn page, above the style settings: a combo listing the saved styles, "حفظ كقالب"
and "امسح القالب". A preset is the same dictionary Tk stores (`settings["presets"]` = name ->
{font_size, font_color, position, outline, font_name}), so presets made in one version are in the
other. Picking one sets the widgets, the preview and the saved defaults; deleting one needs the
preset to be selected, and the delete button is disabled otherwise so it cannot do nothing.

The pre-check, on the Transcribe page, under the options: one muted line that says what the first
run will do about the model (the large-model warning, or the download size when the model is not
on the PC, or "the model is ready"), and, once there is a file in the queue, the space the run
needs against the space that is free. The arithmetic lives in `engine.preflight()` and is the same
formula Tk uses: 1 GB base, plus the model when it is not downloaded, plus 1.2 GB per hour of video,
multiplied by 2.2 when music separation is on. On start, if the space is short, the app asks
"Continue anyway?" with Tk's wording and does not start if the answer is no.

Verified: 9 page tests (the model note and the ready note, the space line appearing with a file,
the low-space warning, start refusing when the answer is no and going ahead when it is yes, a
preset saved with the current style, a preset applied to the widgets, a preset deleted) and 3
real-engine tests (preflight on the real jfk.mp4: free space, needed space, hours, and the higher
figure when music separation is on; the large-model wording; preflight with an empty queue). Both
screenshots were opened: the pre-check line reads "موديل الجودة دي جاهز على الجهاز" and "المساحة:
محتاج حوالي 1.0 جيجا، والمتاح 493.3 جيجا" (the tiny model is already cached on this machine), and
the Burn page shows the preset row with a saved "كبير أصفر" applied to size, colour, position and
outline, with the preview in yellow at the top.

Suite is 117 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 8: sync with the video
The last item on the Tk editor that was still missing: "زامن مع الفيديو" on the Edit page, next to
Save as. It runs ffsubsync the same way Tk does (inside the packaged exe the program calls itself in
`--ffsubsync` mode, outside it calls `python -m ffsubsync.ffsubsync`), writes `<file>.synced.srt`
beside the original, and opens the result in the editor so it can be reviewed and saved. It saves
unsaved edits first, because the sync reads the file from disk.

When ffsubsync is not installed the button is disabled and its tooltip says why, which is Tk's own
wording, instead of failing after the user picked a video. The run happens in a worker thread, and
the Edit page is now on the window's worker list, so quitting during a sync cancels it and waits for
the thread instead of tearing it down.

Verified: 4 page tests (disabled with the reason when ffsubsync is missing, enabled when it is
there, a sync that runs and opens the synced file with the call arguments checked, and a failed sync
that reports instead of pretending) and 2 real-engine tests (the reason names ffsubsync when it is
missing, and `sync_with_video` raises rather than returning a file that was never made). ffsubsync
is NOT installed in this box, so the real sync of a real video was not run here; the button state,
the command line and the failure path are what is proven. The screenshot shows the button on the
Edit page, greyed out, with that reason in its tooltip.

Suite is 123 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 9: the last two conveniences

"افتح فولدر الناتج لما يخلص" is a switch under the options on the Transcribe page, bound to
`settings["open_output_after"]` and to the same `open_output_after_user` marker Tk uses, so the
choice is shared between the two windows. When a run finishes with at least one success it opens
the output folder, exactly like Tk, and it never opens on a cancelled or failed run.

"افتح الفيديو المحروق" sits in the queue row, so it is there before anything runs. It reads the same
`last-run.json` through `lastrun` (the module the Tk tab uses): one burned video opens that video,
several open the output folder, none leaves the button disabled. A new run clears the list first,
as Tk does, and the burned files of the run are saved when it finishes.

Verified: 8 page tests (the switch saved with the engine key and its `_user` marker, the folder
opening on a finished run and not when the switch is off, the button disabled before anything is
burned, the burned file of the run remembered, several files switching the button to the folder,
one file opening that file, a new run clearing the old list) and 1 real-engine test (save, load,
missing files dropped, and the three button decisions on the real `last-run.json`). The screenshot
was opened: the switch is checked and the button reads "افتح الفيديو المحروق" in the queue row.

Suite is 132 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 10: the session lock, and standing on a clean machine

The single-instance lock was the one place where the two windows could damage each other, and it
did not hold: the old code bound a port, and when a live SubFlow answered but could not be raised
(window handling is Windows-only) it logged "continuing without a lock" and started anyway. On
Windows the same path ended in `TerminateProcess` on the other copy, which would kill a running
transcription.

It is now a lock file, `session.lock` in the data folder, taken with `O_CREAT|O_EXCL` and holding
the pid; the ports are only how a live copy answers. A new copy takes the session when there is no
file, and refuses to start when the file names a live copy that answers, or a live pid that stays
silent (the ports may all be busy with something else). A file with a dead pid, or with nonsense in
it, is a stale lock: it is removed and taken, so a crash cannot lock him out. There is no path that
starts without a lock, and `_kill_pid` is deleted.

A blocked copy now tells him instead of dying quietly: the Tk app already showed a message box in
his language, and SubFlow 4 now shows one too ("برنامج SubFlow مفتوح بالفعل...").

SubFlow 4 also stopped depending on the Tk app for its packages: the Check page's repair list is
built from `firstrun.REQUIRED` itself, so it covers every package the Tk first run installs,
including fpdf2, arabic-reshaper and python-bidi, which the PDF export needs and which the page
used to miss. The Transcribe page now says what is missing before a run starts and points at the
Check page.

Verified: 7 lock tests on temporary files and ports (free session taken; a live copy blocks; a stale
file with a dead pid taken; nonsense taken; a live pid that does not answer still blocks; the
session taken again after the holder exits; no `_kill_pid` left), plus the real thing end to end:
with the Qt app open, a second copy was refused; with a Tk-style copy holding the session, the Qt
app was refused; with the Qt app holding it, the Tk-style copy was refused. The log lines are in
the run log ("another SubFlow owns the session (pid N) - not starting").

For the packages: a test asserts that `engine.required_packages()` equals `firstrun.REQUIRED`, that
every required module has a row on the Check page, and that `engine.missing_packages()` equals
exactly the required modules that will not import, so the two lists cannot drift apart.

Suite is 140 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 11: what the second review found

Seven fixes, each with the proof that goes with it.

**The installed copy could not start.** `setup.bat` copied `SubFlow4.bat` but not
`subflow_qt_main.py`, so the launcher in the installed folder ran a file that was not there, under
`pythonw` with no console to say so. `setup.bat` now copies it, verifies it (the same list is used
for the copy and for the check), and `check_release.py` requires it. Proven by a test that builds
the install exactly from `setup.bat`'s own list in a temporary folder, runs `subflow_qt_main.py`
from it, and reads the app's log to see it started; the same test fails if the launcher's files and
setup's list ever drift apart, and another asserts `check_release.REQUIRED` carries them.

**The lock could lock him out.** The lock file was never removed, so every launch judged a leftover
pid, and a reused pid meant a false "another window is open" with no way out. Two changes: a clean
exit now removes the file (`atexit`, and only when the file is ours), and the file records the
process start marker next to the pid (`/proc/<pid>/stat` field 22 on Linux, `GetProcessTimes` on
Windows). A pid that is alive but carries a different start marker is a reused pid, so the session
is taken instead of refused. An empty or unreadable file is waited on once and then treated as
stale, which also closes the window where a copy reads the file between its creation and the pid
being written. Proven: 10 lock tests, including the reused-pid case (takes the session), the empty
file, the clean-exit release, a live copy that still blocks, and the live pid that never answers
(still blocks). End to end with the real apps: the Qt app holding the session refused a Tk-style
copy; after the Qt app was killed, the leftover file with a dead pid was taken (the crash case).

**The launcher used two different interpreters.** `SubFlow4.bat` checked PySide6 with `py -3.11`
and then launched `pythonw.exe` from PATH, so a PATH pointing elsewhere passed the check and died
silently. It now asks the same interpreter for the `pythonw.exe` beside it and launches that, and
falls back to the same interpreter (with its console) only when there is no `pythonw.exe`.

**A burn could wipe a running transcription.** Every finished burn deleted the whole shared `work`
folder. It now deletes only `work\burn`, its own subfolder, and the test proves it: a transcription's
`audio.wav`, `speech_clean.wav` and `sep\vocals.wav` all survive a real burn, and the burn's own
folder is gone afterwards.

**The Qt uninstaller offered to delete the Tk app's data.** `installer_qt.nsi` no longer mentions
`%LOCALAPPDATA%\SubFlow` at all; it removes its own folder and nothing else. The Tk uninstaller is
the one that asks about that folder, which is where that question belongs.

**The Tk installer left half a Qt app behind.** `installer.nsi`'s clean-up of an old source install
removed the Tk files and left `engine.py`, `diag.py`, `lang.json`, `subflow_qt\`, `SubFlow4.bat`
and `subflow_qt_main.py`. It now removes those too, plus `tests`, `screenshots` and `__pycache__`,
and still never touches models, packages, output, logs or `settings.json`.

Suite is 147 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 12: the reviewer's data-loss and line-break findings

**Saving an opened .ass destroyed it.** `engine.save_subs` wrote SRT text into the .ass path. It now
retargets to a `.srt` beside it and returns the path it actually wrote, exactly like the Tk editor,
and the status line says "اتحفظ كـ SRT: name.srt (الملف الأصلي ما اتغيّرش)" so the user knows what
happened. The .bak is taken from the file that is really overwritten.

**Select all, delete, save wrote a 0-byte file.** `save_subs` now refuses an empty row list, and the
editor shows "مفيش سطور. مش هحفظ ملف فاضي فوق ترجمتك." instead of writing.

**The two-line rule never reached the screen.** `read_subs` flattened `\N` to a space, and
`write_srt_rows` flattened newlines again, so a wrapped card was one long line on disk and the burn
re-flattened it. Both now keep explicit breaks (`subtitles.clean_lines` cleans each line on its own,
`write_srt_rows` writes one SRT line per wrapped line), and the burn path goes through the same
`read_subs`/`write_srt` so the wrapped text is what libass receives. This is shared code, so the Tk
app gets the same fix through the same functions.

Proven with real burned frames, not only tests: an 84-character English cue wrapped to two lines,
written, read back (two lines), burned, and the frame opened (two lines, correct place); the same
for Arabic. Both frames are in the report that carried this slice.

**ASS export clipped long lines.** `write_ass` emitted `WrapStyle: 2` (never wrap). It is now
`WrapStyle: 0`, and with the explicit breaks kept, a 97-character cue renders inside the frame -
checked by rendering the exported .ass through libass and looking at the frame.

**The layout at the sizes he will use.** The auto-next-steps switch and the open-folder switch moved
into the run card at the bottom, so they are visible with the start button at any window size, and a
"فيه خيارات تانية تحت ↓" line appears whenever the page can scroll. The editor's six-button row was
the reason it needed 729px at the 900px minimum: it is now two rows of three, the find/replace row
is two rows, the table minimum is smaller, and at 900x640 the page fits with no horizontal scrollbar
and the Choose button on screen (inner minimum 560 against a 670 viewport).

Suite is 149 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 13: the five things the fixes left behind

1. **The Tk app never released the lock.** It ends with `os._exit(0)`, which skips `atexit`, so the
   release only happened for the Qt app. There is now one `video_clean.shutdown()` that releases the
   session, called before the `os._exit(0)` at the end of the Tk main loop, and the lock test uses
   exactly that path (`acquire`, `shutdown()`, `os._exit(0)`) instead of a normal return.
2. **uninstall.bat left `subflow_qt_main.py` behind**, so the final `rmdir` could not remove the
   folder. It is in the delete list now, and a test compares uninstall.bat's delete list against
   setup.bat's copy lists so the two cannot drift (uninstall.bat itself is exempt: it deletes
   itself last).
3. **Tests no longer depend on a file that only exists on this machine.** `test_burn_isolation.py`
   and the real-engine tests that need a video now generate a two-second clip with ffmpeg, and skip
   when ffmpeg is not there.
4. **The empty-file window is closed, not narrowed.** After taking the session the lock reads the
   file back and confirms it still names this process; if another copy got there first it backs off
   and treats the session as taken. Tested by a fake `_take_session_file` that writes another pid.
5. **The documents match the code.** CONFLICTS.md no longer says the lock file is never removed, and
   `_raise_window` is now actually called: the Tk app's blocked path tries to raise the window of the
   copy that owns the session and logs which of the two happened (raised it, or simply refused).

Suite is 149 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 14: the small things he would have noticed

1. **A missing package no longer prints an English traceback.** `friendly_error` recognises
   `ImportError` / "No module named" and answers in the interface language: "فيه جزء من البرنامج مش
   متسطّب (faster_whisper). صفحة «الفحص» بتثبته."
2. **The models row answers its own question.** "موديلات التفريغ" now lists the whisper models that
   are actually cached (small/medium/large), and the Argos packages moved to their own row,
   "موديلات الترجمة". Before, the row labelled transcription listed translation packages, which is
   why it said "nothing downloaded" while the whisper model was on disk.
3. **The Check page re-translates its row names.** Rows are rebuilt on a language change and the
   in-place update path now refreshes the name labels too, not just the values. Checked by switching
   the interface to English at runtime and reading the page: every row, including the two model rows,
   comes back in English without a restart.
4. **The model download says what it is doing.** The size comes from `translate_model_mb` before the
   download starts ("بننزّل الموديل (حوالي 464 ميجا). أول مرة بس.") and the bar shows a percentage as
   soon as the downloader reports progress.
5. **The cosmetic set:** the Quality combo no longer shows a mirrored paren (the Arabic labels are
   "سريع - موديل small" instead of "سريع (موديل small)"); the editor's text column aligns each
   line by its own script (`EditorPage._alignment`: the first letter decides, so Arabic and Hebrew
   go right and Latin goes left, while digits, spaces and punctuation are skipped so a line like
   "123 - مرحبا" still aligns right); the PDF number is wrapped in a left-to-right mark so
   it prints "1)" and not "(1"; the Word time cell uses non-breaking spaces so it cannot split;
   deleting lines says "اتمسح N سطر" instead of leaving the old status; `EditorPage.is_busy` is
   defined once; and closing during work that has not stopped now says "الشغل لسه بيقف. استنى لحظة
   وحاول تقفل تاني." instead of ignoring the close.

Suite is 149 tests, all pass. check_release 11/11 READY, selftest 14/14.

### Slice 15: the session heartbeat, and standing down instead of arguing

Before this, two copies could both think they owned the session: the lock file said one pid, and
the other copy simply ignored it. Now the copy that owns the session touches the file every 30
seconds, and a copy that wants the session treats the file as dead only when it has been
untouched for 150 seconds (`SESSION_HEARTBEAT`, `SESSION_STALE_SECONDS`).

The rules, in the order they are applied when a second copy starts and finds the file:

1. A copy answering on one of the lock ports wins outright; the new copy does not open.
2. No pid in the file at all: if the file is fresh, wait and refuse; if it is old, it is a dead
   lock and the session is taken.
3. A pid that is gone, or that now belongs to another program (different start marker), is a dead
   lock: taken.
4. A pid that looks alive but carries no marker, or a marker that cannot be read: the ports are
   asked once more after half a second, because a laptop waking from sleep can be slow to answer.
   If nobody answers and the file is older than 150 seconds, it is taken; otherwise the new copy
   refuses. A file whose time is in the future (clock change, daylight saving) counts as fresh,
   because refusing is the safe side.

The copy that already owns the session checks the other way round, and stops only on positive
evidence: the file is readable and names a different pid. If the file cannot be read at all (an
antivirus holding it for a moment) it assumes it still owns the session and keeps running; if the
file cannot be touched it keeps running and writes one line to the run log. Either way the user is
told nothing, because nothing is wrong from his side.

Standing down is a clean exit, not a kill: the running job is cancelled through exactly the path
the Cancel button uses (Tk `App.cancel`, Qt `page.cancel()`), the window closes, and one message
says a second window took over, plus whether there were edits that had not been saved (Qt asks the
editor; the Tk editor has no unsaved flag, so its line is the conditional "any edits you had not
saved are gone"). A flag makes sure that message appears once, and the Qt close path skips the
"are you sure" question during a stand-down because the user did not ask to close.

Verified by running: the lock suite is now 23 tests (it was 13). New ones: a fresh bare-pid file
is refused and an old one is taken; a file with a future time is fresh; a copy that answers only on
the second probe blocks the new one; the heartbeat really moves the file's time; a holder whose
file names another pid stands down within a second; a holder whose file cannot be read, or cannot
be touched, keeps running; and a helper process that holds the ports and heartbeats keeps a second
copy out even after its file is replaced with a bare pid. Four Qt tests drive `_watch_session`
with a fake engine: nothing happens while the session is ours; a lost session closes the window,
stops the timer, cancels a busy page the way the button does, does not ask, and shows exactly one
message (including the unsaved-edits line when the editor has some). The Tk stand-down lives
inside `main()` and cannot be run in this box (no tkinter), so it is compiled and reviewed, not
executed: that is the one part of this slice without a run behind it.

### Slice 16: a cancelled step leaves nothing under the finished name

Two cancel branches left a partial mp4 sitting in the output folder under exactly the name the
finished file would have: `burn_subs` (the first attempt, before the AAC retry) and the clean-audio
video step in `process_one`. The file plays for a few seconds and stops, and because the next run's
`unique_path` sees that name, the real result lands beside it as `_2` while the broken one looks
like the answer. It matters more now than before, because the stand-down cancels his burn for him
when a second window opens.

Both branches now remove the target on `Cancelled` and re-raise, the same way the AAC retry and the
generic failure branches already did. Two lines, no new behaviour.

Proven with real ffmpeg, on a 90 s 640x360 source, cancelling mid-encode:

- Before: the output folder kept `long_clip_subtitled.mp4` at 752 KB and `long_clip_clean.mp4` at
  1.96 MB, both truncated, both under the finished name.
- After: the same two cancels leave the output folder empty. A full burn of the same source still
  completes normally (112 KB for the 11 s sample), so the fix did not touch the success path.

Checked and deliberately left alone: the srt and txt writers run after the transcription loop and
leave nothing behind; the audio-only copy is a plain `copyfile`; the music pack writes into
`packages.new` and swaps in; the exports write straight to the final path but are fast and not
cancellable, so the only realistic trigger there is a crash or a full disk. Worth knowing, not
changed tonight: if `copyfile` itself fails, the half-written `_audio.wav` stays, and the ffsubsync
output `*.synced.srt` is written in place with no cleanup on failure - neither has a Cancel button
behind it.

Three tests were added for the cancel paths (with a fake run that writes a partial file and then
raises `Cancelled`); all three fail on the old code and pass now.

The third one is the quiet version of the same bug, in the music-separation branch. `cache.json` is
written right after the audio is extracted and before demucs runs, so a separation that is cancelled
leaves a half-written `vocals.wav` next to a cache that says the audio is ready. The next attempt at
the same video then takes `reused=True` with `os.path.exists(vocals)` and hands that half file to
the transcriber: a short transcript that looks complete, in his subtitles rather than in a video he
can see is short. Measured on the same 90 s source: after a cancelled separation the 1000-byte
partial was handed to the model; with the branch now wiping `sep/` before re-raising, the next
attempt falls back to the real extracted audio (15.8 MB `audio.wav`).

The rmtree above only covers a cancel, because a cancel runs a handler. Two other routes leave the
same half file with no handler at all: demucs failing with an ordinary error (it logs "continuing
with the original audio" and the partial stays), and the process being killed outright (Task
Manager, power cut, crash). So the cache now carries the decision: `cache.json` gets
`"demucs_done": true` only after the separation actually produced `vocals.wav`, and vocals are
reused only when the cache says so and the file exists. A cache without the key counts as not done,
which costs one re-separation and nothing else. The cancel rmtree stays; it is still right.

Proven on both routes, with the old code next to it for comparison:

- Killed outright with `kill -9` mid-separation, then the same video run again: before, demucs did
  not run again and the model was handed the 1000-byte partial; now demucs runs again and the model
  gets the fresh 5000-byte file.
- demucs failing after writing a partial, then the same video run again: before, demucs did not run
  again and the partial was used; now it re-separates and the fresh file is used.

Suite is 169 tests, all pass (119 of them Qt). check_release 11/11 READY, selftest 14/14.

## Packaging SubFlow 4 for Windows (written here, never run anywhere)

Everything below is written and in the tree. None of it has been executed, because it all needs a
Windows machine: PyInstaller does not cross-compile and NSIS only runs on Windows. Treat the first
run as a test, not a release.

The files that do this work:

- `subflow_qt.spec`: the PyInstaller spec for the Qt app. Onedir, not onefile (onefile unpacks
  hundreds of MB to %TEMP% on every start). It refuses to build when `build\tools\ffmpeg.exe` or
  `ffprobe.exe` are missing, bundles `lang.json`, `app.ico` and `README.txt`, collects the native
  packages (faster-whisper, ctranslate2, onnxruntime, av, pysubs2, fpdf, tkinterdnd2, pip) and
  excludes the optional add-ons (torch, demucs, ffsubsync), which are installed later into
  `%LOCALAPPDATA%\SubFlow\packages`. It now also names the four page modules that were added
  during step 2 (`pages_editor`, `pages_export`, `pages_music`, `pages_check`) in hiddenimports.
- `build_qt_exe.bat`: installs `requirements-qt.txt` + `requirements-build.txt`, requires the
  `.venv-build` folder and `build\tools\ffmpeg.exe` that `build_exe.bat` prepares, runs the whole
  test suite, runs PyInstaller, and fails loudly if `dist\SubFlow4\SubFlow4.exe` is not produced.
- `installer_qt.nsi` (new): the NSIS installer for the Qt build, written step for step like the Tk
  `installer.nsi`: per-user install (no admin prompt, fixed folder so the uninstaller cannot be
  pointed elsewhere), Arabic and English, refuses to install while SubFlow4.exe is running,
  shortcuts, its own uninstall key, and it keeps `%LOCALAPPDATA%\SubFlow` (models, outputs, logs,
  settings, shared with the Tk version) unless the user says to delete it. It installs to
  `%LOCALAPPDATA%\Programs\SubFlow4` with the shortcut "SubFlow 4", so it sits beside the Tk app
  instead of replacing it; only one of them runs at a time, because the engine takes the same
  single-instance lock.

The steps someone runs on Windows, in order:

1. Copy this tree to the Windows PC.
2. Run `build_exe.bat` once (it makes `.venv-build` and puts ffmpeg/ffprobe in `build\tools`).
3. Run `build_qt_exe.bat`. It prints the tests, then PyInstaller's output, and ends with
   `DONE: dist\SubFlow4\SubFlow4.exe`. If the tests fail it stops before building.
4. Install NSIS 3, then from the same folder: `makensis /DVERSION=4.0.0 installer_qt.nsi`.
   That produces `dist\Mihbar4_Setup_v4.0.0.exe`.
5. Install that on a clean Windows machine with no Python, and go through: launch, transcribe a
   short clip, translate it, burn it, open the editor, open the Check page.

What must be looked at on Windows, and cannot be answered from here:

- Arabic rendering with the real Windows font, and the RTL layout at 125% and 150% display scaling
  (the layout was built and checked at 100% only, in a virtual display);
- drag and drop onto the queue and the file pickers (Qt uses the native drag and drop, not
  tkinterdnd2, so nothing about it was exercised here);
- `SubFlow4.bat`: it looks for `py -3.11`, then `py -3`, and prints the one-time PySide6 line
  (`py -3.11 -m pip install PySide6==6.12.1`) when PySide6 is missing. That batch file has never
  run on Windows either;
- the frozen build itself: whether ctranslate2's DLLs and PySide6's platform plugin load, the size
  of the onedir folder, and whether the bundled pip path (`SubFlow4.exe --pip`) still installs the
  optional add-ons;
- ffsubsync inside the frozen app: the engine calls the program itself in `--ffsubsync` mode, and
  ffsubsync is installed as an optional add-on rather than bundled. Whether the frozen exe finds it
  in `%LOCALAPPDATA%\SubFlow\packages` has not been tested for the Qt build;
- `installer_qt.nsi` itself: makensis has never seen it, and the installer has never been installed
  or uninstalled on a clean machine.

## Not done yet (deliberately)

Windows packaging is written but unrun: see the section above. `installer.nsi` still packages the
Tk exe; the Qt installer is `installer_qt.nsi` and it has never been through makensis.

`CONFLICTS.md` is the current picture of what the two apps can do to each other, with what was
tested and what was not. Everything it recommends is in the tree now (slice 10). The one
deliberate trade left: if an unrelated process reuses the pid named in `session.lock`, the app
refuses to start until that process exits or the file is deleted.



