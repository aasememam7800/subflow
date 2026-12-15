# -*- coding: utf-8 -*-
"""اختبار تنضيف السطور قبل الترجمة: التكرار والأقواس وخريطة الفهارس."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import subtitles  # noqa: E402


def rows(*texts):
    return [[i * 1000.0, i * 1000.0 + 900, t] for i, t in enumerate(texts)]


def test_repeated_sound_description_dropped_once():
    data = rows("مرحبا", "[تصوير رقص]", "[تصوير رقص]", "[تصوير رقص]", "شكرا")
    cleaned, mapping, stats = subtitles.clean_rows(data)
    assert [r[2] for r in cleaned] == ["مرحبا", "[تصوير رقص]", "شكرا"]
    assert stats["dropped_repeat"] == 2
    assert mapping == [0, 1, 4]


def test_real_repeated_speech_is_kept():
    data = rows("لا", "لا", "لا")
    cleaned, mapping, stats = subtitles.clean_rows(data)
    assert len(cleaned) == 3, "الكلام الحقيقي المتكرر مينفعش يتشال"
    assert stats["dropped_repeat"] == 0


def test_unbalanced_brackets_closed():
    data = rows("[بدء تصوير فيديو", "جملة عادية")
    cleaned, _mapping, stats = subtitles.clean_rows(data)
    assert cleaned[0][2] == "[بدء تصوير فيديو]"
    assert stats["fixed_brackets"] == 1


def test_empty_lines_dropped_and_mapped():
    data = rows("أول", "   ", "تالت")
    cleaned, mapping, stats = subtitles.clean_rows(data)
    assert [r[2] for r in cleaned] == ["أول", "تالت"]
    assert mapping == [0, 2]
    assert stats["dropped_empty"] == 1


def test_mapping_always_points_back_to_source():
    data = rows("a", "[موسيقى]", "[موسيقى]", "b")
    cleaned, mapping, _stats = subtitles.clean_rows(data)
    for kept, original in zip(cleaned, mapping):
        assert kept[2] == " ".join(str(data[original][2]).split())
        assert kept[0] == data[original][0]


def test_backwards_timing_is_reported():
    data = [[0.0, 0.0, "سطر"], [5000.0, 4000.0, "مقلوب"]]
    found = subtitles.issues(data, "ar")
    kinds = [note["kind"] for note in found]
    assert kinds.count("backwards") == 2, kinds


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
