# -*- coding: utf-8 -*-
"""اسم ملف عربي في كارت الطابور ما بينهارش لما التخطيط يعيد حساب نفسه.

#279 اتصلّح للسبب بس (سطر الفشل)، والاسم فضل بيتقص (elidedText) جوّه
`QueueRow.resizeEvent` نفسه. ونفس الشكل بيرجع من الباب التاني: النافذة
بتصغّر، و`Workspace.resizeEvent` بتسأل `queue.minimumSizeHint()` — وده
تخطيط متزامن للأبناء، فبيروح لكارت الطابور، والقص بيتنفّذ جوّه التخطيط ده،
والعملية بتنزل بـSIGSEGV. الفحص هنا بيدخل من نفس الباب: نافذة فيها كارت
اسمه عربي، وتصغير للنافذة من غير أي تغيير خط.

العملية اللي بتموت ما ينفعش تتأكد من جوّاها، فكل سيناريو بيتشغّل في عملية
لوحده والحكم على كود الخروج. الحالة التانية مش عن الانهيار: بتسأل إن الاسم
لسه بيتقص فعلًا - «صلّح» بإلغاء القص كان هيمنع الانهيار ويسيب الاسم يمشي
تحت الشيب، وده عيب تاني مكان العيب الأول.

اللي اتقاس واتقال في وصف الـPR: تغيير الخط و١٤٠٪ ما كسروش لوحدهم على الكود
القديم، لأن الاسم بيكون اتقص خلاص وقت التغيير، فمفيش قص جديد وقت التصغير.
السيناريوهين اللي هنا هما اللي بيكسروا فعلًا (٣/٣)، ومحجوزين كده.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# الباب اللي العيب بييجي منه: كارت في الطابور باسم عربي، والنافذة بتتصغّر.
# Workspace.resizeEvent بتسأل minimumSizeHint بتاع الطابور، فالتخطيط بيتنفّذ
# متزامن والقص بيقع جوّاه.
COMMON = r'''
import os, shutil, subprocess, sys, tempfile
# السيناريو بيطبع اسم عربي، وstdout في الساب-بروسيس بياخد ترميز البيئة: على
# ويندوز cp1252، فطباعة العربي بتموت بـUnicodeEncodeError قبل أي حكم. الترميز
# بيتحدد هنا صريح بدل ما يتساب لبيئة التشغيل.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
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
# الملف لازم يبقى ملف فيديو حقيقي: الفحص القديم كان بيبني mp4 مش صالح (b"v")،
# ومشغّل الوسائط بيشتكي منه. وبنبنيه على مسار لاتيني بمُرمِّز أصلي (mpeg4) لأن
# المسار العربي في argv على ويندوز بيروح بـcp1252، وlibx264 مش مضمون على
# المشغّل (Could not create MFT). إعادة التسمية بعد كده مش بتعدّي على argv.
folder = tempfile.mkdtemp()
plain = os.path.join(folder, "clip.mp4")
subprocess.run([shutil.which("ffmpeg"), "-y", "-f", "lavfi", "-i",
                "color=c=black:s=64x64:d=1", "-c:v", "mpeg4",
                "-pix_fmt", "yuv420p", plain], capture_output=True)
arabic = os.path.join(folder, "تسجيل اجتماع الفريق الطويل جدا رقم ٣ عن الخطة.mp4")
if os.path.exists(plain):
    os.replace(plain, arabic)
if not os.path.exists(arabic) or b"ftyp" not in open(arabic, "rb").read(12):
    print("fixture is not a valid mp4", flush=True)
    sys.exit(2)
window.add_paths([arabic])
app.processEvents()
window.workspace.queue.rebuild()
app.processEvents()
'''

RESIZE = COMMON + r'''
for width in (1200, 1000, 800, 640, 480, 360):
    window.resize(width, 900)
    app.processEvents()
print("survived", flush=True)
'''

# الحالة الرابعة بتشتغل في نفس العملية: مفيش انهيار هنا، بنقيس النص المعروض.
ELIDE = COMMON + r'''
row = window.workspace.queue.rows[0]
for width in (900, 420, 360):
    window.resize(width, 900)
    app.processEvents()
    app.processEvents()
print("label=" + row.name.drawn_text(), flush=True)
print("full=" + row._name_full, flush=True)
print("tooltip=" + row.name.toolTip(), flush=True)
'''


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is needed for a valid fixture")
class TheQueueCardNameSurvivesARelayout(unittest.TestCase):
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

    def test_an_arabic_name_survives_a_window_resize(self):
        """الباب: تصغير النافذة، من غير أي تغيير خط ولا لغة."""
        code, out, err = self.run_scenario(RESIZE)
        self.assertEqual(
            code, 0,
            "the process died (exit %s) resizing the window with an Arabic file "
            "name in the queue. stderr tail: %s" % (code, err[-800:]))
        self.assertIn("survived", out, "the scenario did not reach its own end")

    def test_the_name_is_still_elided_and_the_path_is_still_in_the_tooltip(self):
        """مش انهيار: القص نفسه لازم يفضل شغال بعد التأجيل.

        إلغاء القص بيمنع الانهيار ويسيب الاسم يمشي تحت شيب الحالة، فالحالة دي
        هي اللي بتمنع «الإصلاح» ده.
        """
        code, out, err = self.run_scenario(ELIDE)
        self.assertEqual(code, 0, "the elide scenario died: %s" % err[-800:])
        label = [line for line in out.splitlines() if line.startswith("label=")]
        full = [line for line in out.splitlines() if line.startswith("full=")]
        self.assertTrue(label and full, "the scenario printed nothing to compare: %s" % out)
        shown = label[0][len("label="):]
        stored = full[0][len("full="):]
        self.assertNotEqual(shown, stored,
                            "the name was not elided at all at 360px: %r" % shown)
        # Qt بيرسم القص بحرف الحذف أو بتلات نقط، حسب الخط - الاتنين مقبولين
        self.assertTrue("\u2026" in shown or "..." in shown,
                        "the elided name carries no ellipsis at all: %r" % shown)
        tip = [line for line in out.splitlines() if line.startswith("tooltip=")]
        self.assertTrue(tip, "the scenario printed no tooltip: %s" % out)
        self.assertTrue(tip[0][len("tooltip="):].endswith(".mp4"),
                        "the full path is no longer in the name's tooltip: %r"
                        % tip[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
