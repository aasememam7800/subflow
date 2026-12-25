# -*- coding: utf-8 -*-
"""قوايم السماح في الاختبارات: مفتاح مكرر بيسيب صف بيسكت ويكسب.

قوايم السماح دي قوايم بايثون (`ALLOWED = {...}`) مش ملفات نصية، فالسطر الفاضي
اللي بيتشال مش بيطبق صف على اللي قبله زي ملفات الـallowlist النصية. الشكل
اللي بيحصل هنا مختلف ونفس النتيجة: مفتاح مكتوب مرتين في القاموس بياخد آخر
قيمة في صمت، فلو التانية هي الأوسع اتوسّع السماح من غير ما حد يكتب حاجة.
"""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = sorted(name for name in os.listdir(HERE)
               if name.endswith(".py") and not name.startswith("."))


def _is_allowlist_name(name):
    upper = str(name or "").upper()
    return "ALLOW" in upper or "ALLOWED" in upper


def duplicate_keys(source, path=""):
    """مفاتيح مكررة في قوايم السماح على مستوى الوحدة: (المفتاح، السطر الأول، السطر التاني)."""
    tree = ast.parse(source, filename=path or "<scratch>")
    found = []
    for node in tree.body:                     # على مستوى الوحدة بس
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and _is_allowlist_name(target.id)
                   for target in node.targets):
            continue
        if not isinstance(node.value, ast.Dict):
            continue
        seen = {}
        for key in node.value.keys:
            name = _key_name(key)
            if name is None:
                continue
            if name in seen:
                found.append((name, seen[name], key.lineno))
            else:
                seen[name] = key.lineno
    return found


def _key_name(key):
    """المفتاح كنص: ثابت نصي، أو تاپل ثوابت نصية - الشكلين اللي القوايم بتستخدمهم."""
    if isinstance(key, ast.Constant) and isinstance(key.value, str):
        return key.value
    if isinstance(key, ast.Tuple):
        parts = []
        for element in key.elts:
            if not (isinstance(element, ast.Constant) and isinstance(element.value, str)):
                return None
            parts.append(element.value)
        return "(%s)" % ", ".join(parts)
    return None


def walk(root=HERE):
    """(عدد الملفات، عدد القوايم، كل التكرارات) - العدّ بيتطبع عشان التغطية تتشاف."""
    files = 0
    literals = 0
    problems = []
    for name in TESTS:
        path = os.path.join(root, name)
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        tree = ast.parse(source, filename=path)
        found_here = False
        for node in tree.body:
            if (isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and _is_allowlist_name(target.id)
                            for target in node.targets)
                    and isinstance(node.value, ast.Dict)):
                literals += 1
                found_here = True
        if found_here:
            files += 1
        for key, first, second in duplicate_keys(source, path):
            problems.append("%s:%d: `%s` is already a key at line %d; a duplicate "
                            "key in a dict literal is read silently and the last "
                            "one wins, so the wider entry would win without a word"
                            % (path, second, key, first))
    return files, literals, problems


class NoDuplicateAllowlistKeys(unittest.TestCase):
    def test_no_allowlist_in_the_tests_repeats_a_key(self):
        files, literals, problems = walk()
        print("\nallowlist keys: walked %d file(s) and %d dict literal(s) under tests/"
              % (files, literals))
        self.assertGreater(files, 0, "no allowlist literals were walked, so this proves nothing")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_a_duplicate_key_is_reported_with_both_lines(self):
        # الحالة اللي الأداة دي موجودة عشانها: نفس الصف مرتين، والتاني أوسع.
        source = (
            "ALLOWED = {\n"
            "    ('widgets.py', 'write'): (1, 'one writer'),\n"
            "    ('widgets.py', 'write'): (5, 'the whole module may write'),\n"
            "}\n")
        found = duplicate_keys(source)
        self.assertEqual([(key, first, second) for key, first, second in found],
                         [("(widgets.py, write)", 2, 3)])
