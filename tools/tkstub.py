# -*- coding: utf-8 -*-
"""بديل tkinter على جهاز التطوير: للقطات الشاشة والاختبارات على لينكس بس.

البرنامج نفسه بيشتغل على ويندوز وفيه tkinter. على صندوق لينكس ده tkinter مش
متسطّب، و engine.py بيسحب video_clean اللي بيسحب ui اللي بيسحب tkinter — فالواجهة
الجديدة ماكانتش هتفتح خالص هنا. الوحدة دي بتحط أسماء بديلة عشان الاستيراد يعدّي؛
مفيش أي رسم Tk بيحصل، وواجهة Qt هي اللي بترسم.
"""
import sys
import types


class _Dummy(object):
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return _Dummy()

    def __call__(self, *args, **kwargs):
        return _Dummy()

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False


def _module(name):
    module = types.ModuleType(name)

    def __getattr__(attribute):
        if attribute.startswith("__"):
            raise AttributeError(attribute)
        fake = type(attribute, (_Dummy,), {})
        setattr(module, attribute, fake)
        return fake

    module.__getattr__ = __getattr__
    sys.modules[name] = module
    return module


def install():
    """بيسجّل البدائل لو tkinter مش موجود. بيرجّع True لو حط بدائل."""
    try:
        import tkinter  # noqa: F401
        return False
    except Exception:
        pass
    if getattr(sys.modules.get("tkinter"), "_subflow_stub", False):
        return True
    root = _module("tkinter")
    root._subflow_stub = True
    for extra in ("ttk", "font", "messagebox", "filedialog", "simpledialog", "colorchooser"):
        child = _module("tkinter." + extra)
        setattr(root, extra, child)          # عشان from tkinter import ttk تجيب الوحدة
    _module("tkinterdnd2")
    return True
