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


if __name__ == "__main__":
    unittest.main()
