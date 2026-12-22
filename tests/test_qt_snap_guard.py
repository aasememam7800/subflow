# -*- coding: utf-8 -*-
"""سناب الصفوف ما يضربش في ويدجت اتمسح.

النافذة بتقفل والمؤقّت لسه في الطابور، أو restore_session بتبعت إشارة قبل ما
الـview يتعمل: القياس بيتنادى على كائن Qt خلص عمره. من غير الحارس كان
RuntimeError بيطلع من حلقة الأحداث، والمستخدم كان بيشوفه كقفل عند القفل السريع.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt.lines import LinesPanel  # noqa: E402
from subflow_qt.state import LineSet  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402
from test_qt import FakeEngine, make_srt, make_video  # noqa: E402
from qt_teardown import destroy  # noqa: E402


class SnapGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make_panel(self):
        i18n.set_language("en")
        fake = FakeEngine()
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(destroy, window)
        return window, window.workspace.lines

    def test_the_snapshot_does_not_touch_a_deleted_view(self):
        """الـview اتمسح والمؤقّت لسه شغّال: مفيش استثناء بيطلع."""
        from shiboken6 import delete
        _window, panel = self.make_panel()
        panel.lineset.load(make_srt(None, "clip.srt", lines=2))
        panel._snap_pending = True
        view = panel.view
        delete(view)
        # المؤقّت كان هيضرب على الكائن الممسوح: لازم يعدي من غير استثناء
        panel._run_snap()
        panel._snap_rows()

    # ملاحظة عن اختبار اتشال: كان فيه اختبار بيقفل النافذة والمؤقّت لسه في
    # الطابور ويستنى processEvents، واتشال لأنه كان بيبقى أخضر حتى بدون
    # الحارس: Qt بيطبع استثناء السلوت لوحده ومش بيرجّعه من processEvents ولا
    # بيوصّله لـsys.excepthook في البيئة دي. الاختبار اللي فوق هو اللي بيمسك
    # الحارس فعلًا - بيتأكد بالغاء الحارس.


class RestoreSaysWhatItDroppedTest(unittest.TestCase):
    """الاسترجاع بيقول اللي ما رجعش، مش بيسيبه يختفي."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, folder):
        i18n.set_language("en")
        fake = FakeEngine(folder=folder)
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(destroy, window)
        return fake, window

    def test_a_file_the_queue_refuses_is_named_and_counted(self):
        """جلسة من نسخة قديمة فيها امتداد مش مدعوم دلوقتي: بتتقال، ما تختفيش."""
        import tempfile
        from subflow_qt import session_store
        folder = tempfile.mkdtemp()
        logs = os.path.join(folder, "logs")
        os.makedirs(logs)
        keep = make_video(folder, "one.mp4")
        odd = os.path.join(folder, "notes.xyz")
        with open(odd, "w", encoding="utf-8") as handle:
            handle.write("x")
        data = {"version": 1, "mode": "transcribe", "preset": {}, "index": 0,
                "files": [{"path": keep, "state": "waiting"}, {"path": odd, "state": "waiting"}]}
        self.assertTrue(session_store.save(session_store.session_path(logs), data))

        _fresh, again = self.make(logs)
        self.app.processEvents()

        self.assertEqual([keep], [entry.path for entry in again.batch.files])
        named = [line for line in again.engine.logs if "notes.xyz" in line]
        self.assertTrue(named, "the file that could not be restored was not named in the log")
        self.assertTrue(any("not restored" in line for line in named))
        self.assertIn("did not come back", again.statusBar().currentMessage())


if __name__ == "__main__":
    unittest.main()
