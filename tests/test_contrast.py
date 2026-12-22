# -*- coding: utf-8 -*-
"""حارس التباين: أي نص في الواجهة لازم يكون 4.5:1 على الأقل مع خلفيته.

الفحص بيتقرا من نفس الستايل اللي Qt بياخده (theme.stylesheet)، بعد ما
$tokens بتتحوّل، فاللون اللي هنا هو اللون اللي على الشاشة. القاعدة اللي
بتحدد لون نص من غير خلفية بتتقاس على خلفيات الشاشة الأساسية وأسوأها هو
اللي بيتحاسب.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import audit_contrast as AC  # noqa: E402
from subflow_qt import theme  # noqa: E402


class ContrastTest(unittest.TestCase):
    def test_no_text_rule_drops_below_4_5_to_1(self):
        for name, dark in (("dark", True), ("light", False)):
            rows = AC.audit(dark)
            self.assertTrue(rows, "%s: no text rules found" % name)
            bad = ["%.2f %s on %s (theme.py:%d)"
                   % (ratio, selector, surface, line)
                   for ratio, selector, color, surface, line in rows
                   if ratio < AC.FLOOR]
            self.assertEqual(bad, [], "%s: %s" % (name, "; ".join(bad)))

    def test_no_visible_text_is_smaller_than_12px(self):
        for name, dark in (("dark", True), ("light", False)):
            small = []
            for selector, body in AC.rules(theme.stylesheet(dark)):
                color = body.get("color", "")
                if not color or color == "transparent":
                    continue
                size = body.get("font-size", "")
                if size.endswith("px") and size[:-2].strip().isdigit():
                    if int(size[:-2]) < 12:
                        small.append("%s (%s)" % (selector, size))
            self.assertEqual(small, [], "%s: %s" % (name, "; ".join(small)))


class BurnStyleTest(unittest.TestCase):
    """الحرق: النص الأبيض لازم يكون على خلفية، مش على حدود رقيقة بس.

    الحدود ٣٪ عند ٢٨ بكسل = بكسل واحد، ونص أبيض على مشهد فاتح بيقف على
    ١.٣:١ — يعني مش مقروء. الصندوق هو اللي بيضمن القراءة، وده الافتراضي.
    """

    def test_the_default_burn_style_is_outline_only(self):
        """الافتراضي: نص أبيض وحدود رقيقة، من غير صندوق. ده اختيار المستخدم."""
        import ass_writer
        line = ass_writer.ass_style_line("Arial", 28, "#FFFFFF", 1, "Bottom")
        fields = line.split(",")
        self.assertEqual(fields[15], "1", "BorderStyle must stay 1: %s" % line)
        self.assertEqual(fields[6], "&H00000000", "no box colour by default: %s" % line)

    def test_the_box_is_still_available(self):
        import ass_writer
        line = ass_writer.ass_style_line("Arial", 28, "#FFFFFF", 1, "Bottom", box=True)
        fields = line.split(",")
        self.assertEqual(fields[15], "3")
        self.assertTrue(fields[6].startswith("&H4D"))


class OneSourceTest(unittest.TestCase):
    """سمك الحدود: البانل وتفاصيل السطر لازم يقروا نفس القيمة.

    كان في workspace.py سطر بيضرب القيمة في ٢ ويحطها في outline_pct،
    والتفاصيل كانت بتطبع المضروب ده — فالبانل بيقول ٣٪ والتفاصيل ٦٪.
    """

    def test_no_second_outline_value_exists(self):
        folder = os.path.join(ROOT, "subflow_qt")
        offenders = []
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".py"):
                continue
            text = open(os.path.join(folder, name), encoding="utf-8").read()
            if "outline_pct" in text:
                offenders.append(name)
        self.assertEqual(offenders, [],
                         "a second outline value is back in: %s" % ", ".join(offenders))

    def test_the_detail_line_reads_the_burn_value(self):
        text = open(os.path.join(ROOT, "subflow_qt", "media.py"), encoding="utf-8").read()
        self.assertIn('bidi.percent(self.style.get("outline", DEFAULT_OUTLINE))', text)


if __name__ == "__main__":
    unittest.main()
