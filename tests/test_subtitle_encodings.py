# -*- coding: utf-8 -*-
"""An encoding choice must come before a lossless subtitle import."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import subtitles

SRT = "1\n00:00:00,000 --> 00:00:01,000\n{}\n\n"
LEGACY = [("cp1251", "Здравствуйте, мир!"), ("cp1255", "שלום עולם"),
          ("shift_jis", "こんにちは世界"), ("gb18030", "你好，世界！"),
          ("cp949", "안녕하세요 세계"), ("iso-8859-1", "Straße, déjà vu"),
          ("cp1252", "Straße — déjà vu")]


class SubtitleEncodingTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def file(self, encoding, text, name=None):
        path = self.folder / (name or f"{encoding}.srt")
        path.write_bytes(SRT.format(text).encode(encoding))
        return path

    def test_all_legacy_cases_choose_instead_of_opening_wrong_letters(self):
        for codec, text in LEGACY:
            with self.subTest(codec=codec):
                path = self.file(codec, text)
                with self.assertRaises(subtitles.SubtitleEncodingNeeded) as request:
                    subtitles.read_subs(path)
                # Some code pages decode these exact bytes identically. Their
                # labels can be grouped, but the correct text must be offered.
                previews = request.exception.previews
                correct = [candidate for candidate in previews if text in previews[candidate]]
                self.assertEqual(len(correct), 1)
                self.assertGreaterEqual(len(previews), 2)
                self.assertEqual(subtitles.read_subs(path, encoding=correct[0]), [[0, 1, text]])
                subtitles.remember_subtitle_encoding(path, correct[0], request.exception.source_digest)
                self.assertEqual(subtitles.read_subs(path), [[0, 1, text]])

    def test_utf16_with_or_without_bom_uses_subtitle_timestamps_and_has_a_cue(self):
        text = "سلام 日本語 안녕하세요"
        for codec in ("utf-16", "utf-16-le", "utf-16-be", "utf-8-sig", "utf-8"):
            with self.subTest(codec=codec):
                self.assertEqual(subtitles.read_subs(self.file(codec, text)), [[0, 1, text]])

    def test_replacing_the_bytes_invalidates_a_prior_encoding_choice(self):
        path = self.file("cp1251", "Здравствуйте, мир!", "replace.srt")
        with self.assertRaises(subtitles.SubtitleEncodingNeeded) as request:
            subtitles.read_subs(path)
        self.file("cp1255", "שלום עולם", "replace.srt")
        with self.assertRaises(subtitles.SubtitleDecodeError):
            subtitles.remember_subtitle_encoding(path, "cp1251", request.exception.source_digest)
        subtitles.remember_subtitle_encoding(path, "cp1255")
        self.assertEqual(subtitles.read_subs(path), [[0, 1, "שלום עולם"]])
        self.file("cp1251", "Здравствуйте, мир!", "replace.srt")
        with self.assertRaises(subtitles.SubtitleEncodingNeeded):
            subtitles.read_subs(path)

    def test_binary_or_oversized_data_cannot_be_read_by_a_fallback_codec(self):
        path = self.folder / "not-subs.srt"
        path.write_bytes(b"fake\x00binary\x00data")
        with self.assertRaises(subtitles.SubtitleDecodeError):
            subtitles.read_subs(path)
        with patch.object(subtitles, "_MAX_SUBTITLE_BYTES", 2):
            with self.assertRaises(subtitles.SubtitleDecodeError):
                subtitles.read_subs(path)

    def test_burn_does_not_copy_unreadable_legacy_bytes_to_a_utf8_destination(self):
        import video_clean
        path = self.file("cp1251", "Здравствуйте, мир!")
        target = self.folder / "burn.srt"
        with self.assertRaises(subtitles.SubtitleEncodingNeeded):
            video_clean.write_burnable_srt(str(path), str(target))
        self.assertFalse(target.exists())
        subtitles.remember_subtitle_encoding(path, "cp1251")
        video_clean.write_burnable_srt(str(path), str(target))
        self.assertIn("Здравствуйте, мир!", target.read_text(encoding="utf-8"))


class SubtitleEncodingPickerTests(unittest.TestCase):
    def test_qt_explicit_choice_and_cancel_preserve_the_current_file(self):
        import i18n
        from PySide6 import QtCore, QtWidgets
        from subflow_qt.widgets import SubtitleEncodingDialog, SubtitlePathPicker
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        old, new = directory / "old.srt", directory / "new.srt"
        old.write_text(SRT.format("The current file stays open."), encoding="utf-8")
        new.write_bytes(SRT.format("שלום עולם").encode("cp1255"))
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        prior = i18n.language()
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, prior)
        picker = SubtitlePathPicker((".srt",))
        self.assertTrue(picker.set_path(str(old)))
        changes = []
        picker.pathChanged.connect(changes.append)

        def decide(dialog):
            self.assertIs(QtCore.QThread.currentThread(), app.thread())
            self.assertEqual(dialog.choice, "")
            self.assertEqual(dialog.encodings.currentData(), "")
            index = dialog.encodings.findData("cp1255")
            self.assertGreater(index, 0)
            dialog.encodings.setCurrentIndex(index)
            self.assertIn("שלום עולם", dialog.preview.toPlainText())
            dialog._choose()
            return QtWidgets.QDialog.Accepted

        with patch.object(SubtitleEncodingDialog, "exec", return_value=QtWidgets.QDialog.Rejected):
            self.assertFalse(picker.set_path(str(new)))
        self.assertEqual(picker.path(), str(old))
        self.assertEqual(changes, [])
        with patch.object(SubtitleEncodingDialog, "exec", decide):
            self.assertTrue(picker.set_path(str(new)))
        self.assertEqual(changes, [str(new)])
        self.assertEqual(subtitles.read_subs(new), [[0, 1, "שלום עולם"]])
        picker.close()
        picker.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)


    def test_only_subtitle_files_are_asked_about_their_encoding(self):
        import documents
        from PySide6 import QtWidgets
        from subflow_qt.widgets import SubtitleEncodingDialog, SubtitlePathPicker
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        picker = SubtitlePathPicker((".srt", ".txt") + tuple(documents.SUPPORTED))
        plain = directory / "notes.txt"
        plain.write_text("Just a text file, not a subtitle.", encoding="utf-8")
        document = directory / ("report" + documents.SUPPORTED[0])
        document.write_bytes(b"the picker is under test, not the document parser")
        asked = []

        def refuse(*_args):
            asked.append(1)
            return QtWidgets.QDialog.Rejected

        with patch.object(SubtitleEncodingDialog, "exec", side_effect=refuse):
            self.assertTrue(picker.set_path(str(plain)))
            self.assertTrue(picker.set_path(str(document)))
        self.assertEqual(asked, [],
                         "a text or document file has no subtitle encoding to ask about")

        legacy = directory / "legacy.srt"
        legacy.write_bytes(SRT.format("שלום עולם").encode("cp1255"))
        with patch.object(SubtitleEncodingDialog, "exec", side_effect=refuse):
            self.assertFalse(picker.set_path(str(legacy)))
        self.assertEqual(len(asked), 1, "a legacy subtitle must still ask")


if __name__ == "__main__":
    unittest.main()
