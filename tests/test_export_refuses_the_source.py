# -*- coding: utf-8 -*-
"""زرار التصدير ما بيكتبش فوق ملف الترجمة اللي قرا منه.

الباب اللي العيب بيدخل منه هو `window._export_srt`: الفولدر والتسمية الاتنين
بيكتبهم المستخدم، فممكن يجتمعوا على مسار ملف الترجمة اللي المحرر فاتحه. الاختبار
ده بيدوس على نفس الباب (زرار التصدير على نافذة حقيقية وملف حقيقي على القرص)،
مش على الدالة اللي بتقارن المسارات.

الدليل إن الملف بيتخرب مش إن الساعة بتتغيّر: ملف الترجمة فيه كارت نصّه فاضي
(كارت تفريغ الشاشة، وموجود في ملفات ناس كتير)، والقارئ بيعدّي الكروت الفاضية.
يعني سطور الشباك أقل من سطور الملف، والتصدير على نفس المسار بيكتب سطور الشباك
بس - الكارت الفاضي بيختفي من ملف المستخدم، والـ.bak هو النسخة الوحيدة الباقية.

شيل الحارس من `_export_srt` والاختبارين الأولانيين بيقعوا: الملف بيتغيّر، ومفيش
رسالة. والاختبارات التانية موجودة عشان الحارس ما يبقاش بيرفض كل حاجة: تصدير
لفولدر تاني لازم يشتغل، والحفظ العادي (المحرر بيحفظ في الملف اللي فاتحه) لازم
يفضل شغّال - الحارس على باب التصدير، مش على الكتابة.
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
    from subflow_qt import theme  # noqa: E402
    from subflow_qt.strings import tr  # noqa: E402
    from subflow_qt.window import MainWindow  # noqa: E402
    from test_qt import FakeEngine, make_video  # noqa: E402
    from qt_teardown import destroy  # noqa: E402
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

# كارت نصّه فاضي بين كرتين: القارئ بيسيبه (نصّه فاضي) فالملف المفروض يفضل زي ما هو
SOURCE_SRT = ("1\n00:00:00,000 --> 00:00:02,000\nfirst line\n\n"
              "2\n00:00:02,000 --> 00:00:03,000\n\n"
              "3\n00:00:03,000 --> 00:00:05,000\nlast line\n\n")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ExportRefusesTheSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, naming="{name}"):
        """نافذة حقيقية، ملف ترجمة حقيقي، والفولدر والتسمية اللي المستخدم بيكتبهم."""
        i18n.set_language("en")
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        fake = FakeEngine(folder=self.folder)
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(destroy, window)

        self.source = os.path.join(self.folder, "talk.srt")
        # newline="\n" صريح: الملف بيتكتب بنهايات سطور محددة، فالتست عارف
        # بالظبط اللي على القرص ويقدر يتأكد منه. من غير كده، الوضع الافتراضي
        # بيترجم \n لـ\r\n على ويندوز، والتست اللي بيقارن بايتات \n بيفشل
        # على المنصة الوحيدة اللي العيب ده بيظهر فيها (shard 3 بيجري على
        # windows-latest).
        with open(self.source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(SOURCE_SRT)
        self.original = self.read_bytes(self.source)

        video = make_video(self.folder, "talk.mp4")
        window.add_paths([video])
        self.entry = window.batch.files[0]
        window.lineset.load(self.source)
        window.batch.preset.naming = naming
        window.batch.preset.out_dir = self.folder

        self.shown = []
        real = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(
            lambda *args, **kwargs: self.shown.append(args[-1]))
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real))
        return window

    def read_bytes(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def read_text(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def target_for(self, window, folder):
        return os.path.join(folder, window.batch.preset.output_name(self.entry.path) + ".srt")

    def test_the_window_reads_every_line_the_file_holds(self):
        """الشباك بقى بيقرا الكارت الفاضي، فالفايل والشباك متفقين على العدد.

        قبل #349 القارئ كان بيرمي الكارت اللي نصّه فاضي، فالشباك كان بيقرا
        سطرين من تلاتة - وده كان الخسارة اللي بتخلّي الكتابة فوق الملف
        كارثة. القارئ بقى بيحتفظ بيه (subtitles.is_blank)، فالخسارة دلوقتي
        مش في العدد: هي إن الملف نفسه بيتستبدل باللي الشباك شايفه، بأي فرق
        بينهم - ترميز، تنسيق، أو كارت الشباك مش بيمثّله.
        """
        window = self.make()
        self.assertEqual(3, len(window.lineset.lines))
        self.assertIn(b"\n\n2\n00:00:02,000 --> 00:00:03,000\n\n", self.original)

    def test_an_export_to_the_source_path_refuses_and_the_file_is_untouched(self):
        window = self.make()
        self.assertEqual(self.source, self.target_for(window, self.folder))

        window.export(["srt"])

        self.assertEqual(self.original, self.read_bytes(self.source),
                         "the export wrote over the subtitle it read")
        self.assertTrue(self.shown, "the export refused and said nothing")
        self.assertIn(export_destination.resolved(self.source), self.shown[0])
        self.assertIn(tr("export_is_the_source") % export_destination.resolved(self.source),
                      self.shown[0])
        self.assertEqual("", self.entry.srt,
                         "the refused export still pointed the file at the source")

    def test_an_export_through_a_symlink_to_the_source_refuses(self):
        """مسار تاني خالص، ونفس الملف: الاسم مش هو الحقيقة."""
        window = self.make()
        links = os.path.join(self.folder, "exports")
        os.makedirs(links)
        alias = self.target_for(window, links)
        try:
            os.symlink(self.source, alias)
        except (OSError, NotImplementedError) as error:  # pragma: no cover
            self.skipTest("this machine cannot make a symlink: %s" % error)
        window.batch.preset.out_dir = links
        self.assertNotEqual(self.source, alias)

        window.export(["srt"])

        self.assertEqual(self.original, self.read_bytes(self.source),
                         "the export wrote through the link over the subtitle it read")
        self.assertTrue(self.shown, "the export refused and said nothing")
        self.assertTrue(os.path.islink(alias), "the link itself was written over")

    def test_a_source_with_windows_line_endings_is_still_refused(self):
        """ملف بنهايات سطور ويندوز: ده حال أي ملف جاي من ويندوز، والحارس ما بيسألش عن شكله."""
        window = self.make()
        with open(self.source, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(SOURCE_SRT)
        self.original = self.read_bytes(self.source)
        self.assertIn(b"\r\n", self.original, "the fixture did not write CRLF")
        window.lineset.load(self.source)

        window.export(["srt"])

        self.assertEqual(self.original, self.read_bytes(self.source),
                         "the export rewrote a source with Windows line endings")
        self.assertTrue(self.shown, "the export refused and said nothing")

    def test_an_export_to_another_folder_still_writes(self):
        """الحارس ما يبقاش بيرفض كل تصدير: فولدر تاني بيكتب عادي."""
        window = self.make()
        out = os.path.join(self.folder, "out")
        os.makedirs(out)
        window.batch.preset.out_dir = out

        window.export(["srt"])

        target = self.target_for(window, out)
        self.assertTrue(os.path.isfile(target), "the export did not write to another folder")
        self.assertEqual([], self.shown, "a normal export was refused")
        self.assertEqual(self.original, self.read_bytes(self.source))
        self.assertEqual(target, self.entry.srt)
        written = self.read_text(target)
        self.assertIn("first line", written)
        self.assertIn("last line", written)

    def test_the_editor_still_saves_the_file_it_opened(self):
        """الحارس على باب التصدير: حفظ المحرر في الملف اللي فاتحه لسه شغّال."""
        window = self.make()
        window.lineset.set_text(0, "typed by the person")
        self.assertTrue(window.lineset.save(), "the editor stopped saving the open file")
        self.assertIn("typed by the person", self.read_text(self.source))


if __name__ == "__main__":
    unittest.main(verbosity=2)
