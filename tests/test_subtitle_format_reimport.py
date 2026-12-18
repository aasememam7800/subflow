# -*- coding: utf-8 -*-
"""Import real subtitle exports without saving over them under the wrong format."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine
import exports
import subtitles


class SubtitleReimportTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.rows = [[0.1, 1.4, "First cue"], [1.5, 3.2, "Second cue\nwith a break"]]
        self.edits = [[0.2, 1.3, "Changed cue"], [1.5, 3.2, "Second cue\nwith a break"]]

    def test_webvtt_export_edit_save_and_reparse_keeps_the_vtt_header(self):
        path = self.folder / "subtitles.vtt"
        exports.write_vtt(path, self.rows)
        original = path.read_bytes()
        self.assertEqual(engine.read_subs(str(path)), self.rows)
        self.assertEqual(engine.save_subs(str(path), self.edits), str(path))
        self.assertNotEqual(path.read_bytes(), original)
        self.assertTrue(path.read_bytes().startswith(b"WEBVTT\n"))
        self.assertIn(b"00:00:00.200 --> 00:00:01.300", path.read_bytes())
        self.assertNotIn(b"00:00:00,200 --> 00:00:01,300", path.read_bytes())
        self.assertEqual(engine.read_subs(str(path)), self.edits)
        self.assertEqual(path.with_suffix(".vtt.bak").read_bytes(), original)

    def test_ssa_export_edit_save_and_reparse_preserves_the_style_header(self):
        path = self.folder / "subtitles.ssa"
        exports.write_ssa(path, self.rows, font="Segoe UI", size=32, color="#FFCC00", position="Top")
        original = path.read_bytes()
        self.assertEqual(engine.read_subs(str(path)), self.rows)
        self.assertEqual(engine.save_subs(str(path), self.edits), str(path))
        self.assertEqual(path.read_bytes().split(b"Dialogue:")[0], original.split(b"Dialogue:")[0])
        self.assertIn(b"ScriptType: v4.00", path.read_bytes())
        self.assertIn(b"Style: Default,Segoe UI,32", path.read_bytes())
        self.assertEqual(engine.read_subs(str(path)), self.edits)
        self.assertEqual(path.with_suffix(".ssa.bak").read_bytes(), original)
        self.assertFalse(path.with_suffix(".srt").exists())

    def test_custom_vtt_layout_is_refused_without_rewriting_the_original(self):
        path = self.folder / "positioned.vtt"
        original = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000 line:20%\nFirst\n"
        path.write_bytes(original)
        self.assertEqual(len(engine.read_subs(str(path))), 1)
        with self.assertRaises(RuntimeError):
            engine.save_subs(str(path), self.edits)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(path.with_suffix(".vtt.bak").exists())

    def test_distinct_ssa_cue_styles_are_refused_and_preserved(self):
        path = self.folder / "styled.ssa"
        exports.write_ssa(path, self.rows)
        original = path.read_bytes().replace(b",Default,,0,0,0,,Second", b",Default,,20,0,0,,Second")
        path.write_bytes(original)
        self.assertIn(b",Default,,20,0,0,,Second", original)
        with self.assertRaises(RuntimeError):
            engine.save_subs(str(path), self.edits)
        self.assertEqual(path.read_bytes(), original)

    def test_failed_format_write_does_not_replace_the_original_with_partial_bytes(self):
        path = self.folder / "subtitles.vtt"
        exports.write_vtt(path, self.rows)
        original = path.read_bytes()

        def interrupted_save(temporary, _original, _rows):
            Path(temporary).write_bytes(b"BROKEN")
            raise OSError("simulated write error")

        with patch.object(subtitles, "write_edited_vtt", side_effect=interrupted_save):
            with self.assertRaises(OSError):
                engine.save_subs(str(path), self.edits)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(list(self.folder.glob(".subflow-save-*")))

    def test_all_four_qt_workflows_accept_own_vtt_and_ssa_exports(self):
        import i18n
        from PySide6 import QtCore, QtWidgets
        from subflow_qt.window import MainWindow
        from test_qt import FakeEngine

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        prior = i18n.language()
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, prior)
        fake = FakeEngine()
        fake.read_subs = engine.read_subs
        fake.save_subs = engine.save_subs
        window = MainWindow(fake, fake.load_settings())

        def close():
            window.close()
            window.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
            app.processEvents()

        self.addCleanup(close)
        for kind, export in (("vtt", exports.write_vtt), ("ssa", exports.write_ssa)):
            path = self.folder / f"from-export.{kind}"
            export(path, self.rows)
            # في الشاشة الواحدة مفيش أربع صفحات كل واحدة ليها منتقي، فالمدخل
            # اللي كان المنتقي بيمثله هو لوحة السطور نفسها: هي المكان الوحيد
            # اللي بيقرأ ملف ترجمة ويعرضه. التوجيه مش مدخل هنا لأنه بيصنّف
            # حسب الامتداد (srt/ass)، واللي بيخصنا إن المحرر يفتح ملفًا هو
            # نفسه اللي كتبه.
            window.lineset.load(str(path))
            self.assertEqual(window.lineset.path, str(path),
                             "the shell refused an export it wrote itself")
            self.assertEqual(window.lineset.path, str(path))
            self.assertEqual([line.text for line in window.lineset.lines],
                             [row[2] for row in self.rows])
        self.assertTrue(window.lineset.path.endswith(".ssa"))
        window.lineset.lines[0].text = "Edited on the page"
        window.lineset._dirty = True
        self.assertTrue(window.lineset.save())
        self.assertEqual(engine.read_subs(window.lineset.path)[0][2], "Edited on the page")


if __name__ == "__main__":
    unittest.main()
