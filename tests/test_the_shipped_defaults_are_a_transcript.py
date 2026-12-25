# -*- coding: utf-8 -*-
"""افتراضي المستخدم الجديد: تفريغ وبس، والفحص بيقيس ده مش بيفترضه.

القرار مقصود: حد بيفتح البرنامج أول مرة ما ياخدش ترجمة وحرق ما طلبهمش.
العيب إن `e2e_smoke --defaults-run` كان بيسأل «فيه ملف؟» وبس، فلو الافتراضي
بقى السلسلة الكاملة (بقرار أو بالغلط) الفحص بيفضل أخضر والمستخدم بياخد
حاجة ما طلبهاش.

السطور اللي تحت بتقيس الافتراضي نفسه من غير ffmpeg ولا موديلات، فبتفشل هنا
قبل ما تفشل على جهاز حد.
"""
import unittest

from test_qt import HAVE_QT  # noqa: F401  (بيسطّب بديل tkinter)
import video_clean as vc
from subflow_qt import stages as stage_defs
from subflow_qt.state import MODE_TRANSCRIBE


class ShippedDefaultsTest(unittest.TestCase):
    def test_the_defaults_plan_a_transcript_and_nothing_else(self):
        defaults = vc.default_settings()
        plan = stage_defs.plan(defaults, MODE_TRANSCRIBE, True)
        self.assertNotIn(stage_defs.BURN, plan,
                         "the shipped defaults would burn a video nobody asked to burn: %r"
                         % (plan,))
        self.assertNotIn(stage_defs.TRANSLATE, plan,
                         "the shipped defaults would translate: %r" % (plan,))
        self.assertIn(stage_defs.TRANSCRIBE, plan)

    def test_the_defaults_do_not_ask_for_the_full_chain(self):
        defaults = vc.default_settings()
        self.assertFalse(defaults.get("auto_flow"),
                         "auto_flow defaults to %r" % (defaults.get("auto_flow"),))
        self.assertFalse(defaults.get("auto_burn"),
                         "auto_burn defaults to %r" % (defaults.get("auto_burn"),))
        self.assertEqual(defaults.get("auto_translate_to") or "off", "off",
                         "the defaults translate to %r" % (defaults.get("auto_translate_to"),))


if __name__ == "__main__":
    unittest.main(verbosity=2)
