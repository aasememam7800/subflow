# -*- coding: utf-8 -*-
"""اختبار قاموس الأسماء: التحويل لرموز قبل الترجمة والرجوع بعدها."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402


def test_parse_glossary_skips_comments_and_bad_lines():
    text = "# أسماء\nNayeon=نايون\n\nbad line without equals\nTWICE=توайс\n=فاضي\nمصدر=\n"
    pairs = translate.parse_glossary(text)
    assert pairs == {"Nayeon": "نايون", "TWICE": "توайс"}


def test_longest_name_wins():
    pairs = translate.parse_glossary("Kim=كيم\nKim Jae=كيم جاي\n")
    value, mapping = translate.protect_names("Kim Jae and Kim", pairs)
    assert "كيم جاي" not in value  # الاسم الأطول اتحول لرمز
    assert len(mapping) == 2


def test_protect_and_restore_round_trip():
    pairs = {"Nayeon": "نايون", "TWICE": "توайс"}
    value, mapping = translate.protect_names("Nayeon from TWICE", pairs)
    assert "Nayeon" not in value and "TWICE" not in value
    restored, missing = translate.restore_names(value, mapping)
    assert restored == "نايون from توайс"
    assert missing == 0


def test_missing_placeholder_is_counted():
    _value, mapping = translate.protect_names("Nayeon", {"Nayeon": "نايون"})
    restored, missing = translate.restore_names("نص من غير رموز", mapping)
    assert missing == 1
    assert restored == "نص من غير رموز"


def test_empty_glossary_is_a_no_op():
    value, mapping = translate.protect_names("أي نص", {})
    assert value == "أي نص" and mapping == {}
    restored, missing = translate.restore_names("أي نص", {})
    assert restored == "أي نص" and missing == 0


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
