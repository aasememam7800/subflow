# -*- coding: utf-8 -*-
"""السطر المحجوب ما يوصلش للملف اللي بيتصدّر، مش بس للحرق.

الحجب حقيقة على السطر في مستند الترجمة: السطر المترجم اللي طلع زي الأصل
بالظبط، أو أقصر من نص الأصل، بيتعلّم محجوب. الحرق بيحترمه (burn_copy_rows)
وبيسيب مكانه مسافة. التصدير ما كانش بيسأل أصلًا، فكل الصيغ - vtt وass وssa
وtxt وdocx وpdf - كانت بتطلّع نص المصدر على السطر اللي محدش ترجمه: المشاهد
بيقرا لغة مش لغته، والملف بيقول إنه مترجّم.
"""
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import editor_document as edoc  # noqa: E402
import engine  # noqa: E402
import subtitles  # noqa: E402


ROWS = [(0.0, 1.4, "Hello there."),
        (1.6, 3.2, "This line was never translated."),
        (3.4, 4.8, "This one is fine.")]


def blocked_file(folder, blocked=(1,)):
    path = os.path.join(folder, "clip.srt")
    subtitles.write_srt(path, ROWS)
    source = [(0.0, 1.4, "Hello there."),
              (1.6, 3.2, "هذا السطر لم يُترجم."),
              (3.4, 4.8, "هذا جيد.")]
    document = edoc.record_translation(ROWS, source, source_file="clip.mp4",
                                       target_lang="ar", target_file=path)
    for place in blocked:
        document.cues[place].blocked = True
    assert edoc.save_sidecar(document, path)
    return path


class TheBlockedLineIsBlankedInEveryExport(unittest.TestCase):
    def test_the_exported_rows_carry_a_space_where_the_line_is_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            path = blocked_file(folder)
            rows = subtitles.read_subs(path)
            out, blocked = engine.export_rows(path, rows)
            self.assertEqual([1], blocked)
            self.assertEqual(" ", out[1][2],
                             "the blocked line shipped its text in the export")
            self.assertEqual("Hello there.", out[0][2])
            self.assertEqual("This one is fine.", out[2][2])
            self.assertEqual([row[:2] for row in rows], [row[:2] for row in out],
                             "blanking moved a cue")

    def test_the_written_vtt_does_not_contain_the_blocked_text(self):
        with tempfile.TemporaryDirectory() as folder:
            path = blocked_file(folder)
            out_dir = os.path.join(folder, "out")
            os.makedirs(out_dir)
            with mock.patch.object(engine._vc, "OUT_DIR", out_dir):
                target, count = engine.export_subs(path, "vtt")
            with io.open(target, encoding="utf-8") as handle:
                text = handle.read()
            self.assertEqual(3, count)
            self.assertNotIn("never translated", text,
                             "the blocked line reached the exported file")
            self.assertIn("Hello there.", text)
            self.assertIn("This one is fine.", text)

    def test_every_line_blocked_is_refused_rather_than_exported_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            path = blocked_file(folder, blocked=(0, 1, 2))
            rows = subtitles.read_subs(path)
            with self.assertRaises(RuntimeError) as caught:
                engine.export_rows(path, rows)
            self.assertIn("blocked", str(caught.exception))

    def test_a_record_that_describes_another_file_is_not_trusted(self):
        """مستند مش واصف الملف ده ما بيتصدقش: الملف بيتصدّر زي ما هو، والسبب بيتكتب.

        التفضيض الجزئي أسوأ من مفيش: لو السطر اتغيّر بعد الحجب، الحجب على
        السطر ده مش حكم على اللي مكتوب دلوقتي.
        """
        with tempfile.TemporaryDirectory() as folder:
            path = blocked_file(folder)
            changed = subtitles.read_subs(path)
            changed[1] = (changed[1][0], changed[1][1], "This line was translated after all.")
            subtitles.write_srt(path, changed)
            rows = subtitles.read_subs(path)
            said = []
            with mock.patch.object(engine._vc, "log", said.append):
                out, blocked = engine.export_rows(path, rows)
            self.assertEqual([], blocked)
            self.assertEqual([row[2] for row in rows], [row[2] for row in out],
                             "a record that does not describe this file blanked a line")
            self.assertTrue(any("could not be applied" in str(line) for line in said),
                            "the export was as it is and nothing said why: %r" % (said,))

    def test_a_file_with_no_record_is_exported_as_it_is(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "plain.srt")
            subtitles.write_srt(path, ROWS)
            rows = subtitles.read_subs(path)
            out, blocked = engine.export_rows(path, rows)
            self.assertEqual([], blocked)
            self.assertEqual([row[2] for row in rows], [row[2] for row in out])


if __name__ == "__main__":
    unittest.main()
