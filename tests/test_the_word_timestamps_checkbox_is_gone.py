# -*- coding: utf-8 -*-
"""خانة «توقيت لكل كلمة» اتشالت، والقيمة المخزّنة مابقتش بتغيّر قرار الاستكمال.

العيب: التفريغ ما بقاش بيطلب word timestamps، والخانة في نافذة Tk فضلت موجودة
بتكتب settings["word_times"] وما بيقراهاش حد. وأسوأ: المفتاح ده كان في
FINGERPRINT_SETTINGS، يعني مفتاح محفوظ مالوش أثر على الناتج كان بيلغي استكمال
الشغل من غير ما يغيّر حاجة فيه.

الفحصين: مفيش حاجة في وحدة Tk بتكتب المفتاح، والقيمة المخزّنة مابتغيّرش هوية
الشغل.
"""
import ast
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import resume_marker  # noqa: E402

KEY = "word_times"


class NothingInTheWindowWritesIt(unittest.TestCase):
    def test_no_function_in_the_tk_module_stores_the_key(self):
        """المفتاح ما بقاش بيتكتب من الواجهة: الخانة والـhandler الاتنين اتشالوا."""
        path = os.path.join(ROOT, "video_clean.py")
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
        window = None
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "App":
                window = node
        self.assertIsNotNone(window, "the Tk window class App is gone; this test has no door")
        writers = []
        for node in ast.walk(window):
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
                target = node.slice
                if isinstance(target, ast.Constant) and target.value == KEY:
                    writers.append(getattr(node, "lineno", "?"))
        self.assertEqual(writers, [],
                         "the Tk window still writes settings[%r] at line(s) %r"
                         % (KEY, writers))


class AStoredKeyDoesNotChangeTheResume(unittest.TestCase):
    def settings(self, **overrides):
        base = {"language": "en", "timing": "fast", "denoise": False,
                "clean_video": False, "model": "small", "engine": "auto"}
        base.update(overrides)
        return base

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="fingerprint-")
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.source = os.path.join(self.folder, "clip.mp4")
        with open(self.source, "wb") as handle:
            handle.write(b"x" * 32)

    def fingerprint(self, settings):
        return resume_marker.fingerprint(self.source, self.source + ".srt", settings)

    def test_the_key_is_no_longer_part_of_the_fingerprint(self):
        self.assertNotIn(KEY, resume_marker.FINGERPRINT_SETTINGS,
                         "a saved no-op setting can still invalidate a resume")

    def test_true_false_and_absent_give_the_same_identity(self):
        present_true = self.fingerprint(self.settings(word_times=True))
        present_false = self.fingerprint(self.settings(word_times=False))
        absent = self.fingerprint(self.settings())
        self.assertEqual(present_true, absent,
                         "a stored word_times=True changed the work identity")
        self.assertEqual(present_false, absent,
                         "a stored word_times=False changed the work identity")

    def test_a_setting_that_changes_the_text_still_changes_the_identity(self):
        # الضابط: لو كل حاجة بقت نفس الهوية، الاختبار اللي فوق بيمرّ من غير معنى.
        english = self.fingerprint(self.settings(language="en"))
        arabic = self.fingerprint(self.settings(language="ar"))
        self.assertNotEqual(english, arabic,
                            "changing the language no longer changes the identity")


    def test_nothing_in_the_module_names_the_key_in_code(self):
        """الوحدة كلها ما بتسمّيش المفتاح في كود: أي كاتب أو قارئ لازم يسمّيه.

        الفحص القديم كان بيدوّر على تخزين Subscript جوّه كلاس App بس، فكاتب
        في مكان تاني - أو Checkbutton بيربط المفتاح - كان بيعدّي. الاسم نفسه
        في الكود هو الدليل: مفيش اسم، مفيش كاتب. التعليقات مستثناة لأنها
        بتشرح إيه اللي اتشال.
        """
        import io as _io
        import tokenize
        named = []
        module_path = os.path.join(ROOT, "video_clean.py")
        with _io.open(module_path, encoding="utf-8") as handle:
            for token in tokenize.generate_tokens(handle.readline):
                if token.type == tokenize.COMMENT:
                    continue
                if token.string.strip("'\"") == "word_times":
                    named.append(token.string)
        self.assertEqual(named, [],
                         "the module still names the key in code, so it is still written "
                         "or read somewhere: %r" % (named,))


if __name__ == "__main__":
    unittest.main()
