# -*- coding: utf-8 -*-
"""اختبار تصحيحات ما بعد الترجمة."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402


def test_parse_skips_noise():
    text = "# تعليق\n\nني يان=نايون\nbad line\n=فاضي\nTWICE=توайс\nنفس=نفس\n"
    assert translate.parse_corrections(text) == [("ني يان", "نايون"), ("TWICE", "توайс")]


def test_longest_first():
    pairs = translate.parse_corrections("ني يان=نايون\nني يان الكبرى=نايون الكبرى\n")
    assert pairs[0][0] == "ني يان الكبرى"
    value, count = translate.apply_corrections("ني يان الكبرى وني يان", pairs)
    assert value == "نايون الكبرى ونايون"
    assert count == 2


def test_latin_uses_word_boundaries():
    pairs = translate.parse_corrections("TWICE=توайс\n")
    value, count = translate.apply_corrections("TWICE and twice and TWICEY", pairs)
    assert value == "توайс and توайс and TWICEY"
    assert count == 2


def test_arabic_replaces_everywhere():
    pairs = translate.parse_corrections("الكانتاي=سونباي\n")
    value, count = translate.apply_corrections("قال الكانتاي إن الكانتاي مشغول", pairs)
    assert value.count("سونباي") == 2
    assert count == 2


def test_empty_pairs_is_noop():
    value, count = translate.apply_corrections("أي نص", [])
    assert value == "أي نص" and count == 0


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
