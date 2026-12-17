# -*- coding: utf-8 -*-
"""عقد المحرك اللي الواجهة الجديدة بتكلّمه — معرّف مرة واحدة.

المشكلة اللي الملف ده بيقفلها: الواجهة (subflow_qt) بتنادي المحرك من غير ما تعرف
هو مين، والـdouble اللي في الاختبارات كان نسخة مكتوبة بإيد. لما الواجهة بقت بتنادي
أعضاء جديدة (المحرك المحلي، التغطية، المحرك المدفوع)، النسخة القديمة فضلت زي ما هي
والاختبارات وقعت بـ100 خطأ جوّه الصفحات بدل ما تقول «العضو الفلاني ناقص».

الحل: العقد بيتقرا من كود الواجهة نفسه بـAST — كل `self.engine.X` — فمفيش قايمة
تانية تتزامن مع الواجهة وتنسى. الاختبارات وفحص الإصدار بيقارنوا بيها المحرك
الحقيقي والـdouble، فأي عضو جديد بيتنسى بيفشل بالاسم وعلى سطر واحد.
"""

import ast
import os

HERE = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(HERE, "subflow_qt")


def ui_members(ui_dir=None):
    """أعضاء المحرك اللي الواجهة بتناديها (self.engine.X) من قراءة الكود."""
    folder = ui_dir or UI_DIR
    found = set()
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(folder, name)
        try:
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), path)
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            owner = node.value
            # self.engine.X بس: ده الشكل اللي الواجهة بتستخدمه
            if (isinstance(owner, ast.Attribute) and owner.attr == "engine"
                    and isinstance(owner.value, ast.Name) and owner.value.id == "self"):
                found.add(node.attr)
    return sorted(found)


def missing_from(target):
    """الأعضاء الناقصة في target (موديول أو كلاس أو mock) بالاسم."""
    return [name for name in ui_members() if not hasattr(target, name)]


def problems(target, label):
    """رسالة واحدة مفهومة، أو "" لو العقد متحقّق."""
    missing = missing_from(target)
    if not missing:
        return ""
    return "%s is missing %d engine member(s): %s" % (label, len(missing), ", ".join(missing))

