# -*- coding: utf-8 -*-
"""فحص التسليم اللي ما اشتغلش مش «عدّى».

`_delivery_ready` كانت `except Exception: return True`، والمسار التلقائي كان
بيقراها «عدّى» فبيسيب الملف «تم» من غير ما حد فحصه. الاستيراد اللي بيفشل
والاستثناء اللي جوّه الفحص حالتين مختلفتين، وكل واحدة بتتقاس لوحدها - لأن
إصلاح واحدة سايب التانية هو نفس العيب بشكل تاني.

الاستيراد بيتكسر من غير ما نلمس الملفات: `__import__` بيترفض لـdelivery_qa
في الاختبار ده بس.
"""
import builtins
import unittest
from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ACheckThatCannotRunIsNotAPass(WorkspaceFixture, unittest.TestCase):
    def setUp(self):
        from subflow_qt import window as window_module
        self.module = window_module

    def test_a_check_that_cannot_be_imported_is_not_a_pass(self):
        real_import = builtins.__import__

        def refuse(name, *args, **kwargs):
            if name == "delivery_qa":
                raise ImportError("delivery_qa is not there")
            return real_import(name, *args, **kwargs)

        with mock.patch.object(builtins, "__import__", refuse):
            verdict = self.module._delivery_ready({"verdict": "pass"})
        self.assertIsNone(verdict,
                          "an import failure was read as a passing check (%r)" % (verdict,))

    def test_a_check_that_throws_is_not_a_pass(self):
        import delivery_qa
        with mock.patch.object(delivery_qa, "ready", side_effect=RuntimeError("boom")):
            verdict = self.module._delivery_ready({"verdict": "pass"})
        self.assertIsNone(verdict,
                          "a check that threw was read as a passing check (%r)" % (verdict,))

    def test_a_real_pass_and_a_real_fail_still_come_through(self):
        """الحارس ما بقاش يبلع الحالتين اللي هو موجود عشانهم."""
        self.assertIs(self.module._delivery_ready({"verdict": "pass"}), True)
        self.assertIs(self.module._delivery_ready({"verdict": "fail"}), False)
        self.assertIsNone(self.module._delivery_ready(None),
                          "no report at all was read as a passing check")

    def test_a_burn_whose_check_could_not_run_goes_to_review(self):
        """التوصيل: الملف ما بيفضلش «تم» لما الفحص ما اشتغلش."""
        from subflow_qt.state import REVIEW
        engine, window = self.make(lang="en")
        folder, paths = self.files("one.mp4")
        window.add_paths(paths)
        entry = window.batch.files[0]
        burned = paths[0] + ".burned.mp4"
        window._delivery_check = lambda entry, path: None
        window._on_file_done(paths[0], "", "", 0, info={"auto": {"burned": burned}})
        self.assertEqual(entry.state, REVIEW,
                         "a file whose delivery check never ran stayed %r" % (entry.state,))
        self.assertEqual(entry.error, self.module.tr("delivery_check_could_not_run"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
