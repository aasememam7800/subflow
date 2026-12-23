# -*- coding: utf-8 -*-
"""فوتر الطابور: المحرك الأونلاين بيتقال عنه أونلاين، و«مش محتاج إنترنت» للمحلي بس.

`_engine_place()` كانت بترجّع «على الجهاز» دايمًا، والفوتر كان بيحط
`no_internet` على أي محرك - حتى Google وMyMemory.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402
from subflow_qt import queue as queue_module  # noqa: E402


class TheQueueFooter(unittest.TestCase):
    def test_an_online_engine_is_not_placed_on_the_device(self):
        for name in translate.ONLINE_ENGINES + translate.CLOUD_ENGINES:
            self.assertEqual(queue_module.engine_place(name), "online",
                             "%r sends the text out but the footer says on device" % name)

    def test_a_local_engine_is_placed_on_the_device(self):
        for name in translate.OFFLINE_ENGINES + ["auto"]:
            self.assertEqual(queue_module.engine_place(name), "on_device",
                             "%r runs on the machine but the footer says online" % name)


    def test_a_classifier_that_raises_places_unknown_rather_than_on_the_device(self):
        """التصنيف اللي بيفشل ما بيبقاش «على الجهاز»."""
        from unittest.mock import patch
        with patch.object(queue_module.translate, "is_online_engine",
                          side_effect=RuntimeError("no answer")):
            self.assertEqual(queue_module.engine_place("whatever"), "unknown")

    def test_the_footer_for_an_unknown_place_claims_nothing(self):
        from subflow_qt.strings import tr
        text = queue_module.footer_text("Whatever", "unknown")
        self.assertIn(tr("engine_place_unknown"), text)
        self.assertNotIn(tr("no_internet"), text,
                         "the footer says no internet is needed for an engine whose "
                         "side nobody could work out")

    def test_the_footer_claims_no_internet_on_the_device_only(self):
        """«مش محتاج إنترنت» على المحلي بس - السطر نفسه، مش التصنيف بس."""
        from subflow_qt.strings import tr
        online = queue_module.footer_text("Google", "online")
        local = queue_module.footer_text("Argos", "on_device")
        self.assertNotIn(tr("no_internet"), online,
                         "an online engine's footer claims no internet is needed")
        self.assertIn(tr("no_internet"), local,
                      "a local engine's footer no longer says it needs no internet")
        self.assertIn("Google", online)
        self.assertIn("Argos", local)
        # السطر بيتترجم: "online" مفتاح مش موجود في strings، والنداء القديم
        # بـtr(place) كان بيرمي KeyError على أي محرك أونلاين.
        self.assertIn(tr("engine_cloud"), online,
                      "the online footer does not say online")
        self.assertIn(tr("on_device"), local)

if __name__ == "__main__":
    unittest.main()
