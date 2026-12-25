# -*- coding: utf-8 -*-
"""قالب التسمية اسم ملف، مش مسار.

القالب بيكتبه المستخدم، والفولدر كمان. قبل كده `{name}` كان بيتحط في
`os.path.join` زي ما هو: قالب فيه `/` بيكتب في فولدر تحت الخرج، وقالب فيه `..`
بيكتب فوق الخرج خالص - جنب الفيديو أو في أي مكان العملية تقدر تكتب فيه. ومفيش
حارس بيقول لأ: الحارس الموجود بيمنع التصدير فوق ملف الترجمة اللي المحرر قاري
منه، وده ملف تاني.

التست بيدوس على الباب الحقيقي: نافذة حقيقية، ملف على القرص، وزرار التصدير -
مش على الدالة اللي بتنضّف الاسم. والاتجاهين مضمونين: الاسم اللي فيه مسار بيتحوّل
اسم ملف، والتصدير اللي بيوصل بره الفولدر بيترفض حتى لو الاسم عدّى من التنضيف.
"""
import os
import shutil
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

try:
    from PySide6 import QtWidgets  # noqa: E402
    import export_destination  # noqa: E402
    import i18n  # noqa: E402
    from subflow_qt import state, theme  # noqa: E402
    from subflow_qt.strings import tr  # noqa: E402
    from subflow_qt.window import MainWindow  # noqa: E402
    from test_qt import FakeEngine, make_video  # noqa: E402
    from qt_teardown import destroy  # noqa: E402
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

SOURCE_SRT = "1\n00:00:00,000 --> 00:00:02,000\nfirst line\n\n"


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheTemplateIsAFilename(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, naming):
        """نافذة حقيقية، ملف ترجمة حقيقي، وفولدر خرج تحت الفولدر الأصلي."""
        i18n.set_language("en")
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.out_dir = os.path.join(self.folder, "out")
        os.makedirs(self.out_dir)
        fake = FakeEngine(folder=self.folder)
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(destroy, window)

        self.source = os.path.join(self.folder, "talk.srt")
        with open(self.source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(SOURCE_SRT)
        video = make_video(self.folder, "talk.mp4")
        window.add_paths([video])
        self.entry = window.batch.files[0]
        window.lineset.load(self.source)
        window.batch.preset.naming = naming
        window.batch.preset.out_dir = self.out_dir

        self.shown = []
        real = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(
            lambda *args, **kwargs: self.shown.append(args[-1]))
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real))
        return window

    def test_a_template_with_two_dots_cannot_write_beside_the_folder(self):
        window = self.make(naming="../escaped")
        window.export(["srt"])

        outside = os.path.join(self.folder, "escaped.srt")
        self.assertFalse(os.path.exists(outside),
                         "the export wrote beside the output folder: %s" % outside)
        self.assertTrue(os.path.exists(os.path.join(self.out_dir, "escaped.srt")),
                        "the sanitised name did not land inside the folder")

    def test_a_template_with_a_separator_cannot_write_into_a_subfolder(self):
        window = self.make(naming="sub/name")
        window.export(["srt"])

        below = os.path.join(self.out_dir, "sub", "name.srt")
        self.assertFalse(os.path.exists(below),
                         "the export made a folder of its own: %s" % below)
        self.assertTrue(os.path.exists(os.path.join(self.out_dir, "name.srt")),
                        "the sanitised name did not land in the folder")

    def test_a_normal_template_still_exports_inside_the_folder(self):
        window = self.make(naming="{name}_{lang}")
        window.export(["srt"])
        self.assertTrue(os.path.exists(os.path.join(self.out_dir, "talk_en.srt")),
                        "a plain template stopped exporting")

    def test_the_name_from_the_template_is_a_file_name(self):
        preset = state.Preset("p", "ar", "en", "", {}, "", "../escaped", False)
        self.assertEqual("escaped", preset.output_name("talk.mp4"))
        preset = state.Preset("p", "ar", "en", "", {}, "", "sub/name", False)
        self.assertEqual("name", preset.output_name("talk.mp4"))
        preset = state.Preset("p", "ar", "en", "", {}, "", "..", False)
        self.assertEqual("talk", preset.output_name("talk.mp4"))

    def test_a_target_outside_the_folder_is_refused_even_unsanitised(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        out_dir = os.path.join(folder, "out")
        os.makedirs(out_dir)
        outside = os.path.join(folder, "escaped.srt")
        with self.assertRaises(export_destination.OutsideTheFolder):
            export_destination.check_folder(outside, out_dir)
        inside = os.path.join(out_dir, "ok.srt")
        self.assertEqual(inside, export_destination.check_folder(inside, out_dir))

    def test_the_export_refuses_a_name_that_slips_past_the_sanitiser(self):
        """الحارس التاني: لو الاسم عدّى من التنضيف، الكتابة بره الفولدر بترفض.

        من غير التست ده، الحارس في `_export_srt` كود ميت: التنضيف بيمنع الحالة
        كلها، فمفيش حاجة هتحمر لو الحارس اتشال.
        """
        window = self.make(naming="{name}")
        window.batch.preset.output_name = lambda path: "../escaped"
        window.export(["srt"])

        outside = os.path.join(self.folder, "escaped.srt")
        self.assertFalse(os.path.exists(outside),
                         "the export wrote beside the output folder: %s" % outside)
        self.assertTrue(self.shown, "the export refused and said nothing")
        self.assertIn("escaped", self.shown[0])
