# -*- coding: utf-8 -*-
"""الطابور بيفضل موجود بعد ما العملية تتقتل، مش بعد ما تتقفل بس.

العيب: `save_session` كانت بتتنادى من مسار القفل بس (`_close_app`). انهيار،
أو kill، أو قطع كهرباء = الطابور كله والسطور راحوا. القفل مرتب، والانهيار
مش مرتب.

السؤال هنا مش «هل الحفظ اتنادى» - ده ممكن يكون اتنادى وما كتبش - بل: عملية
حقيقية بتبني النافذة وتحط ملفات، بنقتلها بـSIGKILL من غير أي فرصة تقفل،
وبعدين بنقرا الملف من عملية تانية. اللي بيفضل في الملف هو اللي نجا.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

CHILD = r'''
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT, TESTS, DATA = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)
import test_qt
from PySide6 import QtWidgets
import i18n
from subflow_qt.window import MainWindow

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
i18n.load()
engine = test_qt.FakeEngine(folder=DATA)
values = engine.load_settings()
values["ui_language"] = "en"
window = MainWindow(engine, values)
window.show()
paths = sys.argv[4:]
window.add_paths(paths)
print("READY", flush=True)
# pump the event loop so the debounced save can fire, then sit here and be killed
end = time.time() + 30
while time.time() < end:
    app.processEvents()
    time.sleep(0.02)
'''


class TheQueueSurvivesAKill(unittest.TestCase):
    def test_files_added_before_a_kill_are_in_the_session_file(self):
        data = tempfile.mkdtemp()
        folder = tempfile.mkdtemp()
        paths = []
        for name in ("one.mp4", "two.mp4"):
            path = os.path.join(folder, name)
            with open(path, "wb") as handle:
                handle.write(b"v")
            paths.append(path)
        script = os.path.join(data, "child.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(CHILD)
        child = subprocess.Popen([sys.executable, script, ROOT, HERE, data] + paths,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True)
        try:
            session = os.path.join(data, "session.json")
            deadline = time.time() + 20
            while time.time() < deadline and not os.path.exists(session):
                time.sleep(0.05)
            # الملف ظهر: بنقتل العملية دلوقتي، من غير قفل ومن غير فرصة تكتب تاني
            # `kill()` هي SIGKILL على POSIX وTerminateProcess على ويندوز:
            # `signal.SIGKILL` مش موجود على ويندوز، فالتست اللي بيثبت
            # إن الطابور بينجو من قتل كان بيفشل على المنصة الوحيدة
            # اللي المنتج بيتشحن لها.
            child.kill()
            output = child.communicate(timeout=20)[0]
        finally:
            if child.poll() is None:
                child.kill()
        self.assertTrue(os.path.exists(session),
                        "no session file was written before the kill: %s" % (output or ""))
        with open(session, encoding="utf-8") as handle:
            data_written = json.load(handle)
        written = json.dumps(data_written, ensure_ascii=False)
        for path in paths:
            self.assertIn(os.path.basename(path), written,
                          "a file in the queue before the kill is not in what survived: %r"
                          % (data_written,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
