# -*- coding: utf-8 -*-
"""المسار النصي والمستندات بيمشوا على المحرك اللي المستخدم اختاره.

العيب: `translate_document` و`translate_text_file` بياخدوا `engine_name` ويرموه،
وبينادوا `translate_texts` اللي طريق Argos بس. فالمستخدم اللي مختار Hy-MT3 أو
DeepL كان بياخد Argos، أو رسالة «مفيش حزمة للاتجاه ده» - اختيار بيبان شغال
ومش شغال. الاختبار بيثبت إن الاسم بيوصل للتوجيه، وإن المحرك التاني مش بيقع على
Argos في صمت.

الملف ده بيستورد engine (وengine بيستورد video_clean)، فتشغيله محليًا محتاج Tk؛
CI بيشغّله.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402


class TextRouteEngineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.text = os.path.join(self.folder, "notes.txt")
        with open(self.text, "w", encoding="utf-8") as handle:
            handle.write("one\ntwo\n")
        self.csv = os.path.join(self.folder, "rows.csv")
        with open(self.csv, "w", encoding="utf-8") as handle:
            handle.write("source,target\none,واحد\n")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def patch_rows(self, behaviour):
        """يستبدل translate_rows ويسجّل المحرك اللي وصل، ويرجّع الصفوف."""
        seen = []
        real = engine._translate.translate_rows

        def fake(models_dir, src, dst, rows, engine=None, progress=None,
                 cancel=None, log=None, glossary=None, qa_out=None):
            seen.append(engine)
            return behaviour(rows)

        engine._translate.translate_rows = fake
        self.addCleanup(lambda: setattr(engine._translate, "translate_rows", real))
        return seen

    def test_a_text_file_runs_on_the_chosen_engine(self):
        seen = self.patch_rows(lambda rows: [[r[0], r[1], "ترجمة " + r[2]] for r in rows])
        target, count = engine.translate_text_file(self.text, "en", "ar", "hy-mt3",
                                                   None, None)
        self.assertEqual(seen, ["hy-mt3"])
        self.assertEqual(count, 2)
        with open(target, encoding="utf-8-sig") as handle:
            self.assertIn("ترجمة one", handle.read())

    def test_a_document_runs_on_the_chosen_engine(self):
        seen = self.patch_rows(lambda rows: [[r[0], r[1], "ترجمة " + r[2]] for r in rows])
        target, count = engine.translate_document(self.csv, "en", "ar", "deepl",
                                                  None, None)
        self.assertEqual(seen, ["deepl"])
        self.assertGreaterEqual(count, 1)
        self.assertTrue(os.path.exists(target))

    def test_an_engine_that_cannot_run_does_not_fall_back_to_argos(self):
        # رسالة المحرك نفسه، مش رسالة حزمة Argos الناقصة
        real = engine._translate.translate_rows

        def boom(*args, **kwargs):
            raise RuntimeError("deepl: the API key was rejected")

        engine._translate.translate_rows = boom
        self.addCleanup(lambda: setattr(engine._translate, "translate_rows", real))
        with self.assertRaises(RuntimeError) as caught:
            engine.translate_text_file(self.text, "en", "ar", "deepl", None, None)
        self.assertIn("deepl", str(caught.exception))
        self.assertNotIn("No translation package", str(caught.exception))

    def test_auto_still_goes_through_the_same_router(self):
        seen = self.patch_rows(lambda rows: [[r[0], r[1], r[2]] for r in rows])
        engine.translate_text_file(self.text, "en", "ar", "auto", None, None)
        self.assertEqual(seen, ["auto"])


if __name__ == "__main__":
    unittest.main()
