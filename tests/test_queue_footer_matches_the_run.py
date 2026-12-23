# -*- coding: utf-8 -*-
"""فوتر الطابور بيقول المحرك اللي التشغيل هيمشي بيه، مش المحرك اللي في القالب.

الحالة اللي الفحص بيبنيها هي اللي الفوتر كان بيغلط فيها: صفحة الأدوات على
Google، والبطاقة ما اتلمستش، فالقالب لسه Argos و`engine_chosen` مش متظبطة.
التشغيل بيمشي Google (`batch.run_engine()`، و`window.py:1131` بتحط القيمة دي
في إعدادات العامل)، والفوتر كان بيقرا القالب فيقول Argos و«على الجهاز» و«مش
محتاج إنترنت» - جملة بتقول للمستخدم إن نصه ما سابش الجهاز وهو مسافر.

الفحص بيقرا السطر اللي الشخص شايفه (`queue.footer.text()`)، مش الدالة اللي
بتبنيه، عشان لو حد رجّع الفوتر يقرا القالب تاني الفحص يفشل.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from test_qt import HAVE_QT, WorkspaceFixture, make_video  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheFooterSaysTheEngineTheRunUses(WorkspaceFixture, unittest.TestCase):
    def _conflicting_state(self):
        """صفحة الأدوات على Google، والبطاقة ما اتلمستش فالقالب لسه Argos."""
        _engine, window = self.make(behavior={}, lang="en")
        window.settings["translate_engine"] = "google"
        window.batch.settings["translate_engine"] = "google"
        window.batch.preset.engine_name = "argos"
        window.batch.preset.engine_chosen = False
        window.batch.add([make_video(None, "footer.mp4")])
        window.workspace.queue.refresh_summary()
        return window

    def test_the_footer_names_the_engine_the_run_will_use(self):
        from subflow_qt.strings import tr

        window = self._conflicting_state()
        self.assertEqual(
            window.batch.run_engine(), "google",
            "the test did not build the conflicting state: the run is not on Google")
        self.assertFalse(window.batch.preset.engine_chosen,
                         "the card chose an engine, so the footer and the run agree "
                         "and this test proves nothing")

        queue = window.workspace.queue
        text = queue.footer.text()
        self.assertIn("Google", text,
                      "the footer names another engine than the one the run uses: %r" % text)
        self.assertNotIn(
            tr("no_internet"), text,
            "the footer tells the user no internet is needed while their text is "
            "being sent to Google: %r" % text)
        self.assertEqual(queue._engine_place(), "online",
                         "the footer places an online engine on the device")

    def test_the_footer_agrees_with_the_run_whichever_side_wins(self):
        """الجهتين: اللي في صفحة الأدوات، واللي في البطاقة لما تتلمس فعلًا."""
        window = self._conflicting_state()
        queue = window.workspace.queue

        window.batch.preset.engine_name = "argos"
        window.batch.preset.engine_chosen = True
        window.workspace.queue.refresh_summary()
        self.assertEqual(window.batch.run_engine(), "argos",
                         "the card's choice no longer wins, so this half proves nothing")
        self.assertEqual(queue._engine_place(), "on_device",
                         "the card chose a local engine and the footer says online")
        self.assertIn("Argos", queue.footer.text())

        window.batch.preset.engine_chosen = False
        window.settings["translate_engine"] = "google"
        window.batch.settings["translate_engine"] = "google"
        window.workspace.queue.refresh_summary()
        self.assertEqual(window.batch.run_engine(), "google")
        self.assertEqual(queue._engine_place(), "online",
                         "Tools chose an online engine and the footer says on device")

    def test_an_empty_engine_name_leaves_the_footer_unable_to_tell(self):
        """الاسم الفاضي: حتى الافتراضي ما اتسمّاش، فالفوتر بيقول إنه مش عارف.

        ده مش نص فاضي محطوط بالإيد: الحالة الحقيقية اللي الاسم فيها بيطلع فاضي
        هي إن المحرك نفسه مش متاح، والفحص اللي تحت بيمشي عليها من
        `run_engine`. الفوتر كان بيرجع للقالب في الحالة دي فيسمّي Argos.
        """
        from subflow_qt.strings import tr
        window = self._conflicting_state()
        queue = window.workspace.queue
        window.batch.run_engine = lambda: ""
        window.workspace.queue.refresh_summary()
        self.assertEqual(queue._engine_place(), "unknown",
                         "an empty engine name was placed on a side anyway")
        text = queue.footer.text()
        self.assertNotIn("Argos", text,
                         "the footer names the preset when the engine name is empty: %r" % text)
        self.assertNotIn(tr("on_device"), text)
        self.assertNotIn(tr("no_internet"), text)

    def test_a_run_engine_that_raises_leaves_the_footer_unable_to_tell(self):
        """run_engine اللي بيرمي: الفوتر بيقول إنه مش عارف، مش بيسمّي محرك."""
        from subflow_qt.strings import tr

        window = self._conflicting_state()
        queue = window.workspace.queue

        def boom():
            raise RuntimeError("no answer")

        window.batch.run_engine = boom
        window.workspace.queue.refresh_summary()
        text = queue.footer.text()
        self.assertEqual(queue._engine_place(), "unknown",
                         "the footer placed an engine nobody could establish: %r" % text)
        self.assertNotIn(tr("on_device"), text,
                         "the footer says on this PC for an engine it could not establish: %r" % text)
        self.assertNotIn(tr("no_internet"), text,
                         "the footer says no internet is needed for an engine it could "
                         "not establish: %r" % text)
        self.assertNotIn("Argos", text)

    def test_an_engine_module_that_is_not_there_leaves_the_footer_unable_to_tell(self):
        """المحرك نفسه مش موجود (تحديث وحش أو مكتبة ناقصة): الفوتر بيقول إنه مش عارف.

        ده الحالة الحقيقية اللي الاسم فيها بيطلع فاضي: `state.default_engine`
        بينادي `engine.default_engine()` جوه try، ولما الوحدة تكون مش موجودة
        بيرجّع "" - فـ`run_engine` بترجّع "" كمان. الفحص بيمشي من
        `run_engine` نفسها، مش من نص فاضي محطوط بالإيد.
        """
        from unittest.mock import patch
        from subflow_qt.strings import tr

        window = self._conflicting_state()
        window.settings["translate_engine"] = ""
        window.batch.settings["translate_engine"] = ""
        window.batch.preset.engine_name = ""
        window.batch.preset.engine_chosen = False
        queue = window.workspace.queue

        # الوحدة مش موجودة: الدالة نفسها مش هناك، مش بترجّع فاضي
        with patch.object(type(window.batch.engine), "default_engine",
                          side_effect=AttributeError("engine module unavailable")):
            self.assertEqual(
                window.batch.run_engine(), "",
                "the state was not built: run_engine still names an engine")
            window.workspace.queue.refresh_summary()
            text = queue.footer.text()
            self.assertEqual(queue._engine_place(), "unknown",
                             "the footer placed an engine it could not establish: %r" % text)
            self.assertIn(tr("engine_not_known"), text,
                          "the footer does not say the engine is unknown: %r" % text)
            self.assertIn(tr("engine_place_unknown"), text,
                          "the footer does not say the place is unknown: %r" % text)
            self.assertNotIn(tr("on_device"), text,
                             "the footer says on this PC with the engine module missing: %r" % text)
            self.assertNotIn(tr("no_internet"), text,
                             "the footer says no internet is needed with the engine module "
                             "missing: %r" % text)
            self.assertNotIn("Argos", text)


if __name__ == "__main__":
    unittest.main()
