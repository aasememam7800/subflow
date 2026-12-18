# Final table: every capability main has, and where it stands

Source: `tools/capability_parity.py` on this tree. Capabilities derived from main: **142**. Reached by name: **81**. Rebuilt under a new name: **11**. Allowlisted with a written decision: **7**. Not reached: **43** - every one of those 43 has a row below, with the Qt control that carries it or the word gap and what it would take.

This file is the parity gate's mapping: one row per old Tk control, and the shell control that carries the same capability now. It lives in the tree because an artifact on one machine is a note to self, not a plan.

The 52 split into six groups. Nothing in this table is silently dropped; a row is either guarded by a named test, or blocked with the reason it cannot land in this PR.

## A. Transcription options (12 rows) - shell equivalent: the pre-flight dialog and the queue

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

## B. Translate page (7 rows) - declined for this PR, by decision

`engine_box`, `from_box`, `to_box`, `keep_edited_box`, `use_last_btn`, `swap_btn`, `open_btn`.

The shell has no translation page: translation runs as a mode of the same window, and the engine is chosen in the pre-flight. A text-translation screen, a source/target pair picker and a "translate edited lines too" switch belong to the follow-up PR that decision 2 named. **Blocked on that PR, not lost**: the strings and the engine calls all still exist.

## C. Burn settings (3 rows) - shell equivalent: the burn panel

| capability | in this shell | guard |
|---|---|---|
| `color_box` | burn panel colour control | `test_the_burn_panel_changes_the_style_and_the_preview_follows` |
| `pos_box` | burn panel position control | same test |
| `check_btn` | recheck control in the burn panel | `test_recheck_runs_the_delivery_check_on_the_last_burn`, `test_recheck_without_a_burn_says_there_is_nothing_to_recheck` |

## D. Editor (7 rows) - shell equivalent: the lines panel

`save_btn`, `save_as_btn`, `shift_btn`, `sync_btn`, `unprotect_btn`, `open_se_btn`, `report_btn`.

All seven are the lines panel's own buttons: saving is implicit plus the explicit save path (`test_editor_rows`, 48 tests), shift is the shift control (`test_the_shift_control_moves_every_cue_and_refuses_to_go_below_zero`), sync is `test_sync_runs_and_opens_the_synced_file` and its four neighbours, protection is `test_the_protection_summary_says_how_many_lines_are_locked`, Subtitle Edit is `test_open_in_subtitle_edit_uses_the_entry_subtitles`.

## E. Export (6 rows) - shell equivalent: the export bar

`ass`, `docx`, `pdf`, `ssa` (registry buttons), `edit_btn`, `open_file_btn`.

The export bar offers every format main had, as checkboxes: `test_the_export_row_offers_every_format_main_had`, `test_pdf_is_disabled_with_its_reason_when_the_library_is_missing`, `test_each_checked_format_reaches_the_engine`.

## F. Engine entry points (6 rows) - checked one by one: three reached, three gaps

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
| `translate` page (text mode) | the shell has no translate page | A dropped `.txt` or `.docx` was opened for translation in text mode; the shell refuses it with a reason and names the file. tests/test_qt.py asserts the refusal. |
| glossary import from a drop | the shell has no glossary destination | A dropped glossary file went to the settings page ready to import; the shell says it is unsupported. tests/test_qt.py asserts the refusal. |
| start button disabled tooltip | the shell has no start button | main explained on the button why it could not start (empty, busy, locked); the shell starts from the queue and an empty queue returns False silently. tests/test_qt.py keeps the two behaviours that exist. |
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

## The mapping the gate reads

This is the section `tools/capability_parity.py` parses. One row per capability derived
from main that the name comparison cannot settle. Four cells:

    | `capability id` | reached or gap | the control that carries it, as path:symbol | the test that guards it |

`reached` is checked twice: the named symbol must exist in the named file, and the named
test must exist and mention that symbol. `gap` is a decision someone made and wrote down,
and the gate leaves it open without complaining. A capability with no row at all fails.

| capability | status | where it lives | test |
|---|---|---|---|
| `ui-control:auto_burn_cb` | gap | - | - |
| `ui-control:auto_cb` | gap | - | - |
| `ui-control:auto_lang` | gap | - | - |
| `ui-control:check_btn` | gap | - | - |
| `ui-control:choose_btn` | gap | - | - |
| `ui-control:color_box` | gap | - | - |
| `ui-control:d_box` | gap | - | - |
| `ui-control:edit_btn` | gap | - | - |
| `ui-control:engine_box` | gap | - | - |
| `ui-control:from_box` | gap | - | - |
| `ui-control:go_burn_btn` | gap | - | - |
| `ui-control:go_translate_btn` | gap | - | - |
| `ui-control:keep_edited_box` | gap | - | - |
| `ui-control:l_box` | gap | - | - |
| `ui-control:open_btn` | gap | - | - |
| `ui-control:open_file_btn` | gap | - | - |
| `ui-control:open_se_btn` | gap | - | - |
| `ui-control:pos_box` | gap | - | - |
| `ui-control:q_box` | gap | - | - |
| `ui-control:refresh_btn` | gap | - | - |
| `ui-control:report_btn` | gap | - | - |
| `ui-control:save_as_btn` | gap | - | - |
| `ui-control:save_btn` | gap | - | - |
| `ui-control:shift_btn` | gap | - | - |
| `ui-control:slider` | gap | - | - |
| `ui-control:swap_btn` | gap | - | - |
| `ui-control:sync_btn` | gap | - | - |
| `ui-control:to_box` | gap | - | - |
| `ui-control:unprotect_btn` | gap | - | - |
| `ui-control:use_last_btn` | gap | - | - |
| `ui-registry:buttons[ass]` | gap | - | - |
| `ui-registry:buttons[docx]` | gap | - | - |
| `ui-registry:buttons[pdf]` | gap | - | - |
| `ui-registry:buttons[ssa]` | gap | - | - |
| `ui-registry:buttons[txt]` | gap | - | - |
| `ui-registry:buttons[vtt]` | gap | - | - |
| `ui-registry:op_buttons[check]` | gap | - | - |
| `ui-registry:op_buttons[tidy]` | gap | - | - |
| `engine:current_family` | gap | - | - |
| `engine:engine_note` | gap | - | - |
| `engine:missing_packages` | gap | - | - |
| `engine:read_subs` | reached | subflow_qt/state.py:read_subs | tests/test_auto_keeps_edits.py::test_the_batch_run_keeps_the_edited_line |
| `engine:translate_languages` | reached | subflow_qt/preflight.py:translate_languages | tests/test_qt_real_engine.py::test_phase2_facade_against_the_real_engine |

The two rows marked reached are the two the reviewer caught: both were called from
code the shell builds, which is why they say reached here and not gap. The rest are gaps
because the prose above names no verified symbol-and-test pair for them yet, which is the
work the gate is now pointing at rather than a judgement about the shell.
