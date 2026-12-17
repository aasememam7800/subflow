# -*- coding: utf-8 -*-
"""اختبارات صفحة الحرق مع فحص التسليم: الفشل لازم يبان، والعدّاد لازم يقول الأرقام.

الفحص نفسه متغطي في tests/test_delivery_qa.py؛ اللي بيتختبر هنا هو إن النتيجة
بتوصل للمستخدم فعلًا: الحكم، وأرقام السطور اللي فشلت، وإن زرار الفحص بيعيد
الفحص على نفس الملف المحروق.
"""

import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PySide6 import QtWidgets

import delivery_qa
import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine, wait_until


def report(verdict, checks):
    return {"verdict": verdict, "checks": checks, "cues": 3, "profile": {},
            "summary": {"failed": 0, "unverified": 0, "advisory": 0,
                        "passed": len(checks), "skipped": 0}}


class BurnDeliveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self):
        engine = FakeEngine({})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.burn)
        self.app.processEvents()
        page = window.burn
        video = os.path.join(engine.tmp, "clip.mp4")
        srt = os.path.join(engine.tmp, "clip.srt")
        with open(video, "w", encoding="utf-8") as handle:
            handle.write("video")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n")
        page.set_inputs(video, srt)
        return engine, page

    def run_burn(self, page):
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        return page.result_text.text()

    def test_a_failing_check_is_shown_as_not_ready_with_cue_numbers(self):
        _engine, page = self.make()
        failed = [delivery_qa._result("speed", delivery_qa.HARD, delivery_qa.FAIL,
                                     2, [1, 3], 24.0, 18.0),
                  delivery_qa._result("glyphs", delivery_qa.HARD, delivery_qa.PASS)]
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value=report(delivery_qa.VERDICT_FAIL, failed)):
            text = self.run_burn(page)
        self.assertIn("not ready", text.lower())
        self.assertIn("1, 3", text)
        self.assertIn("24", text)

    def test_a_passing_check_says_the_file_is_ready(self):
        _engine, page = self.make()
        passed = [delivery_qa._result("speed", delivery_qa.HARD, delivery_qa.PASS,
                                      0, (), 12.0, 18.0)]
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value=report(delivery_qa.VERDICT_PASS, passed)):
            text = self.run_burn(page)
        self.assertIn("passed", text.lower())
        self.assertNotIn("not ready", text.lower())

    def test_an_unverified_check_is_never_shown_as_ready(self):
        _engine, page = self.make()
        unknown = [delivery_qa._result("glyphs", delivery_qa.HARD, delivery_qa.UNVERIFIED,
                                       note="no_renderer")]
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value=report(delivery_qa.VERDICT_UNVERIFIED, unknown)):
            text = self.run_burn(page)
        self.assertIn("not verified", text.lower())
        self.assertIn("ffmpeg", text.lower())

    def test_the_check_button_rechecks_the_last_burned_file(self):
        _engine, page = self.make()
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value=report(delivery_qa.VERDICT_PASS, [])) as check:
            self.run_burn(page)
            # الفحص التاني بيقرا الملف المحروق من القرص، فبيتأكد إنه موجود الأول
            with open(page.last_output, "w", encoding="utf-8") as handle:
                handle.write("burned")
            self.assertTrue(page.check_btn.isVisible())
            page.check_delivery()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        self.assertEqual(check.call_count, 2)

    def test_a_short_gap_the_tool_made_is_not_put_on_the_user(self):
        """الفحص اللي بيطلب تعديل حاجة الأداة عملتها بقصد بيبقى ضوضاء."""
        _engine, page = self.make()
        gap = delivery_qa._result("gap", delivery_qa.ADVISORY, delivery_qa.FAIL,
                                  3, [4, 9], None, 0.08, note="tidied")
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value=report(delivery_qa.VERDICT_PASS, [gap])):
            text = self.run_burn(page)
        self.assertIn("on purpose", text.lower())
        self.assertNotIn("over the limit", text.lower())

    def test_a_failed_burn_shows_no_verdict(self):
        engine, page = self.make()
        engine.behavior[os.path.basename(page.video_picker.path())] = "fail"
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        text = page.result_text.text()
        self.assertIn("failed", text.lower())
        self.assertNotIn("ready", text.lower())
