# -*- coding: utf-8 -*-
"""ملف بلا كلام: الصف اللي المستخدم شايفه بيقول كده، والعداد ما بيرميش.

التقييم على هذا الباتش طلب اختبار سلوك على `window._on_file_done`، مش تأكيد
على نص الكود: شيل حراسة المسار من الشباك كان بيسيب الاختبارات كلها خضراء، لأن
`engine.read_subs` بيرجّع قايمة فاضية أصلًا؛ وشيل مفتاح المرحلة من
`state.PHASE_KEYS` كان بيسقط تأكيد نصي، مش الشيب اللي المستخدم بيشوفه.

الاختبار ده بيمسك الحاجتين اللي المستخدم بيشوفهم فعلًا، على نافذة حقيقية
(offscreen) وصف حقيقي في الطابور:

١) الشيب في الصف بيقول «ملقيناش كلام في الملف»، مش «تم».
٢) عدّ السطور مش بيسجّل استثناء، والسطور المنخفضة صفر.

وبيسقط لو الشيب ما بقاش مربوط بالمرحلة: شيل `"no_speech"` من `PHASE_KEYS` أو
شيل النص من الكتالوج، والاختبار بيقع، لأن التأكيد على الجملة اللي بتظهر مش على
المفتاح اللي بيرجعها.

اللي مش هنا، بقصد: `entry.state` نفسه. الباتش ده ما بيغيّرش الحالة لـno_speech
(ده اللي في #144)، فالاختبار بيسيبها لحالها وبيتأكد من الشيب والعدّاد بس.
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

try:
    from PySide6 import QtWidgets  # noqa: E402
    import filestate  # noqa: E402
    import i18n  # noqa: E402
    from subflow_qt import theme  # noqa: E402
    from subflow_qt.window import MainWindow  # noqa: E402
    from test_qt import FakeEngine, make_video  # noqa: E402
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

# الشيب في الصف قصير، وده اللي 173 شحنه: الجملة الطويلة مكانها التفاصيل،
# مش الشيب، لأنها بتاكل مكان اسم الملف.
NO_SPEECH_TEXT = "No speech"
NO_SPEECH_LONG = "No speech found in this file"
DONE_TEXT = "Done"


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class NoSpeechRowBehaviour(unittest.TestCase):
    """نافذة حقيقية، ملف حقيقي على القرص، ونفس اللي worker بيعمله: srt فاضي."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        i18n.set_language("en")
        fake = FakeEngine()
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(window.close)
        return fake, window

    def test_a_no_speech_file_says_so_on_its_row_and_the_count_does_not_error(self):
        fake, window = self.make()
        path = make_video(window.engine.tmp, "silent.mp4")
        window.add_paths([path])
        before = len(fake.logs)

        # نفس اللي worker.py بيعمله: مفيش srt، مفيش سطور، والحالة من المحرك
        window._on_file_done(path, "", "", 0,
                             {"state": filestate.NO_SPEECH, "extras": []})

        entry = window.batch.files[0]
        row = window.workspace.queue.rows[0]

        # ١) الشيب اللي المستخدم شايفه في الصف
        self.assertEqual(NO_SPEECH_TEXT, row.chip.text(),
                         "the row said %r for a file with no speech" % row.chip.text())
        self.assertNotEqual(DONE_TEXT, row.chip.text())
        # الجملة الطويلة لسه موجودة في النصوص، مكانها التفاصيل مش الشيب
        from subflow_qt.strings import tr as ui_text
        self.assertEqual(NO_SPEECH_LONG, ui_text("state_no_speech"))

        # ٢) عدّ السطور: صفر، ومفيش استثناء اتسجل
        self.assertEqual(0, entry.low)
        counted = [note for note in fake.logs[before:]
                   if "counting low confidence" in str(note)]
        self.assertEqual([], counted, "the count path logged an exception: %r" % (counted,))

        # والمرحلة نفسها هي اللي المحرك بعتها، وهي اللي الشيب بيتقرا منها
        self.assertEqual(filestate.NO_SPEECH, entry.phase)

    def test_a_file_with_lines_still_says_done(self):
        """العكس، عشان الاختبار الأول ما يبقاش بيمسك أي ملف خلص."""
        fake, window = self.make()
        path = make_video(window.engine.tmp, "talk.mp4")
        window.add_paths([path])
        window._on_file_done(path, "", "", 0, {"state": filestate.DONE, "extras": []})
        row = window.workspace.queue.rows[0]
        self.assertEqual(DONE_TEXT, row.chip.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
