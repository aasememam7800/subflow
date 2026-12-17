# -*- coding: utf-8 -*-
"""المحركات كلها في القايمة، والسبب بيتكتب جنب الاختيار مش بيتشال.

قرار المنتج: النسخة دي فيها المحلي والأونلاين مع بعض. مفيش محرك بيتشال من
القايمة عشان إعداد مقفول أو مفتاح ناقص، ومفيش أي حاجة اسمها ترخيص أو نسخة
مدفوعة في النسخ اللي قبل التجارية. اللي بيتغيّر هو إن المحرك يشتغل ولا لأ،
والسبب بيظهر جنبه في صفحة الترجمة.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import translate  # noqa: E402

ALL_ENGINES = ("auto", "hy-mt3", "argos", "mymemory", "deepl", "google_cloud")
BANNED = ("soon", "coming", "later", "future", "commercial", "beta", "trial",
          "paid", "licen", "upgrade", "قريب", "لاحق", "مدفوع", "تجاري", "ترخيص",
          "نسخة مدفوعة", "ترقية")


def codes(settings=None):
    return [code for _label, code in translate.engine_choices(settings)]


class EngineListTests(unittest.TestCase):
    def setUp(self):
        self._allowed = translate.online_allowed()
        translate.set_online_allowed(False)
        translate.configure({})

    def tearDown(self):
        translate.configure({})
        translate.set_online_allowed(self._allowed)

    def test_every_engine_is_listed_with_nothing_saved(self):
        listed = codes({})
        for name in ALL_ENGINES:
            self.assertIn(name, listed)

    def test_settings_never_remove_an_engine(self):
        base = codes({})
        variants = [{"online_engines": False}, {"online_engines": True},
                    {"deepl_key": ""}, {"deepl_key": "k", "google_cloud_key": "k2"},
                    {"online_engines": True, "deepl_key": "k"}]
        for settings in variants:
            self.assertEqual(codes(settings), base, settings)

    def test_no_label_promises_a_future_release_or_a_licence(self):
        for label, _code in translate.engine_choices({}):
            lowered = label.lower()
            for word in BANNED:
                self.assertNotIn(word, lowered, label)

    def test_an_online_engine_says_why_it_cannot_run(self):
        # مقفول: السبب هو القفل، مش اختفاء الاختيار
        self.assertEqual(translate.engine_blocker("mymemory", {}), "online_off")
        self.assertEqual(translate.engine_note("mymemory", {}), "online_off")
        translate.set_online_allowed(True)
        self.assertEqual(translate.engine_blocker("mymemory", {}), "")
        self.assertEqual(translate.engine_note("mymemory", {}), "online")
        # مفتاح ناقص: السبب هو المفتاح
        self.assertEqual(translate.engine_blocker("deepl", {}), "key_missing")
        self.assertEqual(translate.engine_note("deepl", {}), "key_missing")
        self.assertEqual(translate.engine_note("google_cloud", {}), "key_missing")

    def test_a_key_from_any_source_makes_the_engine_ready(self):
        translate.set_online_allowed(True)
        # من الإعدادات (النسخ القديمة اللي المفتاح فيها في الملف)
        self.assertEqual(translate.engine_blocker("deepl", {"deepl_key": "file-key"}), "")
        self.assertEqual(translate.engine_note("deepl", {"deepl_key": "file-key"}), "keyed")
        # من Credential Manager: configure هو المسار اللي بيحط المفتاح في API_KEYS
        translate.configure({"google_cloud": "stored-key"})
        self.assertEqual(translate.engine_blocker("google_cloud", {}), "")
        self.assertEqual(translate.engine_note("google_cloud", {}), "keyed")
        # محرك بمفتاح مش بيتأثر بمفتاح محرك تاني
        self.assertEqual(translate.engine_blocker("deepl", {}), "key_missing")

    def test_an_offline_engine_has_no_note(self):
        for name in ("auto", "hy-mt3", "argos"):
            self.assertEqual(translate.engine_blocker(name, {}), "")
            self.assertEqual(translate.engine_note(name, {}), "")


try:
    from PySide6 import QtWidgets
    from subflow_qt import pages_tools
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False


class _StubEngine:
    """نفس شكل المحرك في المسار ده بس، ومن غير ffmpeg ولا whisper."""
    APP_VERSION = "0.0.0"

    def __init__(self, settings):
        self.settings = settings

    def translate_languages(self):
        return [("Arabic", "ar"), ("English", "en")]

    def translate_engines(self, settings=None):
        return translate.engine_choices(settings if settings is not None else self.settings)

    def default_engine(self):
        return "auto"

    def online_engine(self, name):
        return translate.is_online_engine(name)

    def online_allowed(self):
        return translate.online_allowed()

    def engine_blocker(self, name, settings=None):
        return translate.engine_blocker(name, settings if settings is not None else self.settings)

    def engine_needs_key(self, name):
        return translate.engine_needs_key(name)

    def engine_note(self, name, settings=None):
        return translate.engine_note(name, settings if settings is not None else self.settings)

    def translate_missing(self, src, dst):
        return []

    def translate_model_mb(self, missing):
        return 0

    def log_exception(self, note):
        pass

    def save_settings(self, settings):
        pass


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class PickerTests(unittest.TestCase):
    """القايمة نفسها، والنص اللي جنبها، من غير محرك حقيقي."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self._allowed = translate.online_allowed()
        translate.set_online_allowed(False)
        translate.configure({})

    def tearDown(self):
        translate.configure({})
        translate.set_online_allowed(self._allowed)

    def make(self, settings=None):
        settings = dict(settings or {})
        page = pages_tools.TranslatePage(_StubEngine(settings), settings)
        page.retranslate()
        return page

    def select(self, page, code):
        names = [page.engine_box.itemData(i) for i in range(page.engine_box.count())]
        page.engine_box.setCurrentIndex(names.index(code))

    def test_the_picker_lists_the_online_engines_with_nothing_saved(self):
        page = self.make()
        listed = [page.engine_box.itemData(i) for i in range(page.engine_box.count())]
        for name in ALL_ENGINES:
            self.assertIn(name, listed)

    def test_a_keyed_engine_says_the_key_is_missing_beside_it(self):
        # الأونلاين مفعّل والمفتاح مش موجود: السبب هو المفتاح، والاختيار فاضل
        # مكانه في القايمة
        from subflow_qt.strings import tr
        translate.set_online_allowed(True)
        page = self.make({"online_engines": True})
        self.select(page, "deepl")
        self.assertEqual(page.note.text(), tr("engine_key_missing"))

    def test_a_turned_off_engine_says_it_is_off_beside_it(self):
        from subflow_qt.strings import tr
        page = self.make()
        self.select(page, "mymemory")
        self.assertEqual(page.note.text(), tr("online_engine_off"))

    def test_a_keyed_engine_with_a_key_discloses_what_leaves_the_pc(self):
        from subflow_qt.strings import tr
        translate.set_online_allowed(True)
        translate.configure({"deepl": "stored-key"})
        page = self.make({"online_engines": True})
        self.select(page, "deepl")
        self.assertEqual(page.note.text(), tr("engine_keyed_note"))
        self.assertIn("Credential Manager", tr("engine_keyed_note"))
