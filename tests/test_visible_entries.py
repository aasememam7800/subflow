# -*- coding: utf-8 -*-
"""بند 5 في تقرير سراج: كل حاجة ليها مدخل ظاهر، أو الادعاء بيتشال.

القاعدة من التقرير: «مداخل واضحة أو إزالة الادعاء، وParity من الواجهة لا من
الكود فقط». فالاختبارات هنا بتسأل الشاشة نفسها - الزرار والقايمة والتلميح -
مش دوال في الملفات.

كل واحد من دول كان في التقرير:

* زرار القالب بيفتح حوار قبل البدء، ومفيش قايمة قوالب تتختار منها.
* زرار «افتح الفيديو المحروق» موجود ومقفول من غير سبب، وبيفضل مقفول بعد ما
  الجلسة ترجع وفيها فيديو محروق.
* مفيش فحص تحديث يدوي ظاهر.
* المراقبة والخرج الرأسي مقفولين بقرار الإصدار، فلازم مفيش ادعان بيهم في
  الواجهة ولا في الورقة اللي بتتشحن معاها.
"""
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

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import frozen, theme  # noqa: E402
from subflow_qt.state import Preset  # noqa: E402
from subflow_qt.strings import tr  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402
from test_qt import FakeEngine, make_srt, make_video  # noqa: E402
import brand


class FakeNotice(QtCore.QObject):
    """محدّث بالشكل اللي النافذة بتستعمله: check(force) وset_enabled."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.enabled = True

    def check(self, force=False):
        self.calls.append(bool(force))
        return True

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def setUp(self):
        # قفل الإصدار حالة على مستوى الموديول، وملف اختبار جار بيفتح ميزة
        # لنفسه عند الاستيراد وما بيرجّعهاش (tests/test_qt_vertical_output.py
        # بيضيف "vertical_output"). الاختبار اللي بيقول «الحالة المشحونة هي
        # كذا» لازم يمسك الحالة دي لنفسه ويرجّعها، مش يثق في العملية اللي
        # وقع فيها - وإلا بيبقى أخضر لوحده وأحمر في شريحة مع غيره.
        self._unlocked = set(frozen.UNLOCKED)
        frozen.UNLOCKED.difference_update(("folder_watch", "vertical_output"))
        self.addCleanup(self._restore_locks)
        self._language = i18n.language()
        self.addCleanup(self._restore_language)

    def _restore_locks(self):
        frozen.UNLOCKED.clear()
        frozen.UNLOCKED.update(self._unlocked)

    def _restore_language(self):
        i18n.set_language(self._language)

    def make(self, lang="en", settings=None):
        i18n.set_language(lang)
        folder = tempfile.mkdtemp()
        engine = FakeEngine(folder=folder)
        values = engine.load_settings() if settings is None else settings
        values["ui_language"] = lang
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        window.apply_direction()
        window.show()
        self.app.processEvents()
        self.addCleanup(window.close)
        return engine, window

    def menu_texts(self, menu):
        return [action.text() for action in menu.actions()]


class TemplateChipTest(WindowTest):
    """زرار القالب: قايمة قوالب، مش حوار قبل ما الشغل يبدأ."""

    def test_the_chip_opens_a_list_of_the_saved_templates(self):
        _engine, window = self.make()
        window.batch.store_preset(Preset(name="Night media", out_dir="D:\\a"))
        window.batch.store_preset(Preset(name="Client B", out_dir="D:\\b"))
        chip = window.workspace.preset_chip
        self.assertIs(chip.menu(), window.workspace.preset_menu,
                      "the chip has to carry the template list itself")
        window.workspace.fill_preset_menu()
        labels = self.menu_texts(window.workspace.preset_menu)
        self.assertIn("Night media", labels)
        self.assertIn("Client B", labels)
        self.assertIn(tr("preset_menu_edit"), labels)
        self.assertIn(tr("preset_menu_save"), labels)

    def test_picking_a_template_switches_it_without_a_dialog(self):
        _engine, window = self.make()
        window.batch.store_preset(Preset(name="Night media", out_dir="D:\\a"))
        window.batch.store_preset(Preset(name="Client B", out_dir="D:\\b"))
        window.workspace.fill_preset_menu()
        picked = [action for action in window.workspace.preset_menu.actions()
                  if action.text() == "Night media"]
        self.assertEqual(len(picked), 1)
        with_dialog = []
        from subflow_qt import window as window_module
        original = window_module.PreflightDialog

        class Recording(original):
            def exec(self):
                with_dialog.append(True)
                return 0

        window_module.PreflightDialog = Recording
        self.addCleanup(setattr, window_module, "PreflightDialog", original)
        picked[0].trigger()
        self.app.processEvents()
        self.assertEqual(window.batch.preset.name, "Night media")
        self.assertIn("Night media", window.workspace.preset_chip.text())
        self.assertEqual(with_dialog, [],
                         "picking a template must not open the pre-flight dialog")

    def test_the_current_template_is_marked_and_the_editor_is_one_entry_away(self):
        _engine, window = self.make()
        window.batch.store_preset(Preset(name="Night media", out_dir="D:\\a"))
        window.batch.store_preset(Preset(name="Client B", out_dir="D:\\b"))
        window.workspace.fill_preset_menu()
        checked = [action.text() for action in window.workspace.preset_menu.actions()
                   if action.isCheckable() and action.isChecked()]
        self.assertEqual(checked, [window.batch.preset.name])
        edit = [action for action in window.workspace.preset_menu.actions()
                if action.text() == tr("preset_menu_edit")]
        self.assertEqual(len(edit), 1)
        seen = []
        window.workspace.presetRequested.connect(lambda: seen.append(True))
        edit[0].trigger()
        self.assertEqual(seen, [True], "the editor entry still opens the pre-flight")


class OpenBurnedButtonTest(WindowTest):
    """زر «افتح الفيديو المحروق»: حيّ لما يكون فيه محروق، وبيقول سببه لما يتقفل."""

    def test_the_dead_button_says_why_in_its_tooltip(self):
        _engine, window = self.make()
        button = window.workspace.export_bar.last_run_btn
        self.assertFalse(button.isEnabled())
        self.assertEqual(button.toolTip(), tr("why_last_run_disabled"))

    def test_a_restored_burn_keeps_the_button_alive(self):
        folder = tempfile.mkdtemp()
        logs = os.path.join(folder, "logs")
        os.makedirs(logs)
        burned = make_video(folder, "burned.mp4")
        engine, window = self.make(settings=FakeEngine(folder=logs).load_settings())
        # المحرك التاني بيقرا نفس مجلد البيانات، زي ما البرنامج بيتقفل ويتفتح
        engine.tmp = logs
        window.add_paths([make_video(folder, "clip.mp4")])
        window.batch.files[0].burned = burned
        window.batch.changed.emit()
        # ذاكرة آخر تشغيل اتفضّت: ده اللي بيحصل لما تشغيل جديد يبدأ أو الملف
        # يتشال. الصف اللي في الطابور لسه فيه الفيديو المحروق.
        engine.save_last_run([])
        window.refresh_last_run()
        self.app.processEvents()
        button = window.workspace.export_bar.last_run_btn
        self.assertTrue(button.isEnabled(),
                        "a burned file in the queue has to keep the button alive")
        self.assertEqual(button.toolTip(), "")

    def test_the_restored_burn_opens_from_the_button(self):
        folder = tempfile.mkdtemp()
        burned = make_video(folder, "burned.mp4")
        engine, window = self.make()
        window.add_paths([make_video(folder, "clip.mp4")])
        window.batch.files[0].burned = burned
        window.batch.changed.emit()
        engine.save_last_run([])
        window.refresh_last_run()
        window.open_last_run()
        self.assertIn(("file", burned), engine.opened)

    def test_a_running_job_is_named_as_the_reason(self):
        folder = tempfile.mkdtemp()
        burned = make_video(folder, "burned.mp4")
        engine, window = self.make()
        window.add_paths([make_video(folder, "clip.mp4")])
        window.batch.files[0].burned = burned
        window.batch.changed.emit()
        # busy بيمنع القفل من إنه يعدّي، فبيترجّع قبل ما النافذة تتقفل
        self.addCleanup(setattr, window, "busy", False)
        window.busy = True
        window.refresh_last_run()
        button = window.workspace.export_bar.last_run_btn
        self.assertFalse(button.isEnabled())
        self.assertEqual(button.toolTip(), tr("why_last_run_busy"))


class UpdateEntryTest(WindowTest):
    """فحص التحديث اليدوي: مدخل ظاهر في قايمة البرنامج لما يكون فيه محدّث."""

    def test_no_updater_means_no_entry_to_claim_one(self):
        _engine, window = self.make()
        self.assertIsNone(window.update_check_action)
        labels = " ".join(self.menu_texts(window.app_menu)).lower()
        self.assertNotIn("update", labels)

    def test_the_app_menu_offers_the_manual_check(self):
        _engine, window = self.make()
        notice = FakeNotice()
        action = window.attach_update_notice(notice)
        self.assertIs(window.update_check_action, action)
        self.assertIn(action, window.app_menu.actions())
        self.assertEqual(action.text(), tr("update_check_now"))
        action.trigger()
        self.assertEqual(notice.calls, [True],
                         "the entry asks now, not on tomorrow's schedule")

    def test_without_an_updater_the_check_does_nothing(self):
        _engine, window = self.make()
        self.assertFalse(window.check_for_updates())
        self.assertIsNone(window.update_check_action)


class FrozenClaimsTest(WindowTest):
    """المقفول مالوش ادعاء في الواجهة: لا في التلميح ولا في الورقة اللي بتتشحن."""

    def test_the_tray_tooltip_does_not_claim_a_folder_watch(self):
        _engine, window = self.make()
        self.assertFalse(frozen.enabled("folder_watch"))
        self.assertEqual(window.tray.toolTip(), brand.PRODUCT_NAME)

    def test_the_readme_does_not_advertise_the_frozen_vertical_export(self):
        with open(os.path.join(ROOT, "README.txt"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertFalse(frozen.enabled("vertical_output"))
        for claim in ("التصدير العمودي", "صدّر الفيديو العمودي", "Export vertical MP4",
                      "Vertical export"):
            self.assertNotIn(claim, text,
                             "the README must not offer what the window does not have")

    def test_no_control_or_readme_line_claims_a_project_file(self):
        """المشروع مش في الشل ومش مدّعى: مفيش زرار ولا سطر بيوعد بيه."""
        _engine, window = self.make()
        words = ("project", "مشروع")
        found = []
        for widget in window.findChildren(QtWidgets.QWidget):
            for getter in ("text", "toolTip", "windowTitle", "placeholderText"):
                if not hasattr(widget, getter):
                    continue
                try:
                    value = getattr(widget, getter)()
                except Exception:
                    continue
                if isinstance(value, str) and any(word in value.lower() for word in words):
                    found.append(value)
        for action in window.menuBar().findChildren(QtGui.QAction):
            if any(word in (action.text() or "").lower() for word in words):
                found.append(action.text())
        self.assertEqual(found, [], "the window must not claim a project file it has no entry for")
        with open(os.path.join(ROOT, "README.txt"), encoding="utf-8") as handle:
            text = handle.read()
        for word in words:
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
