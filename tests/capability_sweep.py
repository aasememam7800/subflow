# -*- coding: utf-8 -*-
"""عائلة واحدة، فحص واحد: الاختبار بيلفّ على كل عضو في الصف، ويثبت كل واحد.

الشكل اللي العائلات كلها مبنية عليه: مش 188 اختبار، ولا اختبار واحد بيدّعي.
الصف في المانيفست بيسمّي أعضاؤه (`covers`)، والاختبار بيقرا نفس القايمة من
المانيفست - مش من نسخة مكتوبة بإيد في الاختبار - وبيمشي على كل عضو ويثبت
سلوكه. عضو اتنسي بيفشل الاختبار باسمه، مش بيعدّي كإنه اتغطّى.

`SWEEPS` في كل ملف بيقول للبوابة (tools/selfcheck.py) إن الملف ده هو الفحص
الآلي للصفوف دي. البوابة بتقارن الاتجاهين: صف بيشاور على ملف مش عارف إنه
فحصه = فشل، وملف بيقول إنه فحص صف مش موجود = فشل.
"""
import os
import sys

try:
    import tomllib
except ImportError:                                   # pragma: no cover
    import tomli as tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, "capabilities", "manifest.toml")


def rows():
    with open(MANIFEST, "rb") as handle:
        return tomllib.load(handle).get("capability") or []


def row(row_id):
    for item in rows():
        if str(item.get("id")) == row_id:
            return item
    raise AssertionError("no row %r in the manifest" % row_id)


def members(row_id):
    """أعضاء العائلة من المانيفست نفسه: القايمة اللي الفحص لازم يغطيها."""
    return [str(item) for item in (row(row_id).get("covers") or [])]


def check_member(family, cap_id, case):
    """فحص عضو واحد: الفشل بيسمّي المعرّف، مش العائلة."""
    if cap_id not in members(family):
        raise AssertionError("%s is not a member of %s" % (cap_id, family))
    try:
        case()
    except AssertionError as error:
        raise AssertionError("%s: %s" % (cap_id, error)) from None
    return cap_id


class Sweep(object):
    """عدّاد الأعضاء: كل عضو بيعلن نفسه بعد ما سلوكه اتأكد، والآخر بيتحاسب."""

    def __init__(self, row_id):
        self.row_id = row_id
        self.members = members(row_id)
        self.done = []

    def did(self, cap_id):
        if cap_id not in self.members:
            raise AssertionError("%s is not a member of %s" % (cap_id, self.row_id))
        if cap_id in self.done:
            raise AssertionError("%s was counted twice" % cap_id)
        self.done.append(cap_id)
        return cap_id

    def finish(self):
        missing = [item for item in self.members if item not in self.done]
        if missing:
            raise AssertionError(
                "%s: %d member(s) of the family were never checked: %s"
                % (self.row_id, len(missing), ", ".join(missing)))
        return self.done

    def __enter__(self):
        return self

    def __exit__(self, kind, value, trace):
        if kind is None:
            self.finish()
        return False


def cases(row_id, table):
    """الجدول لازم يغطي نفس أعضاء الصف بالظبط: زيادة أو نقص = فشل صريح."""
    expected = set(members(row_id))
    found = set(table)
    missing = sorted(expected - found)
    extra = sorted(found - expected)
    if missing or extra:
        raise AssertionError("%s: cases do not match the family (missing %s, extra %s)"
                             % (row_id, missing, extra))
    return table


def add_root():
    """المسار الجذري على sys.path مرة واحدة، لأي اختبار محرك أو نافذة."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    tools = os.path.join(ROOT, "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    return ROOT
