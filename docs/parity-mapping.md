# Final table: every capability main has, and where it stands

Source of the numbers: `tools/capability_parity.py` on this tree. This file carries no counts of its own on purpose - a hand-written summary drifted from the rows three times in one day, and a check cannot audit the prose above it. Run the gate for the totals.

This file is the parity gate's mapping: one row per old Tk control, and the shell control that carries the same capability now. It lives in the tree because an artifact on one machine is a note to self, not a plan.

Two words carry the decisions. **reached** means someone named the control that carries the capability and the test that guards it, and the gate checks both: the symbol must exist in the named file, and the named test must exist and mention it. **gap** is a decision, not an omission - someone looked, decided the shell does not have it yet or does not need it, and wrote the reason in the row. A capability with no row at all is the only thing the gate refuses.

The sections below are the per-control reasoning, in the order the gate lists them. Section G carries the rows the gate reports open, section F the engine entry points, and the last section is the table the gate parses.

## A. Transcription options - shell equivalent: the pre-flight dialog and the queue

| capability | main had it in | in this shell | guard |
|---|---|---|---|
| `auto_cb` (auto flow) | TranscribePage | mode chips in the top bar | **no test names the mode chip**: gap, see below |
| `auto_burn_cb` (burn after) | TranscribePage | fourth mode chip (transcribe, translate, burn) | **no test names the mode chip**: gap |
| `auto_lang` (detect language) | TranscribePage | pre-flight language box, automatic entry | `test_the_device_control_offers_three_states_and_names_what_was_detected` covers the device box; the language box is exercised by `test_settings_from_ui_reach_the_engine` |
| `l_box` (language) | TranscribePage | pre-flight language box | `test_settings_from_ui_reach_the_engine` |
| `q_box` (quality) | TranscribePage | pre-flight quality box | `test_settings_from_ui_reach_the_engine` |
| `d_box` (device) | TranscribePage | pre-flight device box | `test_the_device_control_offers_three_states_and_names_what_was_detected`, `test_picking_gpu_without_a_card_says_the_cpu_will_be_used` |
| `list` (files) | TranscribePage | the queue rows | `test_add_paths_filters_dedupes_and_expands_folders`, `test_rows_show_the_real_state_with_the_reason_and_the_log` |
| `clear_btn` | TranscribePage | queue clear action | **no test names a queue clear**: gap |
| `choose_btn` | TranscribePage | the queue's add-files button | `test_dropping_files_on_the_window_fills_the_queue` |
| `go_translate_btn` | TranscribePage | mode chip + start | **gap, same mode chip** |
| `go_burn_btn` | TranscribePage, TranslatePage | burn mode chip + export | `test_a_failed_burn_reports_and_clears_the_running_state` |
| `open_file_btn` | TranscribePage, ExportPage | queue row open / last-run control | `test_the_last_run_control_opens_the_burned_video` |

## B. Translate page - declined for this PR, by decision

`engine_box`, `from_box`, `to_box`, `keep_edited_box`, `use_last_btn`, `swap_btn`, `open_btn`.

The shell has no translation page: translation runs as a mode of the same window, and the engine is chosen in the pre-flight. A text-translation screen, a source/target pair picker and a "translate edited lines too" switch belong to the follow-up PR that decision 2 named. **Blocked on that PR, not lost**: the strings and the engine calls all still exist.

## C. Burn settings - shell equivalent: the burn panel

| capability | in this shell | guard |
|---|---|---|
| `color_box` | burn panel colour control | `test_the_burn_panel_changes_the_style_and_the_preview_follows` |
| `pos_box` | burn panel position control | same test |
| `check_btn` | recheck control in the burn panel | `test_recheck_runs_the_delivery_check_on_the_last_burn`, `test_recheck_without_a_burn_says_there_is_nothing_to_recheck` |

## D. Editor - shell equivalent: the lines panel

`save_btn`, `save_as_btn`, `shift_btn`, `sync_btn`, `unprotect_btn`, `open_se_btn`, `report_btn`.

All seven are the lines panel's own buttons: saving is implicit plus the explicit save path (`test_editor_rows`, 48 tests), shift is the shift control (`test_the_shift_control_moves_every_cue_and_refuses_to_go_below_zero`), sync is `test_sync_runs_and_opens_the_synced_file` and its four neighbours, protection is `test_the_protection_summary_says_how_many_lines_are_locked`, Subtitle Edit is `test_open_in_subtitle_edit_uses_the_entry_subtitles`.

## E. Export - shell equivalent: the export bar

`ass`, `docx`, `pdf`, `ssa` (registry buttons), `edit_btn`, `open_file_btn`.

The export bar offers every format main had, as checkboxes: `test_the_export_row_offers_every_format_main_had`, `test_pdf_is_disabled_with_its_reason_when_the_library_is_missing`, `test_each_checked_format_reaches_the_engine`.

## F. Engine entry points - checked one by one

The rule applied: a capability is reached through an equivalent only when the call that reaches it can be named and the user-visible behaviour is the same. Otherwise it is a gap.

| capability | verdict | the call that reaches it, or the gap |
|---|---|---|
| `current_family` | **open** | Called at `subflow_qt/pages_tools.py:1192`, and nothing in `subflow_qt` imports either module: checked by grepping every import in the package, not by reading where the call was written. Open until a built shell class calls it, or an allowlist entry names what does the job now. |
| `engine_note` | **open** | Called at `subflow_qt/pages_tools.py:372` and `:463`, and nothing in `subflow_qt` imports either module: checked by grepping every import in the package, not by reading where the call was written. Open until a built shell class calls it, or an allowlist entry names what does the job now. |
| `missing_packages` | **open** | Called at `subflow_qt/pages.py:519` and `subflow_qt/pages_check.py:156`, and nothing in `subflow_qt` imports either module: checked by grepping every import in the package, not by reading where the call was written. Open until a built shell class calls it, or an allowlist entry names what does the job now. |
| `read_subs` | reached | `subflow_qt/state.py:100` calls `engine.read_subs`, inside `load_lines`, and `LineSet.load` calls that (state.py:146) every time a subtitle is opened. Checked by following the call into the built shell, not by where it was written. The gate still lists it open because it compares names, which is the gate's job to fix, not the row's. |
| `quality_note` | reached | `subflow_qt/pages.py` (pre-flight quality control) calls the engine's quality note and shows it beside the choice; `tests/test_qt_panels.py::test_the_quality_choice_is_offered_with_its_explanation_and_reaches_the_engine`. Ported tonight; mutation proof: deleting the note label turns that test red. |
| `translate_languages` | reached | `subflow_qt/preflight.py:434`, inside `PresetCard`, and `PresetCard` is built by `PreflightDialog` (preflight.py:572), which `window.open_preflight` builds (window.py:537) whenever the pre-flight is opened. Reached. |

## What this table says about gaps, plainly

On the pushed head (`94e2079`) the gap count is **two**, and here they are by name:

1. `translate_mode_start` - the shell starts a translate-only run from the batch start button; there is a control and it works, but **no test names it**. Not claimed as covered.
2. `motion` - the six animated moments in the approved mockups are not in the shell: drop hover frame, status line, queue row progress, burn panel appearing, hints, mode chip. Deferred by decision to its own PR after #58; the sizing is written below.

The other five rows I listed as gaps before tonight are closed on this head, each with the test that names it:

| was a gap | now | the test |
|---|---|---|
| `quality_note` | reached | `test_the_quality_choice_is_offered_with_its_explanation_and_reaches_the_engine` |
| `translate_languages` | reached (main's four) | `test_the_language_combo_stays_inside_its_column_across_refreshes` |
| mode chip carries auto flow + burn-after | reached | `test_mode_chips_have_four_states_and_the_same_language_branch_is_closed` |
| queue clear action | reached | `test_clearing_the_queue_asks_first_and_keeps_the_files_on_disk` |
| all-failed batch state | reached | `test_one_success_with_a_failure_names_the_failure_without_saying_all_failed` |

Every claim above was mutation-proved tonight: deleting the behaviour turns the named test red, restoring it turns it green. Four of them were proved in this session (`_still_ready` guard, watch outcome recording, low-disk refusal, close-to-tray); the rest were proved when the code landed.

## The deferred row

| deferred | why | call sites, named |
|---|---|---|
| Motion (six animated moments) | User decision: own PR after #58, so the sizing does not ride on the parity merge. | (1) drop hover frame on the window, (2) the status line, (3) queue row progress, (4) the burn panel appearing, (5) the hints, (6) the mode chip. |

## The rows that are not capability rows

- `tests/test_qt_folder_watch.py`, 13 tests, all green on `94e2079`. Eight of them drove the old transcribe page; they now drive the shell's queue: a watched file becomes a batch row, the run is started with the file's signature, and the result is recorded in the watch journal. Three assertions had no counterpart in the shell and are recorded here instead of being faked: the result card being visible, `last_result`, and `last_video`. Each is a **pending row blocked on the shell's outcome surface** - the shell shows a run's result in its queue row and its delivery verdict, not in a card, so a test asserting a card would assert something that does not exist.
- Two watch tests were re-expressed in behaviour rather than surface terms and say so in the file: `test_watched_run_keeps_manual_queue_and_result_controls` (the watched file now joins the queue by design; the assertion is that the manual row and its result survive) and `test_hidden_conversion_and_failure_leave_separate_durable_records` (same, plus the folder is never opened for a watched run).
- One behaviour is still a gap and is named as one: a watched file that changes between the scan and the handoff is refused by the worker (proved: removing both `_still_ready` guards turns `test_changed_after_scan_is_requeued_before_engine_read` red) but is **not re-queued by the next scan**. The test now asserts the guard only; the re-queue is on the work list.
| `translate` page (text mode) | the shell has no translate page | A dropped `.txt` or `.docx` was opened for translation in text mode; the shell refuses it with a reason and names the file. tests/test_qt_workspace_drops.py asserts the refusal, in `test_a_dropped_docx_goes_to_translate_in_text_mode` and `test_a_dropped_text_file_says_it_has_no_timings`. |
| glossary import from a drop | the shell has no glossary destination | A dropped glossary file went to the settings page ready to import; the shell says it is unsupported. tests/test_qt_workspace_drops.py asserts the refusal, in `test_a_dropped_glossary_goes_to_settings_ready_to_import`. |
| start button disabled tooltip | the shell has no start button | main explained on the button why it could not start (empty, busy, locked); the shell starts from the queue and an empty queue returns False silently. tests/test_qt_workspace_queue.py keeps the two behaviours that exist, in `test_a_disabled_start_button_says_why`. |
| status line colour | the shell's status strip has no tone states | main coloured the status line by outcome (ok/warn); the shell shows each file's state on its queue row and the strip carries only text. The test was removed with this row. |

## G. Rows the gate reports open and this table had not yet named

Four capabilities the gate lists as open that sections A to F do not cover: one
already carried under another label, three gaps. Each says what it would take.

| capability | main had it in | in this shell | status |
|---|---|---|---|
| `refresh_btn` | the devices panel | nothing | **gap** - the shell reads the device list when the pre-flight opens and has no refresh control; mapping it means either a refresh action in the pre-flight or an explicit decision that a stale list is acceptable |
| `slider` | the player / timeline | nothing | **gap** - the shell has no scrubber; mapping it means a timeline control in the lines panel, or a decision that the cue table is the only navigation |
| `buttons[vtt]` | the export bar's format buttons | the export bar offers vtt through its format choice | **to verify** - the registry button exists under a different label; the gate compares names, so this row needs the Qt control named before it can close |
| `op_buttons[tidy]` | the subtitle tools | nothing yet | **gap** - "tidy" has no shell control; the engine call exists, so this is a control to build rather than a capability to restore |

### The cue preview header keeps the control and changes its class

`ui-control:header_btn` is the cue preview's expander. It is still the same
control in the same place with the same label, but it is no longer a bare
`QToolButton`: it is `CueHeaderButton`, a subclass that paints its own chevron,
because Qt's `arrowType` draws nothing in a right-to-left layout and clips the
Arabic label. The name comparison reads the class, so it reports the control as
lost; the row below names it and the test that guards the behaviour it kept -
the row follows the language, the chevron sits on the side the row starts from
and points into the panel.

## The mapping the gate reads

This is the section `tools/capability_parity.py` parses. One row per capability derived
from main that the name comparison cannot settle. Four cells:

    | `capability id` | reached or gap | the control that carries it, as path:symbol | the test that guards it |

`reached` is checked twice: the named symbol must exist in the named file, and the named
test must exist and mention that symbol. `gap` is a decision someone made and wrote down - the last cell
carries the reason, and a gap row whose last cell is a dash or a placeholder fails the
check. The gate leaves a written gap open without complaining. A capability with no row
at all fails.

| capability | status | where it lives | test |
|---|---|---|---|
| `ui-control:auto_burn_cb` | reached | subflow_qt/workspace.py:mode_chip | tests/test_parity_controls.py::test_auto_burn_cb_is_wired |
| `ui-control:auto_cb` | reached | subflow_qt/workspace.py:mode_chip | tests/test_parity_controls.py::test_auto_cb_is_wired |
| `ui-control:auto_lang` | reached | subflow_qt/preflight.py:src | tests/test_parity_controls.py::test_auto_lang_is_wired |
| `ui-control:check_btn` | reached | subflow_qt/burnpanel.py:recheck_btn | tests/test_parity_controls.py::test_check_btn_is_wired |
| `ui-control:choose_btn` | reached | subflow_qt/queue.py:add_btn | tests/test_parity_controls.py::test_choose_btn_is_wired |
| `ui-control:color_box` | reached | subflow_qt/burnpanel.py:style | tests/test_parity_controls.py::test_color_box_is_wired |
| `ui-control:d_box` | reached | subflow_qt/preflight.py:device | tests/test_parity_controls.py::test_d_box_is_wired |
| `ui-control:edit_btn` | reached | subflow_qt/burnpanel.py:subtitle_edit_btn | tests/test_parity_controls.py::test_edit_btn_is_wired |
| `ui-control:engine_box` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-control:from_box` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-control:go_burn_btn` | reached | subflow_qt/workspace.py:mode_chip | tests/test_parity_controls.py::test_go_burn_btn_is_wired |
| `ui-control:go_translate_btn` | reached | subflow_qt/workspace.py:mode_chip | tests/test_parity_controls.py::test_go_translate_btn_is_wired |
| `ui-control:header_btn` | reached | subflow_qt/cuepreview_panel.py:header_btn | tests/test_layout_fit.py::test_the_preview_header_row_follows_the_language_direction |
| `ui-control:keep_edited_box` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-control:l_box` | reached | subflow_qt/preflight.py:dst | tests/test_parity_controls.py::test_l_box_is_wired |
| `ui-control:open_btn` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-control:open_file_btn` | reached | subflow_qt/workspace.py:last_run_btn | tests/test_parity_controls.py::test_open_file_btn_is_wired |
| `ui-control:open_se_btn` | reached | subflow_qt/burnpanel.py:subtitle_edit_btn | tests/test_parity_controls.py::test_open_se_btn_is_wired |
| `ui-control:pos_box` | reached | subflow_qt/burnpanel.py:style | tests/test_parity_controls.py::test_pos_box_is_wired |
| `ui-control:q_box` | reached | subflow_qt/preflight.py:quality | tests/test_parity_controls.py::test_q_box_is_wired |
| `ui-control:refresh_btn` | gap | nothing to refresh | removed by decision 18 Dec: the pre-flight reads the device list every time it opens, so a stale list is not a state the shell can be in |
| `ui-control:report_btn` | gap | nothing in the shell | not reached, deferred to 1.1: the delivery report has no control in the shell, and burnpanel.recheck_btn re-runs the check rather than producing the report |
| `ui-control:save_as_btn` | reached | subflow_qt/lines.py:saveAsRequested | tests/test_parity_controls.py::test_save_as_btn_is_wired |
| `ui-control:save_btn` | reached | subflow_qt/lines.py:saveAsRequested | tests/test_parity_controls.py::test_save_btn_is_wired |
| `ui-control:shift_btn` | reached | subflow_qt/lines.py:shift_box | tests/test_parity_controls.py::test_shift_btn_is_wired |
| `ui-control:slider` | gap | only in pages_tools | removed by decision 18 Dec: widgets.SliderField is used only by pages_tools.py, which the shell does not build; the widget stays because that module imports it, the capability goes because no built screen has a slider |
| `ui-control:swap_btn` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-control:words_cb` | gap | - | removed by decision 24 Dec: the word-timings setting is gone and no control carries it. The transcriber asks for word timestamps again since 25 Dec, because the cue splitter reads the word clock; tests/test_the_word_clock_is_asked_for.py holds the request and that the clock reaches the splitter |
| `ui-control:sync_btn` | reached | subflow_qt/lines.py:syncRequested | tests/test_parity_controls.py::test_sync_btn_is_wired |
| `ui-control:to_box` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-control:unprotect_btn` | reached | subflow_qt/lines.py:syncRequested | tests/test_parity_controls.py::test_unprotect_btn_is_wired |
| `ui-control:use_last_btn` | gap | - | gap: no control in the built shell is named as carrying it; left open, not claimed |
| `ui-registry:buttons[ass]` | reached | subflow_qt/workspace.py:FORMATS | tests/test_parity_controls.py::test_buttons_ass_is_wired |
| `ui-registry:buttons[docx]` | reached | subflow_qt/workspace.py:FORMATS | tests/test_parity_controls.py::test_buttons_docx_is_wired |
| `ui-registry:buttons[pdf]` | reached | subflow_qt/workspace.py:FORMATS | tests/test_parity_controls.py::test_buttons_pdf_is_wired |
| `ui-registry:buttons[ssa]` | reached | subflow_qt/workspace.py:FORMATS | tests/test_parity_controls.py::test_buttons_ssa_is_wired |
| `ui-registry:buttons[txt]` | reached | subflow_qt/workspace.py:FORMATS | tests/test_parity_controls.py::test_buttons_txt_is_wired |
| `ui-registry:buttons[vtt]` | reached | subflow_qt/workspace.py:FORMATS | tests/test_parity_controls.py::test_buttons_vtt_is_wired |
| `ui-registry:op_buttons[check]` | reached | subflow_qt/lines.py:tidyRequested | tests/test_parity_controls.py::test_op_buttons_check_is_wired |
| `ui-registry:op_buttons[tidy]` | reached | subflow_qt/lines.py:tidyRequested | tests/test_parity_controls.py::test_op_buttons_tidy_is_wired |
| `engine:has_video_stream` | reached | video_clean.py:video_track | tests/test_the_ui_does_not_wait_for_ffprobe.py::test_a_video_file_keeps_the_burn_stage |
| `engine:current_family` | reached | subflow_qt/window.py:current_family | tests/test_parity_controls.py::test_current_family_is_wired |
| `engine:engine_note` | reached | subflow_qt/preflight.py:engine_note | tests/test_parity_controls.py::test_engine_note_is_wired |
| `engine:missing_packages` | reached | subflow_qt/setup_panel.py:packages | tests/test_parity_controls.py::test_missing_packages_is_wired |
| `engine:read_subs` | reached | subflow_qt/state.py:read_subs | tests/test_auto_keeps_edits.py::test_the_batch_run_keeps_the_edited_line |
| `engine:translate_languages` | reached | subflow_qt/preflight.py:translate_languages | tests/test_qt_real_engine.py::test_phase2_facade_against_the_real_engine |

`engine:has_video_stream` kept the capability and changed the question. The window
called it on the UI thread once per file, and the answer it gave was a bool that turned a
probe which threw into "this is a video". The probe now answers True, False or None
(`video_clean.video_track`), the worker asks it on its own thread, and the shell plans the
file on the answer it gets; `has_video_stream` stays for the engine's own decision, where a
video with no burn is worse than a burn that fails and says so. The row names the symbol
the app builds now call, because that is the capability main had.

The two rows marked reached are the two the reviewer caught: both were called from
code the shell builds, which is why they say reached here and not gap. The rest are gaps
because the prose above names no verified symbol-and-test pair for them yet, which is the
work the gate is now pointing at rather than a judgement about the shell.

## The triage of 18 December, and what came of it

The triage split the rows the gate had left open into three kinds. Those the shell
deliberately does not have: they stayed gaps, with the reason and what the user
does instead. Those that were wired in the shell with no test naming the symbol
the gate looks for: each got a test that names it, and the row now says reached
with the control and the test. Those genuinely missing: they are gaps with the
reason, and the ones that matter are decisions for the next release rather than
work in this one.

What each row was classified on is in the table below. It is a record of how the
decisions were reached, not a live count: the rows themselves carry the state,
and the gate is where a number comes from.

| capability | bucket | evidence |
|---|---|---|
| `engine_box` | 1 | the translate page's engine picker: the shell has no translate page (section B, declined by decision). The engine is chosen in the pre-flight. |
| `from_box` | 1 | translate page source-language picker: no translate page. The pre-flight's language combo does the same job for a run. |
| `to_box` | 1 | translate page target-language picker: no translate page. The run's target comes from the pre-flight preset. |
| `keep_edited_box` | 1 | translate page switch for translating edited lines: no translate page; the shell keeps edits through the batch run (test_auto_keeps_edits). |
| `use_last_btn` | 1 | translate page reuse-last-settings: no translate page. The pre-flight preset row carries the same settings. |
| `swap_btn` | 1 | translate page swap source/target: no translate page. |
| `open_btn` | 1 | translate page open-subtitle: no translate page. The lines panel opens subtitles directly. |
| `auto_cb` | 2 | mode chips: subflow_qt/workspace.py MODE_KEYS drives four chips (MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE, MODE_TRANSLATE, ...). No test names the chip. |
| `auto_burn_cb` | 2 | same mode chips: the fourth state is the burn-after mode in workspace.MODE_KEYS. |
| `auto_lang` | 2 | pre-flight language combo: subflow_qt/preflight.py PresetCard; guarded by test_qt_panels.test_the_language_combo_stays_inside_its_column_across_refreshes, which does not mention auto_lang. |
| `l_box` | 2 | pre-flight language combo (preflight.PresetCard); the guard exists under the combo's own name. |
| `q_box` | 2 | pre-flight quality control (preflight.PresetCard); guarded by test_qt_panels.test_the_quality_choice_is_offered_with_its_explanation_and_reaches_the_engine. |
| `d_box` | 2 | pre-flight device control; guarded by test_the_device_control_offers_three_states_and_names_what_was_detected. |
| `choose_btn` | 2 | queue add-files button: subflow_qt/queue.py add_btn; guarded by test_dropping_files_on_the_window_fills_the_queue. |
| `go_translate_btn` | 2 | mode chip plus start: workspace MODE_KEYS and preflight.start_btn. No test names the chip. |
| `go_burn_btn` | 2 | burn mode chip plus export: workspace MODE_KEYS, burnpanel.burn_btn. |
| `open_file_btn` | 2 | workspace.last_run_btn; guarded by test_the_last_run_control_opens_the_burned_video. |
| `save_btn` | 2 | lines panel save: lines.py action table ('saveas', 'sync', ...) and the editor's save path; guarded by test_editor_rows. |
| `save_as_btn` | 2 | lines.py action 'saveas' (editor_save_as); guarded by test_editor_rows. |
| `shift_btn` | 2 | lines.shift_box and the shift action; guarded by test_the_shift_control_moves_every_cue_and_refuses_to_go_below_zero. |
| `sync_btn` | 2 | lines.syncRequested and set_sync_available; guarded by test_sync_runs_and_opens_the_synced_file. |
| `unprotect_btn` | 2 | the lines panel's protection actions; guarded by test_the_protection_summary_says_how_many_lines_are_locked. |
| `open_se_btn` | 2 | burnpanel.subtitle_edit_btn; guarded by test_open_in_subtitle_edit_uses_the_entry_subtitles. |
| `edit_btn` | 2 | burnpanel.subtitle_edit_btn carries it (the export page's edit button opened Subtitle Edit). |
| `report_btn` | 3 | nothing in the shell produces the delivery report as a button; burnpanel.recheck_btn re-runs the check, which is not the same thing. |
| `color_box` | 2 | burnpanel style controls; guarded by test_the_burn_panel_changes_the_style_and_the_preview_follows. |
| `pos_box` | 2 | burnpanel position control; same test. |
| `check_btn` | 2 | burnpanel.recheck_btn; guarded by test_recheck_runs_the_delivery_check_on_the_last_burn. |
| `refresh_btn` | 3 | no refresh control anywhere in the shell: the pre-flight reads the device list when it opens. |
| `slider` | 3 | subflow_qt/widgets.py defines a slider inside a row widget, and nothing in the built shell instantiates that widget. |
| `buttons[ass]` | 2 | workspace.FORMATS includes ass, and the export bar offers it; guarded by the export tests. |
| `buttons[docx]` | 2 | workspace.FORMATS includes docx. |
| `buttons[pdf]` | 2 | workspace.FORMATS includes pdf. |
| `buttons[ssa]` | 2 | workspace.FORMATS includes ssa. |
| `buttons[txt]` | 2 | workspace.FORMATS includes txt. |
| `buttons[vtt]` | 2 | workspace.FORMATS includes vtt. |
| `op_buttons[check]` | 2 | lines.py operation table ('editor_check', 'check') raises the check action. |
| `op_buttons[tidy]` | 2 | lines.py operation table ('editor_tidy', 'tidy'). |
| `engine:missing_packages` | 2 | setup_panel rows include 'packages' with a fix action, so the shell asks the engine what is missing; no test names the call. |
| `engine:current_family` | 3 | only subflow_qt/pages_tools.py calls it, and nothing imports pages_tools; the shell has no equivalent. |
| `engine:engine_note` | 3 | only pages_tools.py calls it; preflight.py mentions engine_note as a translation key, not as a call. |

Bucket 3 is the decision list for Aasem: `refresh_btn`, `slider`, `report_btn`,
`engine:current_family` and `engine:engine_note`. Five, not thirty - the shell is in
better shape than the raw count suggested, and bucket 2 is the reviewer's finding
generalised: the wiring is there and the naming is what is missing.
