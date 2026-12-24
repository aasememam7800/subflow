# -*- coding: utf-8 -*-
"""اختبارات نوافذ الشاشة الواحدة: قبل البدء، أسلوب الحرق، شريط الأدوات، السجل، والقالب."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtCore, QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt.preflight import PreflightDialog  # noqa: E402
from subflow_qt.state import (MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE,  # noqa: E402
                              MODE_TRANSCRIBE_TRANSLATE_BURN)
from subflow_qt.window import MainWindow  # noqa: E402
from test_qt import FakeEngine, make_srt, make_video, wait_until  # noqa: E402
from qt_teardown import destroy  # noqa: E402


class PanelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, lang="ar", settings=None):
        i18n.set_language(lang)
        engine = FakeEngine()
        values = engine.load_settings() if settings is None else settings
        values["ui_language"] = lang
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        window.apply_direction()
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        return engine, window

    def with_files(self, window, count=3):
        folder = tempfile.mkdtemp()
        paths = [make_video(folder, "clip%d.mp4" % index) for index in range(count)]
        window.add_paths(paths)
        for entry in window.batch.files:
            entry.duration = 760.0
            entry.expected = 950.0
        window.batch.changed.emit()
        return paths

    # ---------- قبل البدء ----------
    def test_preflight_lists_every_file_with_its_own_row(self):
        engine, window = self.make()
        self.with_files(window, 3)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        self.assertEqual(dialog.table.rowCount(), 3)
        self.assertIn("3", dialog.total.text())
        self.assertIn("0:38:00", dialog.total.text())        # 3 × 12:40
        self.assertIn("0:47:30", dialog.foot_note.text())    # الوقت المتوقع للدفعة
        self.assertIn("Whisper", dialog.foot_note.text())

    def test_a_per_file_language_override_reaches_the_worker_settings(self):
        engine, window = self.make()
        self.with_files(window, 2)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        box = dialog.table.cellWidget(1, 2)
        index = box.findData("en")
        box.setCurrentIndex(index)
        self.assertEqual(window.batch.files[1].language, "en")
        window.batch.files[0].srt = make_srt(None, "one.srt", lines=1)
        dialog._start()
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertEqual(engine.calls[1][1].get("language"), "en")

    def test_the_language_combo_stays_inside_its_column_across_refreshes(self):
        engine, window = self.make()
        self.with_files(window, 3)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        dialog.resize(900, 640)
        dialog.show()
        for _ in range(3):
            self.app.processEvents()
        # التحديث التاني كان بيعمل قوايم جديدة ويسيب القديمة معلّقة في الـ viewport،
        # فكانت بتترسم فوق عمود «الوقت المتوقع»
        dialog.refresh()
        for _ in range(3):
            self.app.processEvents()
        table = dialog.table
        cells = {table.cellWidget(row, 2) for row in range(table.rowCount())}
        for child in table.viewport().findChildren(QtWidgets.QComboBox):
            self.assertIn(child, cells)
        for row in range(table.rowCount()):
            box = table.cellWidget(row, 2)
            left = table.columnViewportPosition(2)
            self.assertGreaterEqual(box.geometry().left(), left)
            self.assertLessEqual(box.geometry().right(), left + table.columnWidth(2))
            expected = table.visualItemRect(table.item(row, 3))
            self.assertLessEqual(expected.right(), box.geometry().left())

    def test_mode_chips_have_four_states_and_the_same_language_branch_is_closed(self):
        engine, window = self.make()
        self.with_files(window, 1)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        # أربع حالات: تفريغ، +ترجمة، +ترجمة+حرق، ترجمة بس
        self.assertEqual(len(dialog.modes.buttons), 4)
        self.assertTrue(dialog.modes.buttons[MODE_TRANSCRIBE_TRANSLATE].isEnabled())
        window.batch.preset.dst = window.batch.preset.src
        dialog._sync_modes()
        self.assertFalse(dialog.modes.buttons[MODE_TRANSCRIBE_TRANSLATE].isEnabled())
        self.assertFalse(dialog.modes.buttons[MODE_TRANSCRIBE_TRANSLATE_BURN].isEnabled())
        self.assertEqual(dialog.modes.mode, MODE_TRANSCRIBE)
        self.assertIn("عربي", dialog.modes.hint.text())
        # الفرع المفتوح: «نسخ فقط» بيشرح نفسه بدل ما يسيب شرح المحركات المجانية
        window.batch.preset.dst = "en"
        dialog._sync_modes()
        dialog.modes.select(MODE_TRANSCRIBE)
        from subflow_qt.strings import tr as _tr
        self.assertEqual(dialog.modes.hint.text(), _tr("mode_note_copy_only"))
        dialog.modes.select(MODE_TRANSCRIBE_TRANSLATE)
        self.assertIn("مجان", dialog.modes.hint.text())      # شرح المحركات المجانية

    def test_the_preflight_says_edits_are_kept_before_a_translation(self):
        """قبل ما الترجمة تبدأ: «فيه سطور من تعديلك وهتتحمي» — مش بعدها."""
        from subflow_qt.strings import tr as _tr
        from subflow_qt.state import MODE_TRANSCRIBE, MODE_TRANSLATE
        engine, window = self.make()
        self.with_files(window, 1)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        dialog.set_protected_lines(3, "clip.srt")
        dialog.modes.select(MODE_TRANSCRIBE)
        self.assertTrue(dialog.kept_note.isHidden())
        dialog.modes.select(MODE_TRANSLATE)
        self.assertFalse(dialog.kept_note.isHidden())
        self.assertIn("clip.srt", dialog.kept_note.text())
        self.assertIn("3", dialog.kept_note.text())
        self.assertEqual(dialog.kept_note.text(),
                         _tr("translate_keep_edits") % ("clip.srt", 3))
        dialog.set_protected_lines(0, "")
        self.assertTrue(dialog.kept_note.isHidden())

    def _setup_panel(self, rows, cached=False, demucs=False):
        from subflow_qt.setup_panel import SetupPanel

        class StubEngine(object):
            QUALITIES = [("small", "small")]

            def check_status(self):
                return [dict(row) for row in rows]

            def model_cached(self, quality):
                return cached

            def model_sizes(self):
                return {"small": 464}

            def demucs_available(self):
                return demucs

            def cuda_available(self):
                return False

        panel = SetupPanel(StubEngine(), {"quality": "small", "ui_language": "en"})
        self.addCleanup(destroy, panel)
        return panel

    def test_ready_is_only_where_the_tool_actually_ran(self):
        """«جاهز» لما الأداة ردّت فعلًا، و«موجود» لما الفحص بصّ على الملف بس."""
        i18n.set_language("en")
        panel = self._setup_panel(
            [{"key": "ffmpeg", "label": "ffmpeg", "value": "ffmpeg version 6.1 | ffprobe version 6.1",
              "state": "ok"}],
            cached=True, demucs=True)
        self.assertEqual(panel.rows["ffmpeg"]["state"].text(), "Ready")
        self.assertIn("ffmpeg version 6.1", panel.rows["ffmpeg"]["note"].text())
        self.assertEqual(panel.rows["packages"]["state"].text(), "Found")
        self.assertEqual(panel.rows["model"]["state"].text(), "Found")
        self.assertIn("not been loaded", panel.rows["model"]["note"].text())
        self.assertEqual(panel.rows["demucs"]["state"].text(), "Ready")
        self.assertIn("separation ran", panel.rows["demucs"]["note"].text())

    def test_a_tool_that_does_not_answer_is_not_called_ready(self):
        i18n.set_language("en")
        panel = self._setup_panel(
            [{"key": "ffmpeg", "label": "ffmpeg", "value": "ffmpeg, ffprobe", "state": "missing"}])
        self.assertEqual(panel.rows["ffmpeg"]["state"].text(), "Missing")
        self.assertIn("ffmpeg, ffprobe", panel.rows["ffmpeg"]["note"].text())

    def test_a_queued_video_and_a_standalone_srt_keep_the_term_the_edit_and_the_block(self):
        """الاختبار الحاسم: مدخل فيديو ومدخل ترجمة لوحده، نفس الاسم المعتمد.

        الاتنين لازم يستخدموا الاسم المعتمد من القاموس العام، والاتنين لازم
        يسيبوا السطر المعدّل بإيد المستخدم، والاتنين لازم يقولوا إن فيه سطر
        محمي اتصدّ (أصله اتغيّر) بدل ما يعدّي في صمت.
        """
        import engine as engine_module
        import translate
        from subflow_qt.window import MainWindow  # noqa: F401  (shell is built below)

        folder = tempfile.mkdtemp()
        out = os.path.join(folder, "out")
        os.makedirs(out, exist_ok=True)
        old_out = engine_module._vc.OUT_DIR
        old_data = engine_module._vc.APP_DATA
        engine_module._vc.OUT_DIR = out
        engine_module._vc.APP_DATA = os.path.join(folder, "app")
        os.makedirs(engine_module._vc.APP_DATA, exist_ok=True)
        engine_module._TM_HANDLE[:] = []
        self.addCleanup(setattr, engine_module._vc, "OUT_DIR", old_out)
        self.addCleanup(setattr, engine_module._vc, "APP_DATA", old_data)
        self.addCleanup(engine_module._TM_HANDLE.clear)

        def fake_rows(models_dir, src_lang, dst, rows, engine="", progress=None,
                      cancel=None, log=None):
            # المحرك بيعيد النص متغيّر الشكل، والاسم المعتمد لازم يرجع من الحماية.
            # العلامة عربي عشان بوابة الحروف الجديدة (main) ما ترفضش الناتج:
            # هدف عربي وناتج لاتيني = wrong_script، وده مش اللي بنختبره هنا.
            return [[row[0], row[1], "آلة: " + row[2]] for row in rows]

        original_rows = translate.translate_rows
        translate.translate_rows = fake_rows
        self.addCleanup(setattr, translate, "translate_rows", original_rows)

        engine, window = self.make(lang="en")
        engine.parse_glossary = engine_module.parse_glossary
        engine.parse_corrections = engine_module.parse_corrections
        engine.translate_file = engine_module.translate_file
        engine.merge_kept_edits = engine_module.merge_kept_edits
        engine.last_merge_report = engine_module.last_merge_report
        engine.last_translate_report = engine_module.last_translate_report
        engine.log = engine_module.log
        engine.log_exception = engine_module.log_exception
        window.settings["glossary_text"] = "Ahmed=أحمد"

        def prepare(name, source_lines, blocked):
            source = make_srt(folder, name + ".srt", lines=len(source_lines))
            with open(source, "w", encoding="utf-8") as handle:
                for index, text in enumerate(source_lines):
                    handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                                 % (index + 1, index, index + 1, text))
            target = os.path.join(out, name + "_ar.srt")
            with open(target, "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nواحد\n\n"
                             "2\n00:00:01,000 --> 00:00:02,000\nاتنين بإيدي\n\n"
                             "3\n00:00:02,000 --> 00:00:03,000\nتلاتة\n")
            import editor_document as ed
            document = ed.record_translation(
                [[0.0, 1.0, "واحد"], [1.0, 2.0, "اتنين"], [2.0, 3.0, "تلاتة"]],
                [[0.0, 1.0, source_lines[0]], [1.0, 2.0, source_lines[1]],
                 [2.0, 3.0, source_lines[2]]],
                source_file=source, target_lang="ar", target_file=target)
            document.set_text(1, "اتنين بإيدي")
            ed.save_sidecar(document, target)
            if blocked:
                # أصل السطر المحمي اتغيّر بعد ما المستخدم عدّله
                with open(source, "w", encoding="utf-8") as handle:
                    for index, text in enumerate(source_lines):
                        changed = text + " CHANGED" if index == 1 else text
                        handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                                     % (index + 1, index, index + 1, changed))
            return source

        def run(entry):
            source = window._subtitle_for(entry)
            value = window.engine.translate_file(
                source, "en", "ar", "argos", lambda *a: None, None,
                **window._translate_options())
            merged = window._merged_translation(value, source, "ar")
            window._translated(entry, merged)
            return engine.last_merge_report()

        video_source = prepare("movie", ["Hello Ahmed", "World now", "Third line"], blocked=False)
        srt_source = prepare("clip", ["Hello Ahmed", "World now", "Third line"], blocked=True)
        video = make_video(folder, "movie.mp4")
        window.add_paths([video])
        window.add_paths([srt_source])
        self.assertEqual(len(window.batch.files), 2)
        video_entry, srt_entry = window.batch.files
        video_entry.srt = video_source
        self.assertEqual(srt_entry.srt, srt_source)     # ترجمة لوحدها في الطابور

        first = run(video_entry)
        second = run(srt_entry)

        for entry, report in ((video_entry, first), (srt_entry, second)):
            rows = [row[2] for row in engine_module._subtitles.read_subs(entry.translated)]
            self.assertIn("أحمد", " ".join(rows))       # الاسم المعتمد في الاتنين
            self.assertIn("اتنين بإيدي", rows)           # والسطر المعدّل اتحفظ
        self.assertEqual(first.get("kept"), 1)
        self.assertEqual(first.get("stale") or 0, 0)
        self.assertEqual(second.get("stale"), 1)        # السطر المحمي اتصدّ
        self.assertEqual(second.get("kept") or 0, 0)
        # والصدّ اتقال على الشاشة، مش في السجل بس
        self.assertIn("1", window.workspace.lines.strip_text.text())

    def test_the_preflight_says_why_the_engine_cannot_run_and_refuses_with_it(self):
        """سببان مختلفان: زوج مفيش له مسار، ومفتاح محفوظ ما اتقراش."""
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "clip.mp4")])
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        started = []
        dialog.startRequested.connect(lambda: started.append(1))

        engine.engine_note = lambda name, settings, src, dst: (
            "no_route" if (src, dst) == ("en", "ar") else "")
        engine.engine_blocker = lambda name, settings, src, dst: (
            "no_route" if (src, dst) == ("en", "ar") else "")
        card = dialog.preset_card
        card.src.setCurrentIndex(card.src.findData("en"))
        card.dst.setCurrentIndex(card.dst.findData("ar"))
        card._refresh_engine_reason()
        self.assertIn("offline route", dialog.preset_card.engine_reason.text())
        self.assertTrue(dialog.preset_card.engine_reason.isVisible() or not dialog.isVisible())
        dialog._start()
        self.assertEqual(started, [])          # ما بدأش، ولسه مفتوح
        self.assertIn("offline route", dialog.preset_card.engine_reason.text())

        # مفتاح محفوظ ما اتقراش: جملة تانية خالص
        engine.engine_note = lambda name, settings, src, dst: "key_vault_failed"
        engine.engine_blocker = lambda name, settings, src, dst: "key_vault_failed"
        card._refresh_engine_reason()
        self.assertIn("vault", dialog.preset_card.engine_reason.text())
        self.assertNotIn("offline route", dialog.preset_card.engine_reason.text())
        dialog._start()
        self.assertEqual(started, [])

        # ومحرك قادر يشتغل: ما فيش سبب، والتشغيل بيمشي
        engine.engine_note = lambda name, settings, src, dst: ""
        engine.engine_blocker = lambda name, settings, src, dst: ""
        card._refresh_engine_reason()
        self.assertEqual(dialog.preset_card.engine_reason.text(), "")
        dialog._start()
        self.assertEqual(started, [1])

    def test_the_auto_mode_note_says_the_chain_stays_local(self):
        """«تلقائي» ما بيوعدش بتحويل أونلاين: بيقول إن السلسلة محلية."""
        engine, window = self.make(lang="en")
        engine.translate_engines = lambda settings=None: [("Automatic", "auto"),
                                                          ("Argos (offline)", "argos")]
        self.with_files(window, 1)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        card = dialog.preset_card
        card.engine.setCurrentIndex(card.engine.findData("auto"))
        card._refresh_engine_reason()
        note = card.engine_reason.text().lower()
        self.assertIn("local", note)
        self.assertIn("never continues online", note)

    def test_the_space_line_appears_once_a_file_is_in_the_queue(self):
        engine, window = self.make()
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        self.assertTrue(dialog.space_line.isHidden())
        self.with_files(window, 1)
        engine.free_gb, engine.needed_gb = 40.0, 3.0
        window._fill_space_line(dialog)
        self.assertFalse(dialog.space_line.isHidden())
        self.assertIn("40", dialog.space_line.text())
        self.assertIn("3", dialog.space_line.text())
        # مساحة أقل من المطلوب: نفس السطر، والأرقام هي اللي بتقول
        engine.free_gb, engine.needed_gb = 1.0, 5.0
        window._fill_space_line(dialog)
        self.assertIn("5", dialog.space_line.text())
        self.assertIn("1", dialog.space_line.text())

    def test_the_space_line_is_hidden_with_no_queue(self):
        engine, window = self.make()
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        engine.free_gb, engine.needed_gb = 40.0, 3.0
        window._fill_space_line(dialog)
        self.assertTrue(dialog.space_line.isHidden())

    def test_the_preset_card_writes_back_and_is_saved(self):
        engine, window = self.make()
        self.with_files(window, 1)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        dialog.preset_card.name.setText("عميل جديد")
        dialog.preset_card.out.setText("D:\\خارج")
        dialog.preset_card._collect()
        self.assertEqual(window.batch.preset.name, "عميل جديد")
        self.assertEqual(window.batch.preset.out_dir, "D:\\خارج")
        self.assertEqual(engine.settings_saved.get("client_preset", {}).get("name"), "عميل جديد")
        self.assertIn("عميل جديد", window.workspace.preset_chip.text())

    def test_the_preset_chip_switches_between_saved_presets(self):
        engine, window = self.make()
        window.batch.store_preset(__import__("subflow_qt.state", fromlist=["Preset"]).Preset(
            name="الليل ميديا", out_dir="D:\\a"))
        self.assertTrue(window.batch.switch_preset("الليل ميديا"))
        window.workspace.refresh()
        self.assertIn("الليل ميديا", window.workspace.preset_chip.text())

    # ---------- أسلوب الحرق ----------
    def test_a_disabled_start_button_says_why_in_its_tooltip(self):
        """زرار البدء المقفول بيفسّر نفسه بدل ما يبقى ميت من غير سبب."""
        from subflow_qt.strings import tr
        engine, window = self.make()
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        self.assertFalse(dialog.start_btn.isEnabled())          # مفيش ملفات
        self.assertEqual(dialog.start_btn.toolTip(), tr("start_no_files"))
        self.with_files(window, 1)
        dialog.refresh()
        self.app.processEvents()
        self.assertTrue(dialog.start_btn.isEnabled())
        self.assertEqual(dialog.start_btn.toolTip(), "")

    def test_the_quality_choice_is_offered_with_its_explanation_and_reaches_the_engine(self):
        """الجودة: التحكم اللي كان في الصفحة القديمة وضاع في الشل، وشرحه معاه."""
        engine, window = self.make()
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        card = dialog.preset_card
        self.assertGreaterEqual(card.quality.count(), 2)
        card.quality.setCurrentIndex(card.quality.findData("medium"))
        self.app.processEvents()
        self.assertEqual(window.batch.settings.get("quality"), "medium")
        # الشرح بييجي من المحرك نفسه (quality_note)، ومش سايب مكان فاضي
        self.assertTrue(card.quality_note.text().strip())

    def test_the_burn_panel_changes_the_style_and_the_preview_follows(self):
        engine, window = self.make()
        panel = window.workspace.burn_panel
        panel.size.setCurrentIndex(panel.size.findData(42))
        self.app.processEvents()
        self.assertEqual(window.settings["font_size"], 42)
        self.assertEqual(window.workspace.player.surface.style["font_size"], 42)
        self.assertEqual(window.workspace.detail.style["font_size"], 42)

    def test_burn_presets_are_saved_and_deleted(self):
        engine, window = self.make()
        panel = window.workspace.burn_panel
        panel.size.setCurrentIndex(panel.size.findData(48))
        window.settings.setdefault("presets", {})["البيل"] = panel.style()
        panel._fill_presets("البيل")
        self.assertEqual(panel.preset.currentData(), "البيل")
        panel.size.setCurrentIndex(panel.size.findData(18))
        panel._apply_preset()
        self.assertEqual(panel.size.currentData(), 48)
        window.settings["presets"].pop("البيل")
        panel._fill_presets("")
        self.assertEqual(panel.preset.currentData(), "")

    def test_the_thirty_second_preview_calls_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "clip.mp4")])
        window.batch.files[0].srt = make_srt(folder, "clip.srt", lines=2)
        window.show_file(0)
        window.workspace.previewRequested.emit()
        self.assertTrue(wait_until(self.app, lambda: bool(engine.previews), timeout=10))
        self.assertEqual(engine.previews[0][2], 30)

    # ---------- شريط الأدوات ----------
    def test_the_tools_strip_is_hidden_when_nothing_is_missing(self):
        engine, window = self.make()
        self.assertFalse(window.workspace.tools.isVisible())

    def test_a_missing_tool_shows_a_warning_with_a_fix_button(self):
        engine, window = self.make()
        engine.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "not found",
                              "state": "missing"}]
        engine.missing = ["faster-whisper"]
        window.workspace.tools.refresh()
        # الفحص بيجرى على خيط تاني: النتيجة بتوصل بعد لفة من حلقة الأحداث
        self.assertTrue(wait_until(self.app, lambda: window.workspace.tools.isVisible(),
                                   timeout=10))
        self.assertIn("ffmpeg", window.workspace.tools.text.text())
        self.assertTrue(window.workspace.tools.fix_btn.isEnabled())
        window.workspace.tools.fix()
        self.assertTrue(wait_until(self.app, lambda: not window.workspace.tools.is_busy(), timeout=15))
        # الفحص بعد الإصلاح بيجرى على خيط تاني، فالاختفاء بييجي مع نتيجته
        self.assertTrue(wait_until(self.app, lambda: not window.workspace.tools.isVisible(),
                                   timeout=10))   # اختفى بعد الإصلاح

    def test_a_failed_fix_is_reported_on_the_strip(self):
        engine, window = self.make()
        engine.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "missing",
                              "state": "missing"}]
        engine.missing = ["faster-whisper"]
        engine.fix_error = "pip could not reach the network"
        window.workspace.tools.refresh()
        self.assertTrue(wait_until(self.app, lambda: window.workspace.tools.isVisible(),
                                   timeout=10))
        window.workspace.tools.fix()
        self.assertTrue(wait_until(self.app, lambda: not window.workspace.tools.is_busy(), timeout=15))
        self.assertIn("pip could not reach the network", window.workspace.tools.text.text())
        self.assertTrue(window.workspace.tools.isVisible())      # لسه ظاهر: لسه ناقص

    def music_page(self, behavior=None, lang="en"):
        """نفس الصفحة اللي الشل بيفتحها من زرار الموسيقى، من غير ما نفتحها بالـexec."""
        from subflow_qt.pages_music import MusicPage
        i18n.set_language(lang)
        engine = FakeEngine(behavior or {})
        page = MusicPage(engine, engine.load_settings())
        self.addCleanup(destroy, page)
        page.refresh()
        return engine, page

    def test_the_music_option_is_saved_and_unchecked_when_the_pack_goes_away(self):
        """الخيار بيتحفظ للمحرك، ولما الحزمة تختفي بيتشال منه الاختيار والقفل."""
        engine, page = self.music_page({"pack_state": "ready"})
        page.demucs_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["demucs"])
        self.assertTrue(page.demucs_cb.isEnabled())
        # الحزمة اختفت (اتمسحت أو اتنقلت)
        engine.behavior["pack_state"] = "missing"
        page.refresh()
        self.assertFalse(page.demucs_cb.isChecked())
        self.assertFalse(page.demucs_cb.isEnabled())
        self.assertFalse(engine.settings_saved["demucs"])

    def test_the_music_pack_page_still_works_as_a_dialog(self):
        engine, page = self.music_page()
        self.assertIsNotNone(page)

    def test_missing_pack_offers_install_and_locks_the_option(self):
        """منقولة من test_qt_music: الصفحة نفسها، بس من غير نافذة قديمة."""
        engine, page = self.music_page({"pack_state": "missing"})
        self.assertIn("Install", page.action_btn.text())
        self.assertFalse(page.demucs_cb.isEnabled())
        self.assertTrue(page.note.text())

    def test_ready_pack_enables_the_option(self):
        engine, page = self.music_page({"pack_state": "ready"})
        self.assertTrue(page.demucs_cb.isEnabled())
        self.assertFalse(page.note.text())

    def test_a_missing_model_finishes_the_setup_instead_of_reinstalling(self):
        engine, page = self.music_page({"pack_state": "model-missing"})
        page.toggle()
        self.assertEqual(engine.pack_starts, [True])

    def test_install_shows_progress_and_cancel_stops_it(self):
        engine, page = self.music_page({"pack_state": "missing"})
        page.toggle()
        self.assertEqual(engine.pack_starts, [False])
        self.assertIn("Cancel", page.action_btn.text())
        self.assertIn("pack installing", page.state_label.text())
        self.assertTrue(page._timer.isActive())
        page.toggle()                                    # تاني ضغطة = إلغاء
        self.assertEqual(engine.pack_stops, 1)

    def test_a_pack_that_will_not_start_says_so(self):
        engine, page = self.music_page({"pack_state": "missing", "pack_start": "fail"})
        page.toggle()
        self.assertTrue(page.status.text())
        self.assertFalse(page._timer.isActive())

    # ---------- السجل ----------
    def test_the_log_dialog_shows_the_tail_and_copies_it(self):
        from subflow_qt.logview import LogDialog
        engine, window = self.make()
        with open(engine.run_log_path(), "a", encoding="utf-8") as handle:
            handle.write("Failed: clip.mp4\n")
        dialog = LogDialog(engine, engine.run_log_path(), window)
        self.addCleanup(destroy, dialog)
        self.assertIn("Failed: clip.mp4", dialog.view.toPlainText())
        dialog.copy_all()
        self.assertIn("Failed", QtWidgets.QApplication.clipboard().text())

    # ---------- مجاني افتراضيًا ----------
    def test_only_free_engines_until_the_user_stores_a_key(self):
        engine, window = self.make()
        self.with_files(window, 1)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        names = [dialog.preset_card.engine.itemData(index)
                 for index in range(dialog.preset_card.engine.count())]
        # عقد #74: كل المحركات ظاهرة دايمًا، والسبب جنبها. الاختبار ده كان
        # بيتأكد إن الأونلاين مخفي لحد ما المفتاح يتخزن؛ الإخفاء اتشال لأنه
        # كان بيوهم المستخدم إن النسخة مفيهاش أونلاين.
        self.assertIn("argos", names)
        self.assertIn("deepl", names)
        labels = [dialog.preset_card.engine.itemText(index)
                  for index in range(dialog.preset_card.engine.count())]
        self.assertTrue(all(label.strip() for label in labels))
        engine.settings_saved["deepl_key"] = "k"
        window.settings["deepl_key"] = "k"
        dialog.preset_card.refresh()
        names = [dialog.preset_card.engine.itemData(index)
                 for index in range(dialog.preset_card.engine.count())]
        self.assertIn("deepl", names)
        labels = [dialog.preset_card.engine.itemText(index)
                  for index in range(dialog.preset_card.engine.count())]
        self.assertTrue(any("DeepL" in label for label in labels))


if __name__ == "__main__":
    unittest.main()
