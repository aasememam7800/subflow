# -*- coding: utf-8 -*-
"""أخطاء مبلوعة: بدل `except Exception: pass` الساكتة، بنسجّل كل موضع أول مرات من غير ما نغرق اللوج.

swallowed() مش بترمي استثناء أبدًا، وبتتنادى جوه except. بنعدّ كل موضع، وبنكتب أول 3 مرات بس.
"""
import os
import sys
import threading

MAX_LOGGED_PER_SITE = 3
_LOCK = threading.Lock()
_COUNTS = {}
_SINK = [None]


def set_sink(function):
    """function(text) - عادةً دالة log بتاعت البرنامج."""
    _SINK[0] = function


def swallowed(note=""):
    try:
        kind, error, tb = sys.exc_info()
        if kind is None:
            return
        caller = sys._getframe(1)
        site = "%s:%d" % (os.path.basename(caller.f_code.co_filename), caller.f_lineno)
        with _LOCK:
            count = _COUNTS.get(site, 0) + 1
            _COUNTS[site] = count
        if count > MAX_LOGGED_PER_SITE or _SINK[0] is None:
            return
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        origin = ""
        if tb is not None:
            origin = " (raised at %s:%d)" % (os.path.basename(tb.tb_frame.f_code.co_filename), tb.tb_lineno)
        text = "Ignored %s at %s: %s%s%s" % (kind.__name__, site, str(error)[:160], origin,
                                          " [%s]" % note if note else "")
        if count == MAX_LOGGED_PER_SITE:
            text += " (further repeats of this site are counted, not logged)"
        _SINK[0](text)
    except Exception:
        return


def summary(limit=15):
    """أكتر المواضع تكرارًا: بيتكتب في آخر اللوج عشان نعرف اللي بيتكرر."""
    with _LOCK:
        items = sorted(_COUNTS.items(), key=lambda pair: -pair[1])[:limit]
    return ", ".join("%s x%d" % pair for pair in items)


def reset():
    with _LOCK:
        _COUNTS.clear()
