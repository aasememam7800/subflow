# -*- coding: utf-8 -*-
"""سُمك الحافة المخزّن له إجابة واحدة، مهما كان الباب اللي دخلت منه.

إعداد `outline` ممكن يتخزن "" (اختيار فاضي في الواجهة، أو إعداد قديم). القيمة
دي كانت بتوصل لتلات أبواب بتلات إجابات مختلفة:

- بانل الحرق: `int(... or 0)` → 0، فالشاشة بتقول «بدون حدود».
- كاتب ASS/SSA: قاعدة مكتوبة في كل واحد منهم (`if outline in (None, "")`) → 2.
- engine.auto_style: `int("")` → ValueError قبل الحرق خالص.

والإجابة الصح مش اختيار شخصي: المفتاح الغايب بيرجع DEFAULT_OUTLINE (2) في
التلاتة، فالفاضي اللي هو غياب لازم يرجع 2 كمان. `subtitles.outline_width` هو
المكان الوحيد اللي بيعمل التحويل ده، والباب التلاتة بينادوا عليه.

الاختبارات دي بتدخل من الأبواب اللي الشخص بيوصلها: البانل، وكاتب ASS، وكاتب
SSA، وauto_style - وكل واحد بيتاخد نفس الإعداد المخزّن وبيتأكد من نفس الرقم.
"""
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import exports  # noqa: E402
import subtitles  # noqa: E402
import video_clean  # noqa: E402

ROWS = [[0.0, 1.5, "hello there"]]
STORED_EMPTY = ""


def _style_field(path, field="Outline"):
    """خانة واحدة من سطر Style في ملف ass/ssa، من الفورمات اللي فوقها."""
    with io.open(path, encoding="utf-8-sig") as handle:
        lines = handle.read().splitlines()
    format_line = next(line for line in lines if line.startswith("Format: Name,"))
    names = [name.strip() for name in format_line.split(":", 1)[1].split(",")]
    style_line = next(line for line in lines if line.startswith("Style: Default,"))
    values = [value.strip() for value in style_line.split(":", 1)[1].split(",")]
    return values[names.index(field)]


class OutlineHasOneAnswer(unittest.TestCase):
    """الأبواب: البانل، كاتب ASS، كاتب SSA، وauto_style."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="outline-")
        self.addCleanup(shutil.rmtree, self.home, True)

    def _path(self, name):
        return os.path.join(self.home, name)

    # ---------- 1. كاتب ASS (نفس اللي الحرق العمودي والتصدير بيستخدموه)

    def test_the_ass_writer_reads_a_stored_empty_string_as_absent(self):
        target = self._path("a.ass")
        subtitles.write_ass(target, ROWS, outline=STORED_EMPTY)
        self.assertEqual(_style_field(target), str(subtitles.DEFAULT_OUTLINE))

    # ---------- 2. كاتب SSA (التصدير)

    def test_the_ssa_writer_reads_a_stored_empty_string_as_absent(self):
        target = self._path("a.ssa")
        exports.write_ssa(target, ROWS, outline=STORED_EMPTY)
        self.assertEqual(_style_field(target), str(subtitles.DEFAULT_OUTLINE))

    # ---------- 3. auto_style (الحرق التلقائي بعد التفريغ)

    def test_auto_style_reads_a_stored_empty_string_as_absent(self):
        style = engine.auto_style({"outline": STORED_EMPTY})
        self.assertIn("Outline=%d" % subtitles.DEFAULT_OUTLINE, style)

    # ---------- 4. البانل

    def test_the_panel_shows_the_same_number_the_burn_would_use(self):
        from PySide6 import QtWidgets  # noqa: F401  (the panel is a widget)
        from subflow_qt.burnpanel import BurnSettings

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.addCleanup(lambda: app.processEvents())
        panel = BurnSettings(engine, {"outline": STORED_EMPTY})
        self.addCleanup(panel.deleteLater)
        self.assertEqual(int(panel.outline.currentData()), subtitles.DEFAULT_OUTLINE,
                         "the panel shows %r while the burn would use %d"
                         % (panel.outline.currentData(), subtitles.DEFAULT_OUTLINE))

    # ---------- 5. والغياب الحقيقي هو المرجع

    def test_an_absent_key_and_an_empty_string_give_the_same_number(self):
        """القرار مبني على الغياب، مش على التفضيل: الغايب = الافتراضي."""
        missing = self._path("missing.ass")
        empty = self._path("empty.ass")
        subtitles.write_ass(missing, ROWS)
        subtitles.write_ass(empty, ROWS, outline=STORED_EMPTY)
        self.assertEqual(_style_field(missing), _style_field(empty))
        self.assertEqual(engine.auto_style({}), engine.auto_style({"outline": STORED_EMPTY}))


if __name__ == "__main__":
    unittest.main()
