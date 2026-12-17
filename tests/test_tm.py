# -*- coding: utf-8 -*-
"""اختبار Translation Memory: تطبيع، مفتاح مركّب، وحفظ/رجوع."""
import os
import sys
import tempfile
import threading
import unittest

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



class TestMemoryAcrossThreads(unittest.TestCase):
    """الذاكرة بتتفتح من خيط الواجهة وبتتستخدم من خيط الشغل.

    قبل الإصلاح كان sqlite3 بيرمي:
    ProgrammingError: SQLite objects created in a thread can only be used in
    that same thread
    """

    def test_another_thread_can_read_and_write(self):
        memory = fresh()                     # اتعملت في الخيط ده، زي لابل تاب الذاكرة
        memory.put("hello", "مرحبا", "argos")
        seen = {}

        def work():
            try:
                seen["hit"] = memory.get("hello", "argos")
                memory.put("second line", "سطر تاني", "argos")
                seen["entries"] = memory.stats()["entries"]
            except Exception as error:
                seen["error"] = "%s: %s" % (type(error).__name__, error)

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        memory.close()
        self.assertNotIn("error", seen, seen.get("error", ""))
        self.assertEqual(seen["hit"], "مرحبا")
        self.assertEqual(seen["entries"], 2)

    def test_worker_opens_the_memory_and_the_ui_reads_it(self):
        path = os.path.join(tempfile.mkdtemp(), "tm.sqlite")
        opened = {}

        def work():
            opened["memory"] = tm.open_memory(path)
            opened["memory"].put("a", "ب", "argos")

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        memory = opened["memory"]
        self.assertEqual(memory.stats()["entries"], 1)
        self.assertEqual(memory.get("a", "argos"), "ب")
        memory.close()

    def test_concurrent_writes_do_not_raise(self):
        memory = fresh()
        errors = []

        def work(number):
            try:
                for index in range(20):
                    memory.put("line %d-%d" % (number, index), "سطر %d" % index, "argos")
            except Exception as error:
                errors.append("%s: %s" % (type(error).__name__, error))

        threads = [threading.Thread(target=work, args=(number,)) for number in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        entries = memory.stats()["entries"]
        memory.close()
        self.assertEqual(errors, [])
        self.assertEqual(entries, 80)


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
