# -*- coding: utf-8 -*-
"""ملف حقيقي: كيوه واحد محجوب ما يقفلش الملف كله.

المصدر حقيقي: `tests/fixtures/long_tr_acceptance_571.srt` - 571 كيوه بتوقيتاتها
من تشغيل قبول على مقطع 1500 ثانية، والسطور مرتّبة من التطبيق نفسه. العيب اللي
حصل فعلًا: الكيوه 413 اتحجب عند بوابة النسخ/الحذف، والتطبيق رمى الهدف كله
(571 كيوه) بدل ما يكتب الـ570 التانيين، والمستخدم شاف «خلص من غير ترجمة» على
ملف خلص 99.8%.

**اللي صناعي هنا حاجتين، ومعلّمين:**

1. السطر المحجوب: نص ما قبل البوابة مش موجود في الأثر، لأن التطبيق رفع قبل ما
   يكتب أي حاجة. فالاختبار بيدّي الكيوه 413 ترجمة فاضية (حذف)، وهي الحالة اللي
   البوابة بتحجبها بكود `empty`.
2. ترجمة الـ570 سطر التانيين: الهدف الحقيقي ضاع، فبتتولّد نصوص عربية من رقم
   السطر بكلمات مش أرقام، عشان فحص الأرقام ما يشتكيش من رقم مش موجود في الأصل.

المصدر نفسه، وتوقيتاته، وعدد الكيوهات، كلها من الملف الحقيقي.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "long_tr_acceptance_571.srt")
# الكيوه 413 (فهرسه 412): ده اللي اتحجب في التشغيل الحقيقي
BLOCKED_INDEX = 412
SRC, DST = "tr", "ar"

_ONES = ["", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة"]
_TENS = ["", "عشرة", "عشرون", "ثلاثون", "أربعون", "خمسون", "ستون", "سبعون",
         "ثمانون", "تسعون"]
_HUNDREDS = ["", "مئة", "مئتان", "ثلاثمئة", "أربعمئة", "خمسمئة", "ستمئة",
             "سبعمئة", "ثمانمئة", "تسعمئة"]


def arabic_number(value):
    """571 -> «خمسمئة وواحد وسبعون»: كلمات مش أرقام.

    رقم في نص الترجمة بيخلي فحص الأرقام يشوف رقمًا مش موجود في الأصل، فالسطر
    يتعلّم محجوب من غير ما يكون فيه عيب.
    """
    value = int(value)
    if value == 0:
        return "صفر"
    parts = []
    hundreds, rest = divmod(value, 100)
    if hundreds:
        parts.append(_HUNDREDS[hundreds])
    if 10 <= rest < 20:
        parts.append(_TENS[1] if rest == 10 else _ONES[rest - 10] + " عشر")
    else:
        tens, ones = divmod(rest, 10)
        if ones:
            parts.append(_ONES[ones])
        if tens:
            parts.append(_TENS[tens])
    return " و".join(parts)


def synthetic_translation(index):
    return "ترجمة السطر رقم %s" % arabic_number(index + 1)


class BlockedLineKeepsTheFileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self._real_out = engine._vc.OUT_DIR
        self._real_memory_path = engine.memory_path
        self.rows = engine._subtitles.read_subs(FIXTURE)

    def tearDown(self):
        engine._vc.OUT_DIR = self._real_out
        engine.memory_path = self._real_memory_path
        engine._TM_HANDLE.clear()
        shutil.rmtree(self.folder, ignore_errors=True)

    def run_translation(self, blocked_index=None, name="run"):
        """ترجمة كاملة بمحرك صريح: مفيش طريق إصلاح، ودي حالة التشغيل الحقيقي.

        كل تشغيل بياخد مجلد خروج وذاكرة ترجمة لوحده، وإلا التشغيل التاني بيكتب
        فوق الأول أو بياخد سطوره من ذاكرته وما يعديش على المحرك.
        """
        out = os.path.join(self.folder, name)
        os.makedirs(out, exist_ok=True)
        engine._vc.OUT_DIR = out
        engine._TM_HANDLE.clear()
        engine.memory_path = lambda: os.path.join(self.folder, "tm-%s.sqlite" % name)

        def fake_rows(models, src, dst, batch, engine=None, progress=None,
                      cancel=None, log=None):
            # الدفعة هي كل السطور بالترتيب، فالفهرس هو نفس فهرس الملف
            result = []
            for index, row in enumerate(batch):
                if blocked_index is not None and index == blocked_index:
                    # الحذف اللي البوابة بتحجبه: ترجمة فاضية
                    result.append([row[0], row[1], ""])
                else:
                    result.append([row[0], row[1], synthetic_translation(index)])
            return result

        real_rows = engine._translate.translate_rows
        real_fallback = engine._translate.translate_rows_with_fallback
        repair_calls = []

        def no_repair(*args, **kwargs):
            repair_calls.append(args)
            raise AssertionError("the repair route was consulted; the real run had none")

        engine._translate.translate_rows = fake_rows
        engine._translate.translate_rows_with_fallback = no_repair
        try:
            target, count, blocked = engine.translate_file(
                FIXTURE, SRC, DST, "argos", lambda *a: None, lambda: False)
        finally:
            engine._translate.translate_rows = real_rows
            engine._translate.translate_rows_with_fallback = real_fallback
        self.assertEqual(repair_calls, [], "the repair route was consulted")
        return target, count, blocked

    def test_one_blocked_cue_does_not_cost_the_other_570(self):
        self.assertEqual(len(self.rows), 571, "the fixture should carry 571 cues")
        control_target, control_count, control_blocked = self.run_translation(
            name="control")
        control = engine._subtitles.read_subs(control_target)
        self.assertEqual(control_blocked, 0, "nothing should be blocked in the control")

        blocked_target, blocked_count, blocked = self.run_translation(
            BLOCKED_INDEX, name="blocked")
        written = engine._subtitles.read_subs(blocked_target)

        # 1. الملف اتكتب أصلًا: ده العيب - قبل الإصلاح مكانش بيتكتب حاجة
        self.assertTrue(os.path.exists(blocked_target), "the target file was not written")
        self.assertGreater(os.path.getsize(blocked_target), 0)
        self.assertGreater(len(written), 0)
        self.assertEqual(blocked_count, len(written))

        # 2. الـ570 التانيين زي ما هما: نفس العدد، ونفس النص والتوقيت لكل كارت
        self.assertEqual(len(written), len(control),
                         "the blocked line changed how the rest of the file was laid out")
        differences = [(index, one, other) for index, (one, other)
                       in enumerate(zip(written, control)) if one != other]
        self.assertEqual(len(differences), 1,
                         "only the blocked cue may differ from the control run")
        position, one, other = differences[0]
        # الكارت المحجوب واقف على توقيت المصدر نفسه: النص اللي فيه مش أطول من
        # الأصل، فمفيش سبب يمدّه. كارت السيطرة اتمدّ عشان ترجمته أطول.
        self.assertAlmostEqual(one[0], self.rows[BLOCKED_INDEX][0], places=2)
        self.assertAlmostEqual(one[1], self.rows[BLOCKED_INDEX][1], places=2)
        self.assertAlmostEqual(other[0], self.rows[BLOCKED_INDEX][0], places=2)
        source_text = self.rows[BLOCKED_INDEX][2]
        self.assertEqual(one[2], source_text, "the blocked cue shows its source text")
        self.assertEqual(other[2], synthetic_translation(BLOCKED_INDEX),
                         "the control translated that cue; only the blocked run did not")

        # 3. الكيوه 413 محتفظ بنصه الأصلي ومتعدّ بوضوح كسطر محتاج مراجعة
        self.assertEqual(blocked, 1)
        from subflow_qt import strings as qt_strings
        self.assertIn("1", qt_strings.tr("translate_blocked_cues") % 1,
                      "the page has no sentence for a blocked line")

        # 4. السطر المحجوب ما وصلش لذاكرة الترجمة، والباقي وصل
        memory = engine.tm_memory()
        # القراءة بزوج: الصفوف الجديدة مفتاحها بيحمل الزوج
        self.assertIsNone(memory.get(source_text, "argos",
                                     source_lang=SRC, target_lang=DST))
        self.assertEqual(memory.get(self.rows[0][2], "argos",
                                    source_lang=SRC, target_lang=DST),
                         synthetic_translation(0))
        self.assertEqual(memory.get(self.rows[BLOCKED_INDEX + 1][2], "argos",
                                    source_lang=SRC, target_lang=DST),
                         synthetic_translation(BLOCKED_INDEX + 1))

    def test_auto_does_not_store_a_nonempty_blocked_cue_under_any_engine_key(self):
        from test_qt import FakeEngine, HAVE_QT, wait_until
        if not HAVE_QT:
            self.skipTest("needs PySide6 for the translated result notice")
        from PySide6 import QtWidgets
        import i18n
        from subflow_qt.pages_tools import TranslatePage
        from subflow_qt.strings import tr

        # A rejected answer in TM is not a lost cue: a later file can be
        # served that wrong translation as if it already passed review.
        # Keep this regression red until the reconciliation filters TM writes.
        source = "We should return to the house before the storm reaches the coast."
        valid_source = "Our journey continues in the morning."
        rejected = "نعم"
        valid = "نكمل رحلتنا في الصباح."
        self.assertEqual(len(source.split()), 12)
        self.assertFalse(engine._qa.is_untranslated_cue(source, rejected, "en", "ar"))
        path = os.path.join(self.folder, "source.srt")
        engine._subtitles.write_srt(path, [[0, 7, source], [8, 14, valid_source]])
        engine._vc.OUT_DIR = self.folder
        engine._TM_HANDLE.clear()
        engine.memory_path = lambda: os.path.join(self.folder, "isolated-tm.sqlite")

        calls = []

        def fake_auto(_models, src, dst, batch, **kwargs):
            calls.append((src, dst, kwargs.get("engine")))
            results = [[row[0], row[1], answer]
                       for row, answer in zip(batch, [rejected, valid])]
            # The first engine replied, but no repair route was available.
            return results, "argos", []

        i18n.load()
        previous_language = i18n.language()
        self.addCleanup(i18n.set_language, previous_language)
        i18n.set_language("en")
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        fake = FakeEngine()
        fake.translate_file = engine.translate_file
        page = TranslatePage(fake, fake.load_settings())
        self.addCleanup(page.close)
        page.show()
        page.set_srt(path)
        for box, value in ((page.from_box, "en"), (page.to_box, "ar"),
                           (page.engine_box, "auto")):
            index = box.findData(value)
            self.assertGreaterEqual(index, 0, value)
            box.setCurrentIndex(index)
        results = []
        page.translated.connect(results.append)
        with patch.object(engine._translate, "translate_rows_with_fallback", fake_auto):
            page.start()
            self.assertTrue(wait_until(app, lambda: not page.is_busy()), "translation did not finish")
        self.assertEqual(calls, [("en", "ar", "auto")])
        self.assertEqual(len(results), 1)
        self.assertTrue(os.path.isfile(results[0]))
        self.assertEqual(page._blocked_cues, 1)
        self.assertIn(os.path.basename(results[0]), page.result_text.text())
        self.assertIn(tr("translate_blocked_cues") % 1, page.result_text.text())
        self.assertTrue(page.open_btn.isVisible())
        written = engine._subtitles.read_subs(results[0])
        self.assertEqual(len(written), 2)
        self.assertEqual(" ".join(written[0][2].split()), source)
        self.assertEqual(written[1][2], valid)
        rows = engine.tm_memory().conn.execute("SELECT source, target, engine FROM tm").fetchall()
        self.assertEqual([(text, target) for text, target, _engine in rows
                          if text == valid_source], [(valid_source, valid)])
        self.assertEqual([(text, target, key) for text, target, key in rows
                          if text == source or target == rejected], [],
                         "a blocked answer was saved under an engine key")


class TranslatePageStringsTests(unittest.TestCase):
    """كل مفتاح بينده عليه صفحة الترجمة لازم يكون موجود في الكتالوج.

    العيب اللي الملف ده اتكتب عشانه: `tr("translate_blocked_cues")` اتكتب في
    الصفحة والمفتاح ما اتضافش، فالحالة اللي المفروض تقول للمستخدم «سطر محتاج
    تصليح» كانت بترمي KeyError بدل ما تقول أي حاجة. نفس الحكاية مع no_route و
    no_route_run. الاختبار بيمسك المفاتيح المستخدمة كلها، مش التلاتة بس.
    """

    def test_every_key_the_pages_use_is_in_the_catalog(self):
        import re
        from subflow_qt import strings as qt_strings
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        used = {}
        for name in sorted(os.listdir(os.path.join(root, "subflow_qt"))):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(root, "subflow_qt", name), encoding="utf-8") as handle:
                text = handle.read()
            for key in re.findall(r'\btr\("([a-z0-9_]+)"\)', text):
                used.setdefault(key, name)
        self.assertGreater(len(used), 50, "the scan found almost no keys")
        missing = sorted("%s (used in %s)" % (key, where)
                         for key, where in used.items()
                         if key not in qt_strings._TABLE)
        self.assertEqual(missing, [], "keys used but not in the catalog")


if __name__ == "__main__":
    unittest.main()
