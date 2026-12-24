# -*- coding: utf-8 -*-
"""نص «استنى» بيوعد بس بالحاجة اللي على الشاشة فعلًا.

بعد ما الشخص يختار «استنى»، النافذة بتكتب على الصفحة إن القفل ما بيحصلش على شغل
شغّال وإن فيه طريق للخروج. النص ده كان بيقول «أو ألغيه» على كل صفحة، وصفحة
الإعدادات مالهاش زرار إلغاء: استيراد الذاكرة معاملة واحدة، ما بيتوقفش في النص.
فالوعد كان بزرار مش موجود، والطريق الوحيد كان X تاني والسؤال مرة كمان.

الاختبار بيدخل من الباب: قفل حقيقي على نافذة ظاهرة، والسؤال، واختيار «استنى»،
وبعدين النص اللي الشخص بيقراه.
"""
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

from subflow_qt import strings  # noqa: E402
from subflow_qt import window as window_module  # noqa: E402

if HAVE_QT:
    from subflow_qt import pages, pages_tools  # noqa: E402

    class BusyThread(QtCore.QThread):
        """عامل حقيقي لسه شغال، فالصفحة مشغولة فعلًا."""

        def __init__(self):
            super(BusyThread, self).__init__()
            self.really_stop = False

        def run(self):
            while not self.really_stop:
                time.sleep(0.01)

    class BusyPage(QtWidgets.QWidget):
        """صفحة مشغولة، والاختبار بيقول إن كان ليها زرار إلغاء ولا لأ."""

        def __init__(self, cancel_control):
            super(BusyPage, self).__init__()
            self.runner = BusyThread()
            self.runner.start()
            self.cancelled = 0
            self.status = QtWidgets.QLabel(self)
            if cancel_control is not None:
                self.has_cancel_control = lambda: cancel_control

        def is_busy(self):
            return self.runner.isRunning()

        def cancel(self):
            self.cancelled += 1


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WaitTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def tearDown(self):
        for page in getattr(self, "_pages", []):
            runner = getattr(page, "runner", None)
            if runner is not None:
                runner.really_stop = True
                if not runner.wait(2000):
                    runner.terminate()
                    runner.wait(2000)

    def wait_text_for(self, page):
        """قفل حقيقي، والسؤال، و«استنى» - وبعدين النص اللي على الصفحة."""
        self._pages = getattr(self, "_pages", [])
        self._pages.append(page)
        original = window_module.CLOSE_GRACE_MS
        window_module.CLOSE_GRACE_MS = 100
        self.addCleanup(setattr, window_module, "CLOSE_GRACE_MS", original)
        dialog = window_module._BusyPageDialog(page)
        self.addCleanup(dialog.deleteLater)
        dialog.ask_wait_or_force = lambda: False
        dialog.show()
        event = QtGui.QCloseEvent()
        dialog.closeEvent(event)
        self.app.processEvents()
        self.assertFalse(event.isAccepted(), "the close was accepted over running work")
        return page.status.text()

    def test_a_page_without_a_cancel_control_is_told_the_truth(self):
        text = self.wait_text_for(BusyPage(cancel_control=None))

        self.assertEqual(text, strings.tr("close_page_still_running_no_cancel"))
        self.assertNotIn(strings.tr("cancel"), text,
                         "the text still promises a cancel control this page does not have")

    def test_a_page_with_a_cancel_control_is_told_to_press_it(self):
        text = self.wait_text_for(BusyPage(cancel_control=True))

        self.assertEqual(text, strings.tr("close_page_still_running_short"))
        self.assertIn(strings.tr("cancel"), text,
                      "the text does not name the control that is on screen")

    def test_the_question_does_not_promise_a_cancel_this_page_cannot_do(self):
        page = BusyPage(cancel_control=False)
        self._pages = getattr(self, "_pages", [])
        self._pages.append(page)
        dialog = window_module._BusyPageDialog(page)
        self.addCleanup(dialog.deleteLater)

        box, _wait, force = dialog._build_the_question()

        self.assertEqual(box.text(), strings.tr("close_page_still_running_uncancellable"))
        self.assertEqual(force.text(), strings.tr("close_page_close_anyway_keeps_running"))
        self.assertNotEqual(force.text(), strings.tr("close_page_close_anyway"),
                            "the button still says the work is cancelled on a page that cannot cancel it")

    def test_the_question_still_says_cancelled_where_the_work_is_cancelled(self):
        page = BusyPage(cancel_control=True)
        self._pages = getattr(self, "_pages", [])
        self._pages.append(page)
        dialog = window_module._BusyPageDialog(page)
        self.addCleanup(dialog.deleteLater)

        box, _wait, force = dialog._build_the_question()

        self.assertEqual(box.text(), strings.tr("close_page_still_running"))
        self.assertEqual(force.text(), strings.tr("close_page_close_anyway"))

    def test_the_two_texts_are_not_the_same_in_either_language(self):
        pair = strings._TABLE["close_page_still_running_short"]
        other = strings._TABLE["close_page_still_running_no_cancel"]
        for language in (0, 1):
            self.assertNotEqual(pair[language], other[language],
                                "the two cases read the same, so the page decides nothing")
        for language in (0, 1):
            self.assertIn(strings._TABLE["cancel"][language], pair[language],
                          "the short text does not name the button")
            self.assertNotIn(strings._TABLE["cancel"][language], other[language],
                             "the no-cancel text promises a button")

    def test_the_settings_page_answers_that_it_has_no_cancel_control(self):
        # من غير نسخة: الجواب مش متوقف على حالة، فمهما كانت الصفحة مشغولة
        # بالاستيراد النص ما بيوعدش بزرار
        self.assertFalse(pages.SettingsPage.has_cancel_control(None),
                         "the settings page claims a cancel control it does not show")

    def test_the_tools_page_promises_its_button_only_while_it_is_there(self):
        class BareToolPage(pages_tools._ToolPage):
            """القاعدة نفسها، من غير واجهة كاملة: السؤال عن الزرار بس."""

            def __init__(self):
                QtWidgets.QWidget.__init__(self)
                self.busy = False
                self.cancel_btn = QtWidgets.QPushButton(self)

        page = BareToolPage()

        page.busy = True
        page.cancel_btn.setVisible(True)
        self.assertTrue(page.has_cancel_control(),
                        "a busy tool page with its cancel button on screen claims none")

        page.cancel_btn.hide()
        self.assertFalse(page.has_cancel_control(),
                         "a hidden cancel button was still promised")

        page.cancel_btn.setVisible(True)
        page.busy = False
        self.assertFalse(page.has_cancel_control(),
                         "an idle page promised a cancel control")


if __name__ == "__main__":
    unittest.main()
