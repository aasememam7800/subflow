# -*- coding: utf-8 -*-
"""
ترجمة الواجهة: ملف واحد (lang.json) + تبديل اللغة من غير ما البرنامج يتقفل،
وقلب اتجاه التخطيط بين عربي (RTL) وإنجليزي (LTR).

المفاتيح في lang.json إنجليزي، وكل نص ناقص يظهر بالإنجليزي بدل ما يبقى فاضي.
"""

import json
import diag
import os
import re
try:
    import tkinter as tk
    from tkinter import ttk
except Exception:  # engine / Qt UI run without Tk
    tk = ttk = None

import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LANG_PATH = os.path.join(BASE_DIR, "lang.json")
if not os.path.exists(LANG_PATH):
    # جوّه حزمة PyInstaller الملفات في _internal أو جنب الـexe
    for _base in (getattr(sys, "_MEIPASS", ""),
                  os.path.dirname(os.path.abspath(sys.executable))):
        if _base:
            _candidate = os.path.join(_base, "lang.json")
            if os.path.exists(_candidate):
                LANG_PATH = _candidate
                break
# جدول اللغات: مصدر واحد للحقيقة. إضافة لغة = سطر هنا + نصوصها في lang.json.
# label هو اللي بيتعرض في القايمة بلغتها، rtl بتقرر اتجاه التخطيط وعلامات النص.
LANGUAGE_TABLE = (
    {"code": "ar", "label": "العربية", "english": "Arabic", "rtl": True},
    {"code": "en", "label": "English", "english": "English", "rtl": False},
    {"code": "tr", "label": "Türkçe", "english": "Turkish", "rtl": False},
    {"code": "fr", "label": "Français", "english": "French", "rtl": False},
    {"code": "es", "label": "Español", "english": "Spanish", "rtl": False},
    {"code": "ru", "label": "Русский", "english": "Russian", "rtl": False},
)
LANGS = tuple(item["code"] for item in LANGUAGE_TABLE)
RTL_LANGS = tuple(item["code"] for item in LANGUAGE_TABLE if item["rtl"])


def language_label(code):
    """اسم اللغة بلغتها، للقوايم."""
    for item in LANGUAGE_TABLE:
        if item["code"] == code:
            return item["label"]
    return str(code or "")


def language_choices():
    """(الاسم، الكود) لكل لغة في الجدول، جاهزة لأي قايمة اختيار."""
    return [(item["label"], item["code"]) for item in LANGUAGE_TABLE]


def normalize_language(code):
    """يحوّل أي قيمة قديمة أو غريبة لكود لغة معروف.

    بيقبل الكود (ar) أو الاسم الإنجليزي (Arabic)، وأي حاجة تانية بترجع لأول
    لغة في الجدول زي السلوك القديم.
    """
    value = str(code or "").strip().lower()
    for item in LANGUAGE_TABLE:
        if value == item["code"] or value == item["english"].lower():
            return item["code"]
    return LANGUAGE_TABLE[0]["code"]

_current = "ar"
_previous = "ar"
_strings = {}
_raw = {}
_reverse = {}
_missing = []


# قيم قديمة كانت بتتحفظ بالعربي في الإعدادات، بنحوّلها للإنجليزي
LEGACY_LABELS = {"أبيض": "White", "أصفر": "Yellow", "أخضر": "Green",
                 "أزرق فاتح": "Light blue", "فوق": "Top", "تحت": "Bottom"}


def migrate_label(value, default):
    text = str(value or "").strip()
    if not text:
        return default
    return LEGACY_LABELS.get(text, text)


def load(path=None):
    """يقرا ملف الترجمة. لو مش موجود، البرنامج يشتغل بالإنجليزي من غير ما يقع."""
    global _strings, _raw, _reverse
    path = path or LANG_PATH
    data = {}
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    _strings = {}
    _raw = {}
    _reverse = {}
    for lang in LANGS:
        table = data.get(lang) or {}
        clean = {}
        if isinstance(table, dict):
            for key, value in table.items():
                if isinstance(key, str) and isinstance(value, str) and value.strip():
                    clean[key] = value
        # النص الخام بيتحفظ قبل أي معالجة: واجهة Qt بتشكّل العربي بنفسها
        # ومش محتاجة علامات الاتجاه اللي Tk محتاجها.
        _raw[lang] = dict(clean)
        if lang in RTL_LANGS:
            # كل نص عربي بيتثبّت اتجاهه مرة واحدة وقت التحميل، فاللي بيتعرض
            # واللي بيتقارن في البحث العكسي بيمشوا على نفس النص بالظبط.
            clean = dict((key, bidi(value)) for key, value in clean.items())
        _strings[lang] = clean
        back = {}
        for key, value in clean.items():
            back.setdefault(value, key)
        _reverse[lang] = back
    return bool(_strings.get("ar"))


_LATIN_RUN = re.compile(r"(?<![%\w.])([A-Za-z][A-Za-z0-9]*(?:[ +._/-][A-Za-z0-9]+)*)")


def bidi(text):
    """بيثبّت اتجاه أي مقطع لاتيني جوه نص عربي، وبيمنع القفزة بتاعة النقطة الأخيرة.

    Tk بيرتّب المقاطع اللاتينية لوحده، فبندّي كل مقطع علامة LRM حواليه وبنقفل
    النص بعلامة RLM عشان النقطة والفاصلة يفضلوا في آخر السطر مش في أوله.
    """
    if not isinstance(text, str) or not text:
        return text
    marked = _LATIN_RUN.sub(lambda m: "\u200e" + m.group(0) + "\u200e", text)
    if marked.endswith("\u200f"):
        return marked
    return marked + "\u200f"


def t(text):
    """يترجم مفتاح إنجليزي. لو المفتاح مش موجود بيرجع المفتاح نفسه (إنجليزي)."""
    if not isinstance(text, str):
        return text
    value = (_strings.get(_current) or {}).get(text)
    if value:
        return value
    if text and _current == "ar" and text not in _missing and len(_missing) < 400:
        _missing.append(text)
    return text


def t_raw(text):
    """زي t() بالظبط، بس من غير علامات الاتجاه اللي Tk بيضيفها.

    واجهة Qt بتشكّل العربي بنفسها، فبتقرا النص الخام. لو المفتاح مش موجود
    بترجع لـt() عشان السلوك يفضل واحد.
    """
    if not isinstance(text, str):
        return text
    value = (_raw.get(_current) or {}).get(text)
    if value:
        return value
    return t(text)


def missing():
    return list(_missing)


_RERENDER = []


def on_language_change(function):
    """تسجيل دالة بتعيد رسم نص وقت التشغيل لما اللغة تتغير."""
    if function not in _RERENDER:
        _RERENDER.append(function)


def run_rerender():
    for function in list(_RERENDER):
        try:
            function()
        except Exception:
            diag.swallowed()


def language():
    return _current


def previous_language():
    return _previous


def set_language(lang):
    global _current, _previous
    _previous = _current
    _current = normalize_language(lang)
    return _current


def is_rtl():
    return _current in RTL_LANGS


def sep():
    """الفاصل بين العناصر: فاصلة عربية أو إنجليزية."""
    return "، " if is_rtl() else ", "


def is_key(text):
    """هل النص ده مفتاح موجود في ملف الترجمة؟"""
    return isinstance(text, str) and text in (_strings.get("ar") or {})


def key_for(text):
    """بحث عكسي: نص معروض في اللغة الحالية -> المفتاح الإنجليزي."""
    if not isinstance(text, str):
        return text
    return (_reverse.get(_current) or {}).get(text, text)


def key_for_previous(text):
    """بحث عكسي في اللغة اللي كانت معروضة قبل التبديل."""
    if not isinstance(text, str):
        return text
    return (_reverse.get(_previous) or {}).get(text, text)


# ---------- قلب اتجاه التخطيط ----------

_SIDE = {"right": "left", "left": "right"}
_ANCHOR = {"e": "w", "w": "e", "ne": "nw", "nw": "ne", "se": "sw", "sw": "se"}
_JUSTIFY = {"right": "left", "left": "right"}


def mirror_side(side):
    return _SIDE.get(str(side), side)


def mirror_anchor(anchor):
    return _ANCHOR.get(str(anchor), anchor)


def mirror_justify(justify):
    return _JUSTIFY.get(str(justify), justify)


def _num(value):
    try:
        return int(float(value))
    except Exception:
        return value


def mirror_padx(padx):
    """padx ممكن يكون رقم أو (يسار، يمين)."""
    if isinstance(padx, (tuple, list)):
        if len(padx) == 2:
            return (mirror_padx(padx[1]), mirror_padx(padx[0]))
        return padx
    return padx


def _all(widget):
    yield widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    for child in children:
        for item in _all(child):
            yield item


def remember_layout(root, store, overwrite=False):
    """يحفظ شكل التخطيط الأصلي (العربي) لكل عنصر.

    overwrite=True بيحدّث الخريطة بالحالة الحالية، وبنستخدمه وإحنا في العربي
    قبل أي قلب: الأصل هو اللي على الشاشة دلوقتي، مش لقطة قديمة ممكن تكون
    اتاخدت في نص البناء.
    """
    for widget in _all(root):
        try:
            if widget.winfo_manager() == "pack":
                if overwrite or widget not in store:
                    store[widget] = dict(widget.pack_info())
        except Exception:
            continue


def mirror_layout(root, rtl, store):
    """يقلب اتجاه كل الصفوف: عربي = زي ما اتبنت، إنجليزي = معكوسة."""
    for widget in _all(root):
        try:
            slaves = list(widget.pack_slaves())
        except Exception:
            continue
        if not slaves:
            continue
        # لازم نحفظ الحاوية اللي العنصر متعبّى فيها دلوقتي (ممكن تكون كارت،
        # مش الصفحة). من غير كده أي قلب اتجاه بيرجّع العناصر للصفحة والكروت
        # بتفضل فاضية.
        live_in = {}
        for child in slaves:
            try:
                live_in[child] = child.pack_info().get("in")
            except Exception:
                live_in[child] = None
        for child in slaves:
            if child not in store:
                try:
                    store[child] = dict(child.pack_info())
                except Exception:
                    diag.swallowed()
        # بنقلب بس العناصر اللي عندنا خياراتها الأصلية المخزّنة. أي عنصر
        # مالوش خيارات مخزّنة (زي حاجة اتبنت بعد آخر remember_layout) بنسيبه
        # زي ما هو خالص: كل مرة نفكّه ونرجّعه بخياراته الحالية كانت بتزحزحه
        # شوية كل تبديل لغة، والزحزحة بتتراكم.
        todo = [c for c in slaves if c in store]
        for child in todo:
            try:
                child.pack_forget()
            except Exception:
                diag.swallowed()

        for child in todo:
            info = store.get(child)
            if not info:
                continue
            side = info.get("side", "top")
            padx = info.get("padx", 0)
            pady = info.get("pady", 0)
            if not rtl:
                side = mirror_side(side)
                padx = mirror_padx(padx)
            options = {"side": side}
            for key in ("fill", "expand", "anchor", "ipadx", "ipady"):
                value = info.get(key)
                if value in (None, "", 0, "0"):
                    continue
                if key == "anchor" and not rtl:
                    value = mirror_anchor(value)
                options[key] = value
            if padx not in (None, "", 0, "0", (0, 0)):
                options["padx"] = padx
            if pady not in (None, "", 0, "0", (0, 0)):
                options["pady"] = pady
            container = live_in.get(child)
            try:
                if container:
                    child.pack(in_=container, **options)
                else:
                    child.pack(**options)
            except Exception:
                diag.swallowed()


def _text_of(widget, option):
    try:
        if option in widget.keys():
            return widget.cget(option)
    except Exception:
        return None
    return None


def translate_back(text):
    """يرجّع النص للغة الحالية من أي لغة كان معروض بيها.

    لو النص الحالي هو نفسه المفتاح (يعني إحنا في الإنجليزي)، البحث العكسي
    بيرجّع نفس النص، وده كان بيخلّي الرجوع للعربي يتخطّى العنصر.
    """
    key = key_for_previous(text)
    if key == text and is_key(text):
        key = text
    return t(key)


def _swap_text(widget, option):
    current = _text_of(widget, option)
    if not isinstance(current, str) or not current:
        return
    new = translate_back(current)
    if new == current:
        return
    try:
        widget.configure(**{option: new})
    except Exception:
        diag.swallowed()


def retranslate(root):
    """يبدل كل النصوص الظاهرة للغة الحالية من غير ما يعيد بناء الواجهة."""
    for widget in _all(root):
        for option in ("text", "label"):
            _swap_text(widget, option)
        # اتجاه النص جوه العنصر. القيمة الأصلية (زي ما العنصر اتبنى بالعربي)
        # بتتحفظ أول مرة وبس، وكل تبديل لغة بيحسب من الأصل ده. قبل كده كنا
        # بنقلب القيمة الحالية نفسها، فكل تبديل للإنجليزي كان بيقلبها تاني
        # والمحاذاة كانت بتفضل مقلوبة لما نرجع عربي — ودي كانت الزحزحة.
        for option in ("anchor", "justify"):
            try:
                if option not in widget.keys():
                    continue
                store_key = "_orig_" + option
                if not hasattr(widget, store_key):
                    value = str(widget.cget(option))
                    setattr(widget, store_key,
                            value if value in ("e", "w", "ne", "nw", "se", "sw",
                                               "right", "left") else None)
                original = getattr(widget, store_key, None)
                if not original:
                    continue
                if option == "anchor":
                    widget.configure(anchor=original if is_rtl()
                                     else mirror_anchor(original))
                else:
                    widget.configure(justify=original if is_rtl()
                                     else mirror_justify(original))
            except Exception:
                diag.swallowed()
        if isinstance(widget, ttk.Combobox):
            try:
                values = list(widget.cget("values") or ())
                swapped = []
                for item in values:
                    swapped.append(translate_back(str(item)))
                widget.configure(values=swapped)
            except Exception:
                diag.swallowed()
        if isinstance(widget, ttk.Treeview):
            try:
                for column in widget.cget("columns") or ():
                    heading = widget.heading(column, "text")
                    key = key_for_previous(str(heading))
                    if key != str(heading):
                        widget.heading(column, text=t(key))
                    anchor = str(widget.column(column, "anchor"))
                    if anchor in ("e", "w"):
                        widget.column(column, anchor=anchor if is_rtl()
                                      else mirror_anchor(anchor))
            except Exception:
                diag.swallowed()
        if isinstance(widget, ttk.Notebook):
            try:
                for index in range(widget.index("end")):
                    label = widget.tab(index, "text")
                    key = key_for_previous(str(label))
                    if key != str(label):
                        widget.tab(index, text=t(key))
            except Exception:
                diag.swallowed()
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            try:
                title = widget.wm_title()
                key = key_for_previous(str(title))
                if key != str(title):
                    widget.wm_title(t(key))
            except Exception:
                diag.swallowed()


load()
