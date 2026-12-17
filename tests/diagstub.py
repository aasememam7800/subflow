# -*- coding: utf-8 -*-
"""ستاب لموديول التشخيص، بنفس الواجهة اللي المنتج بينادي عليها.

الاختبارات اللي بتستورد موديولات المنتج من غير ما تحمّل التشخيص كانت
بتحطّ موديول فاضي في sys.modules. الموديول الفاضي ده بيفضل مكانه، فأول
موديول منتج بيتحمّل بعده (`subtitles`) بيلاقي `diag` من غير `swallowed`،
فقراءة ملف تالف بترمي AttributeError بدل الخطأ الحقيقي. الستاب هنا
بيكمّل الواجهة عشان ما يحصلش ده.
"""
import sys
import types


def install():
    """يسجّل ستاب كامل لو مفيش diag متسجّل، وبيرجّعه في كل الحالات."""
    module = sys.modules.get("diag")
    if module is None:
        module = types.ModuleType("diag")
        sys.modules["diag"] = module
    if not hasattr(module, "swallowed"):
        module.swallowed = lambda note="": None
    if not hasattr(module, "set_sink"):
        module.set_sink = lambda function: None
    if not hasattr(module, "summary"):
        module.summary = lambda limit=15: []
    if not hasattr(module, "reset"):
        module.reset = lambda: None
    return module
