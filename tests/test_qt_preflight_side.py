# -*- coding: utf-8 -*-
"""التصنيف اللي بيفشل بيقول «مش معروف»، مش «على الجهاز».

`preflight.py` بينادي `translate_engine_paid` في تلات مواضع، وكل واحد فيهم
كان بيحوّل الاستثناء لـ`paid = False` - و`False` معناها «على الجهاز» في
الشريحة. فمحرك مش عارفين جهته كان بياخد إجابة، والإجابة كانت «النص ما بيطلعش
من الجهاز»: تصريح عن حاجة مش معروفة، وهو نفس العيب اللي الشريحة دي موجودة
عشان تمنعه.

الاختبارات دي بتدخل من نفس المسارات اللي الشاشة بتستخدمها - `_sync_side`،
`_pick_side`، و`_fill_engines` - مش من المصنّف لوحده.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_qt import HAVE_QT, WorkspaceFixture, destroy  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SideUnknownTest(WorkspaceFixture, unittest.TestCase):
    def card_for(self, window):
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        return dialog, dialog.preset_card

    def broken(self, engine):
        """محرك تصنيفه بيرمي، زي ما كان بيحصل قبل ما الدالة تتحط في المحرك."""
        original = getattr(engine, "translate_engine_paid", None)

        def raiser(*args, **kwargs):
            raise AttributeError("translate_engine_paid")

        engine.translate_engine_paid = raiser
        self.addCleanup(setattr, engine, "translate_engine_paid", original)

    def test_a_classifier_that_raises_checks_neither_chip(self):
        from subflow_qt.strings import tr
        engine, window = self.make(lang="en")
        dialog, card = self.card_for(window)
        self.broken(engine)
        card._sync_side()
        self.assertFalse(card.cloud_chip.isChecked())
        self.assertFalse(card.local_chip.isChecked(),
                         "the chip says the text stays on this PC and nothing "
                         "could tell whether it does")
        self.assertEqual(card.note.text(), tr("engine_side_unknown"))

    def test_a_working_classifier_still_checks_the_right_chip(self):
        from subflow_qt.strings import tr
        engine, window = self.make(lang="en", settings={"translate_engine": "argos"})
        dialog, card = self.card_for(window)
        card.engine.setCurrentIndex(card.engine.findData("argos"))
        card._sync_side()
        self.assertTrue(card.local_chip.isChecked())
        self.assertFalse(card.cloud_chip.isChecked())
        self.assertEqual(card.note.text(), tr("engine_note"))

    def test_a_paid_engine_lights_the_cloud_chip(self):
        """الشريحة تصريح خصوصية: محرك مدفوع لازم يقول إن النص بيطلع من الجهاز.

        الاختبارات التانية بتمشي على `argos`، وهو محلي وغير مدفوع، فالحالة
        الموجبة الوحيدة كانت للاتجاه المجاني. تصنيف بيرجّع False لكل اسم من غير
        ما يرمي - كل المحركات «على الجهاز» - كان بيعدّي الثمانية كلهم: الشريحة
        تضيء «محلي» وDeepL مختار، وده كلام غلط للشخص عن خصوصيته.
        """
        from subflow_qt.strings import tr
        engine, window = self.make(lang="en", settings={"translate_engine": "deepl"})
        dialog, card = self.card_for(window)
        # المحرك بالاسم، مش بالتصنيف: لو التصنيف هو اللي اختار المحرك،
        # الاختبار بيفشل على اختياره بدل ما يفشل على الشريحة.
        index = card.engine.findData("deepl")
        self.assertGreaterEqual(index, 0, "the card does not list deepl")
        card.engine.setCurrentIndex(index)
        card._sync_side()
        self.assertTrue(card.cloud_chip.isChecked(),
                        "DeepL is selected and the chip does not say the text leaves "
                        "the machine")
        self.assertFalse(card.local_chip.isChecked(),
                         "DeepL is selected and the chip says the text stays on this PC")
        self.assertEqual(card.note.text(), tr("engine_note"))

    def test_pressing_local_never_lands_on_an_engine_it_could_not_classify(self):
        engine, window = self.make(lang="en")
        dialog, card = self.card_for(window)
        codes = [card.engine.itemData(i) for i in range(card.engine.count())]
        self.assertGreaterEqual(len(codes), 2, "the card lists fewer than two engines")
        unknown, online = codes[0], codes[-1]

        def classify(name):
            if name == unknown:
                raise AttributeError("translate_engine_paid")
            return name == online

        original = engine.translate_engine_paid
        engine.translate_engine_paid = classify
        self.addCleanup(setattr, engine, "translate_engine_paid", original)

        card._pick_side("local")
        self.assertNotEqual(card.engine.currentData(), unknown,
                            "pressing Local landed on an engine whose side nobody "
                            "could work out, so the chip is a guess")
        self.assertTrue(any(code != unknown and not classify(code) for code in codes),
                        "the test needs a known-local engine to land on")

    def test_the_engine_list_marks_an_unclassifiable_engine_as_unknown(self):
        from subflow_qt.preflight import _fill_engines
        from subflow_qt.strings import tr
        engine, window = self.make(lang="en")
        dialog, card = self.card_for(window)
        self.broken(engine)
        _fill_engines(card.engine, window.batch, "auto")
        labels = [card.engine.itemText(i) for i in range(card.engine.count())]
        self.assertTrue(any(tr("engine_place_unknown") in text for text in labels), labels)
        self.assertFalse(any(tr("optional_paid") in text for text in labels),
                         "an engine whose side is unknown is still described as paid")


if __name__ == "__main__":
    unittest.main()
