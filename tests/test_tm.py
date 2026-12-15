# -*- coding: utf-8 -*-
"""اختبار Translation Memory: تطبيع، مفتاح مركّب، وحفظ/رجوع."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import tm  # noqa: E402


def fresh():
    return tm.open_memory(os.path.join(tempfile.mkdtemp(), "tm.sqlite"))


def test_normalize_ignores_punctuation_and_diacritics():
    assert tm.normalize("  Hello,  world! ") == "hello world"
    assert tm.normalize("أهلاً، بِكُمْ") == tm.normalize("اهلا بكم")


def test_exact_match_after_normalizing():
    memory = fresh()
    memory.put("Hello, world!", "مرحبا بالعالم", "argos")
    assert memory.get("hello world", "argos") == "مرحبا بالعالم"
    assert memory.get("  HELLO   world  ", "argos") == "مرحبا بالعالم"
    memory.close()


def test_engine_is_part_of_the_key():
    memory = fresh()
    memory.put("hello", "مرحبا", "argos")
    assert memory.get("hello", "google") is None
    memory.close()


def test_formality_and_content_are_part_of_the_key():
    memory = fresh()
    memory.put("hello", "أهلا", "deepl", formality="formal", content="drama")
    assert memory.get("hello", "deepl", formality="formal", content="drama") == "أهلا"
    assert memory.get("hello", "deepl", formality="informal", content="drama") is None
    memory.close()


def test_update_overwrites_old_translation():
    memory = fresh()
    memory.put("hello", "مرحبا", "argos")
    memory.put("hello", "أهلا", "argos")
    assert memory.get("hello", "argos") == "أهلا"
    assert memory.stats()["entries"] == 1
    memory.close()


def test_empty_values_are_not_stored():
    memory = fresh()
    assert memory.put("", "x", "argos") is False
    assert memory.put("hello", "   ", "argos") is False
    assert memory.stats()["entries"] == 0
    memory.close()


def test_merge_keeps_order_and_length():
    rows = [[0, 1, "a"], [1, 2, "b"], [2, 3, "c"], [3, 4, "d"]]
    hits = {1: "من-الذاكرة"}
    pending = [0, 2, 3]
    engine_result = [[0, 1, "A"], [2, 3, "C"], [3, 4, "D"]]
    merged = tm.merge_rows(rows, pending, engine_result, hits)
    assert len(merged) == len(rows)
    assert [row[2] for row in merged] == ["A", "من-الذاكرة", "C", "D"]
    assert [row[0] for row in merged] == [0, 1, 2, 3]


def test_merge_without_hits_is_identity():
    rows = [[0, 1, "a"], [1, 2, "b"]]
    merged = tm.merge_rows(rows, [0, 1], [[0, 1, "A"], [1, 2, "B"]], {})
    assert [row[2] for row in merged] == ["A", "B"]


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
