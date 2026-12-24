# -*- coding: utf-8 -*-
"""الشاشة ما بتعرضش خيار «توقيت لكل كلمة» تاني، والإعداد القديم ما بيرجّعه.

الميكانيزم اتشال في نفس البرانش (video_clean مابقتش تطلب word_timestamps)،
والسويتش لازم يمشي معاه: خيار في الواجهة مفيش وراه حاجة أسوأ من الاتنين.

اللي بيتحقق هنا من الباب اللي الشخص بيستعمله: بنبني الصفحة زي ما التطبيق
بيبنيها، وبنشوف إن مفيش تحكم للخيار ده. والإعداد القديم اللي لسه شايل
word_times لازم يفتح عادي وما يرجّعش التحكم.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

import video_clean  # noqa: E402
import engine  # noqa: E402
from subflow_qt import pages, strings  # noqa: E402


class FakeEngine:
    """المحرك اللي الصفحة بتقرا منه القوائم، من غير أي شغل حقيقي."""

    QUALITIES = list(engine.QUALITIES)
    LANGUAGES = list(engine.LANGUAGES)
    DEVICES = list(engine.DEVICES)

    def __init__(self):
        self.settings_saved = {}

    def load_settings(self):
        return dict(video_clean.default_settings())

    def save_settings(self, values):
        self.settings_saved.update(values)

    def translate_languages(self):
        return []

    def last_run(self):
        return None

    def log_exception(self, *_args, **_kwargs):
        pass

    def log(self, *_args, **_kwargs):
        pass

    def __getattr__(self, name):
        # أي حاجة تانية الصفحة بتسأل عنها: دالة بتعمل لا شيء، لأن الاختبار
        # بيسأل عن التحكم نفسه مش عن الشغل اللي وراه.
        return lambda *_args, **_kwargs: None


def checkboxes(widget):
    """كل صناديق الاختيار تحت الودجت، بأسمائها الظاهرة."""
    return [box.text().strip() for box in widget.findChildren(QtWidgets.QCheckBox)]


class NoPerWordTimingControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_the_transcribe_page_does_not_offer_it(self):
        page = pages.TranscribePage(FakeEngine(), dict(video_clean.default_settings()))
        self.addCleanup(page.deleteLater)
        self.assertFalse(hasattr(page, "words_cb"),
                         "the per-word timing checkbox is still built on the page")
        label = strings.STRINGS["word_times"][1] if "word_times" in getattr(
            strings, "STRINGS", {}) else "Per-word timing"
        self.assertNotIn(label, checkboxes(page),
                         "the page still shows %r: %r" % (label, checkboxes(page)))

    def test_the_settings_page_does_not_offer_it(self):
        page = pages.SettingsPage(FakeEngine(), dict(video_clean.default_settings()))
        self.addCleanup(page.deleteLater)
        self.assertFalse(hasattr(page, "words_cb"),
                         "the per-word timing checkbox is still built on the settings page")

    def test_a_stored_word_times_does_not_resurrect_the_control(self):
        """أي حد عنده المربع النهاردة عنده المفتاح مخزّن؛ ملفه لازم يفتح عادي."""
        stored = dict(video_clean.default_settings())
        stored["word_times"] = True
        for page_type in (pages.TranscribePage, pages.SettingsPage):
            page = page_type(FakeEngine(), stored)
            self.addCleanup(page.deleteLater)
            self.assertFalse(hasattr(page, "words_cb"),
                             "%s brought the control back from a stored key" % page_type.__name__)

    def test_the_string_is_gone_from_the_catalog(self):
        """النص نفسه اتشال، فمافيش ترجمة لخيار مش موجود.

        الجدول اسمه _TABLE؛ الاختبار بيقيسه هو، مش أي قاموس يلاقيه، عشان ما
        يعدّيش من غير ما يقيس حاجة.
        """
        table = getattr(strings, "_TABLE", None)
        self.assertIsInstance(table, dict, "the strings table moved; this test measures nothing")
        self.assertNotIn("word_times", table,
                         "the catalog still carries a label for a control that is gone")


if __name__ == "__main__":
    unittest.main()
