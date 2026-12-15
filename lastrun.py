# -*- coding: utf-8 -*-
"""آخر تشغيل: أنهي فيديوهات اتحرقت، عشان زرار «افتح الفيديو المحروق» يشتغل.

الملف ده من غير tkinter قصدًا، عشان الاختبارات تشغّله من غير واجهة.
"""

import json
import os

NAME = "last-run.json"


def path(app_data):
    return os.path.join(app_data, NAME)


def save(app_data, burned):
    """بيحفظ مسارات الفيديوهات المحروقة. قايمة فاضية معناها مفيش حرق."""
    data = {"burned": [str(item) for item in (burned or []) if item]}
    try:
        os.makedirs(app_data, exist_ok=True)
        with open(path(app_data), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        return True
    except Exception:
        return False


def load(app_data):
    """بيرجع المسارات اللي لسه موجودة على الجهاز بس."""
    try:
        with open(path(app_data), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        return []
    items = data.get("burned") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    found = []
    for item in items:
        if isinstance(item, str) and item and os.path.exists(item):
            found.append(item)
    return found


def action(burned):
    """القرار بتاع الزرار.

    واحد  -> ("open", path)   افتح الفيديو نفسه
    أكتر  -> ("folder", None) افتح الفولدر، مش واحد ونسيب الباقي
    صفر   -> ("none", None)   مفيش حاجة، والزرار يبقى مقفول
    """
    items = [item for item in (burned or []) if item]
    if len(items) == 1:
        return ("open", items[0])
    if len(items) > 1:
        return ("folder", None)
    return ("none", None)
