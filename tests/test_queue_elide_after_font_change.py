# -*- coding: utf-8 -*-
"""كارت الطابور ما بينهارش لما يتعمله relayout بعد إعادة بناء الصف.

#279: صف فاشل برسالة طويلة، ثم `queue.rebuild()`، ثم relayout — العملية بتنزل
بـSIGSEGV. الـrelayout مش شرط يكون تغيير خط: أي تغيير عرض بيعمل نفس الحاجة،
وتغيير الخط مجرد طريقة واحدة توصله. الفحص بيغطي الاتنين، وبيسأل عن كود الخروج
لأن الانهيار ما ينفعش يتأكد من جوّه العملية اللي بتموت.

والثالث مش عن الانهيار: التأجيل نفسه بيسيب مؤقّت شغال بعد الصف. لو الصف اتشال
قبل ما المؤقّت يشتغل، النداء بيقع على widget متمسوح وبيطلع RuntimeError في
اللوج — عيب جدّه التأجيل، وبيتغطى هنا عشان ما يفضلش مخفي.
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

COMMON = r'''
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = %(root)r
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import tkstub
tkstub.install()
from PySide6 import QtWidgets, QtGui, QtCore
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import i18n
from subflow_qt import theme
i18n.load()
theme.apply(app, True, 100)
import test_qt
from subflow_qt.window import MainWindow
engine = test_qt.FakeEngine()
values = engine.load_settings()
values["ui_language"] = "ar"
window = MainWindow(engine, values)
window.resize(1440, 900)
window.show()
app.processEvents()
folder, paths = test_qt.WorkspaceFixture().files("clip.mp4")
window.add_paths(paths)
entry = window.batch.files[0]
entry.duration = 0.0
entry.expected = 0.0
entry.state = "failed"
entry.error = ("ffmpeg: the audio stream could not be decoded, and there is "
               "nothing to transcribe here")
queue = window.workspace.queue
queue.rebuild()
app.processEvents()
'''

FONT = COMMON + r'''
app.setFont(QtGui.QFont("DejaVu Sans", 15))
app.processEvents()
print("survived", flush=True)
'''

RESIZE = COMMON + r'''
for width in (1200, 1000, 800, 640):
    window.resize(width, 900)
    app.processEvents()
print("survived", flush=True)
'''

STALE = COMMON + r'''
row = queue.rows[0]
if not hasattr(row, "_schedule_texts"):
    print("survived", flush=True)
    sys.exit(0)
QtCore.QTimer.singleShot(0, row._texts_after_resize)
import shiboken6
shiboken6.delete(row)
app.processEvents()
app.processEvents()
print("survived", flush=True)
'''


class TheQueueCardSurvivesARelayout(unittest.TestCase):
    def run_scenario(self, script):
        path = None
        try:
            handle, path = tempfile.mkstemp(suffix=".py")
            os.close(handle)
            with io.open(path, "w", encoding="utf-8") as handle:
                handle.write(script % {"root": HERE})
            env = dict(os.environ)
            env["QT_QPA_PLATFORM"] = "offscreen"
            env.pop("PYTHONFAULTHANDLER", None)
            done = subprocess.run([sys.executable, path], capture_output=True,
                                  timeout=240, env=env)
        finally:
            if path:
                os.unlink(path)
        return (done.returncode,
                (done.stdout or b"").decode("utf-8", "replace"),
                (done.stderr or b"").decode("utf-8", "replace"))

    def test_a_failed_row_survives_a_rebuild_and_a_font_change(self):
        code, out, err = self.run_scenario(FONT)
        self.assertEqual(
            code, 0,
            "the process died (exit %s) rebuilding a failed row and then changing "
            "the font, which is what a theme, scale or language change does. "
            "stderr tail: %s" % (code, err[-800:]))
        self.assertIn("survived", out, "the scenario did not reach its own end")

    def test_a_failed_row_survives_a_rebuild_and_a_resize(self):
        """بدون أي تغيير خط: إعادة التحجيم لوحدها هي الـrelayout اللي بينهار فيه."""
        code, out, err = self.run_scenario(RESIZE)
        self.assertEqual(
            code, 0,
            "the process died (exit %s) rebuilding a failed row and then resizing "
            "the window, with no font change at all. stderr tail: %s"
            % (code, err[-800:]))
        self.assertIn("survived", out, "the scenario did not reach its own end")

    def test_the_deferred_re_elide_does_not_run_on_a_removed_row(self):
        """مؤقّت الصف ما بيصحّش على صف اتشال: مفيش RuntimeError في اللوج.

        العيب ده جدّه التأجيل نفسه، مش العيب الأصلي - على `5b9eeeb8` مفيش مؤقّت
        أصلًا فالفحص ده بيعدّي هناك بلا معنى. قيمته إنه يمنع التأجيل من إنه
        يستبدل انهيارًا بتريسيباك محدش بيقراه.
        """
        code, out, err = self.run_scenario(STALE)
        self.assertEqual(code, 0, "the stale-row scenario died: %s" % (err[-800:]))
        self.assertIn("survived", out, "the scenario did not reach its own end")
        self.assertNotIn(
            "RuntimeError", err,
            "the deferred callback ran on a row that had already been removed, "
            "which leaves a traceback in the log instead of a crash: %s" % (err[-800:]))
        self.assertNotIn("already deleted", err,
                         "the deferred callback touched a deleted C++ object: %s" % (err[-800:]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
