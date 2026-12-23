# -*- coding: utf-8 -*-
"""الشريحة بتقول الحقيقة عن المحرك: النص بيسيب الجهاز ولا لأ؟

`preflight.py` بينادي `batch.engine.translate_engine_paid(name)` في تلات
مواضع (:465، :476، :602)، والدالة دي مكانتش موجودة في الإنتاج خالص - موجودة
بس على الـfakes في `tests/test_qt.py:208` و`tools/qt_screenshots.py:161`،
واللي كتبها كان بيشوفها في الاختبارات فافتكرها موجودة.

كل نداء جوّه `try/except` بيرجّع False، فكل محرك كان بيتصنّف «مش مدفوع»:
شريحة «على الجهاز» منوّرة دايمًا حتى على Google وMyMemory، وضغط «أونلاين»
بيدوّر على محرك مدفوع، ما بيلاقيش، وبيسيب الاختيار زي ما هو. يعني الضغط
مالوش أي أثر مرئي للمستخدم.

الاختبارات دي بتقيس التصنيف نفسه: المحركات اللي بتطلع بره الجهاز تتصنّف
أونلاين، واللي على الجهاز لأ، والاسم اللي الواجهة بتنادي بيه موجود.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import engine  # noqa: E402
import translate  # noqa: E402


class TheSideTheChipShows(unittest.TestCase):
    def test_the_name_the_card_calls_exists_on_the_engine(self):
        """الواجهة بتنادي translate_engine_paid - لازم تكون موجودة فعلًا."""
        self.assertTrue(hasattr(engine, "translate_engine_paid"),
                        "preflight calls translate_engine_paid and the engine does "
                        "not define it, so every call raises and the chip lies")

    def test_an_online_engine_is_paid_and_a_local_one_is_not(self):
        for name in translate.ONLINE_ENGINES + translate.CLOUD_ENGINES:
            self.assertTrue(engine.translate_engine_paid(name),
                            "%r sends the text off the machine but is classified local"
                            % name)
        for name in translate.OFFLINE_ENGINES:
            self.assertFalse(engine.translate_engine_paid(name),
                             "%r runs on the machine but is classified online" % name)

    def test_auto_is_not_paid_by_itself(self):
        """auto بتختار وقت التشغيل؛ مش محرك أونلاين في حد ذاتها."""
        self.assertFalse(engine.translate_engine_paid("auto"))

    def test_an_unknown_or_empty_name_is_not_paid(self):
        for name in ("", None, "no-such-engine"):
            self.assertFalse(engine.translate_engine_paid(name),
                             "%r was classified as sending the text off the machine"
                             % (name,))


if __name__ == "__main__":
    unittest.main()
