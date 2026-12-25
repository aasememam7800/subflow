# -*- coding: utf-8 -*-
"""قوايم السماح في الاختبارات: مفتاح مكرر بيسيب صف بيسكت ويكسب.

قوايم السماح دي قوايم بايثون (`ALLOWED = {...}`) مش ملفات نصية، فالسطر الفاضي
اللي بيتشال مش بيطبق صف على اللي قبله زي ملفات الـallowlist النصية. الشكل
اللي بيحصل هنا مختلف ونفس النتيجة: مفتاح مكتوب مرتين في القاموس بياخد آخر
قيمة في صمت، فلو التانية هي الأوسع اتوسّع السماح من غير ما حد يكتب حاجة.

القوايم مش كلها على مستوى الوحدة: واحدة جوّه دالة، وواحدة هدفها `self.ALLOWED`،
وواحدة متعرّفة بأنوتيشن، وقايمة جوّه قايمة. المشي هنا بيشوف الأربعة، والعدد
اللي بيتطبع بيعدّها كلها.
"""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = sorted(name for name in os.listdir(HERE)
               if name.endswith(".py") and not name.startswith("."))

# القوايم اللي المشي لازم يشوفها بالاسم، مش بعدد: العدد بيكسر في صمت لما قايمة
# تالتة تظهر، والأسماء بتكسر بصوت عالي لما واحدة تتغيّر أو تتوه.
CENSUS_ALLOWLISTS = (
    "test_atomic_writes_are_the_only_way.py",
    "test_blank_rows_are_asked_about.py",
)


def _is_allowlist_name(name):
    upper = str(name or "").upper()
    return "ALLOW" in upper or "ALLOWED" in upper


def _target_name(target):
    """اسم الهدف: `ALLOWED` أو `self.ALLOWED` - الاتنين قوايم سماح."""
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def _dicts_in(value):
    """كل قاموس جوّه القيمة، والمتداخلة كمان."""
    if value is None:
        return []
    return [node for node in ast.walk(value) if isinstance(node, ast.Dict)]


def allowlist_dicts(tree):
    """كل قاموس بيمثل قايمة سماح، في أي مكان وبأي شكل من الأشكال دي:

    إسناد على مستوى الوحدة، إسناد جوّه دالة، هدف `Attribute` (`self.ALLOWED`)،
    و`AnnAssign` (`ALLOWED: dict = {...}`). والقاموس اللي جوّه قاموس بيتحسب
    كمان، وإلا قايمة متداخلة كانت هتعدّي من غير ما تتشاف ولا تتحسب.
    """
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            names = [_target_name(target) for target in node.targets]
        elif isinstance(node, ast.AnnAssign):
            names = [_target_name(node.target)]
        else:
            continue
        if not any(name and _is_allowlist_name(name) for name in names):
            continue
        found.extend(_dicts_in(node.value))
    return found


def duplicate_keys(source, path=""):
    """مفاتيح مكررة في قوايم السماح: (المفتاح، السطر الأول، السطر التاني)."""
    tree = ast.parse(source, filename=path or "<scratch>")
    found = []
    for literal in allowlist_dicts(tree):
        seen = {}
        for key in literal.keys:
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
    """(عدد الملفات، عدد القوايم، كل التكرارات، أسماء الملفات اللي فيها قوايم)."""
    files = 0
    literals = 0
    problems = []
    seen_files = set()
    for name in TESTS:
        path = os.path.join(root, name)
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        tree = ast.parse(source, filename=path)
        here = allowlist_dicts(tree)
        if here:
            files += 1
            seen_files.add(name)
            literals += len(here)
        for key, first, second in duplicate_keys(source, path):
            problems.append("%s:%d: `%s` is already a key at line %d; a duplicate "
                            "key in a dict literal is read silently and the last "
                            "one wins, so the wider entry would win without a word"
                            % (path, second, key, first))
    return files, literals, problems, seen_files


class NoDuplicateAllowlistKeys(unittest.TestCase):
    def test_no_allowlist_in_the_tests_repeats_a_key(self):
        files, literals, problems, seen = walk()
        print("\nallowlist keys: walked %d file(s) and %d dict literal(s) under tests/"
              % (files, literals))
        self.assertGreater(files, 0, "no allowlist literals were walked, so this proves nothing")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_the_walk_still_sees_the_census_allowlists_by_name(self):
        # العدد مش دليل: قايمة اتسمّت باسم تاني بتختفي من المشي والعدد بينزل في
        # صمت. الأسماء بتقول أي قايمة اتوهت.
        _files, _literals, _problems, seen = walk()
        missing = [name for name in CENSUS_ALLOWLISTS if name not in seen]
        self.assertEqual(missing, [], "the walk no longer sees these allowlists: %s"
                         % ", ".join(missing))

    def test_every_shape_of_allowlist_is_walked(self):
        # الأشكال اللي المشي كان أعمى عنها: جوّه دالة، هدف Attribute، أنوتيشن،
        # وقاموس متداخل. كل واحد فيهم بيحمل مفتاح مكرر ولازم يتشاف.
        shapes = {
            "module level": "ALLOWED = {'a': 1, 'a': 2}\n",
            "inside a function": "def f():\n    ALLOWED = {'a': 1, 'a': 2}\n",
            "attribute target": "class C:\n    def f(self):\n        self.ALLOWED = {'a': 1, 'a': 2}\n",
            "annotated": "ALLOWED: dict = {'a': 1, 'a': 2}\n",
            "nested dict": "ALLOWED = {'group': {'a': 1, 'a': 2}}\n",
        }
        for label, source in shapes.items():
            with self.subTest(shape=label):
                self.assertEqual([key for key, _first, _second in duplicate_keys(source)],
                                 ["a"], "the walk missed a duplicate in the %s shape" % label)
        # والفلتر لسه بيفلتر: اسم مش فيه ALLOW ما بيتحسبش قايمة سماح.
        self.assertEqual(duplicate_keys("OTHER = {'a': 1, 'a': 2}\n"), [])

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
