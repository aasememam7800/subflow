# -*- coding: utf-8 -*-
"""كارت الطابور ما بينهارش لما الخط يتغيّر بعد إعادة بناء الصف.

#279: صف فاشل برسالة طويلة، ثم `queue.rebuild()`، ثم تغيير خط (اللي بيحصل من
الثيم أو المقياس أو اللغة) — العملية بتنزل بـSIGSEGV. 3 مرات من 3 على
`5b9eeeb8`، والمكان `QFontMetrics::elidedText` على نص عربي داخل relayout بعد
تغيير الخط.

الانهيار ما ينفعش يتأكد من جوّه العملية اللي بتموت، فالفحص بيشغّل الحالة في
عملية تانية وبيسأل عن كود الخروج: صفر معناه إنها خلصت، وأي حاجة تانية -
139 على لينكس، أو كود الوصول للذاكرة على ويندوز - معناها إنها نزلت.
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCENARIO = r'''
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = %r
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import tkstub
tkstub.install()
from PySide6 import QtWidgets, QtGui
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
window.workspace.queue.rebuild()
app.setFont(QtGui.QFont("DejaVu Sans", 15))
app.processEvents()
print("survived", flush=True)
'''


class TheQueueCardSurvivesAFontChange(unittest.TestCase):
    def test_a_failed_row_survives_a_rebuild_and_a_font_change(self):
        script = SCENARIO % HERE
        handle, path = tempfile.mkstemp(suffix=".py")
        os.close(handle)
        try:
            io.open(path, "w", encoding="utf-8").write(script)
            env = dict(os.environ)
            env["QT_QPA_PLATFORM"] = "offscreen"
            env.pop("PYTHONFAULTHANDLER", None)
            done = subprocess.run([sys.executable, path], capture_output=True,
                                  timeout=180, env=env)
        finally:
            os.unlink(path)
        out = (done.stdout or b"").decode("utf-8", "replace")
        err = (done.stderr or b"").decode("utf-8", "replace")
        self.assertEqual(
            done.returncode, 0,
            "the process died (exit %s) rebuilding a failed row and then changing "
            "the font, which is what a theme, scale or language change does. "
            "stderr tail: %s" % (done.returncode, err[-800:]))
        self.assertIn("survived", out,
                      "the scenario did not reach its own end: %s" % (out[-400:],))


if __name__ == "__main__":
    unittest.main(verbosity=2)
