# -*- coding: utf-8 -*-
"""علامة الطلب في لوحة المتابعة اسمها request_id، ومش سر.

المراجعة لقت `token = object()` في `watch_panel.py`: اسمه بيوحي إنه رمز دخول،
وهو مجرد علامة هوية بتفرّق نتيجة مسح قديمة عن الحالية. الاختبارات دي بتمسك
رجوع الاسم، وبتشد الحارس اللي كان بيحميه (نتيجة مسح قديمة بتتشال) بحيث ما
يتشالش مع الاسم.
"""
import ast
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

try:
    from PySide6 import QtCore  # noqa: F401
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

PANEL = os.path.join(ROOT, "subflow_qt", "watch_panel.py")


def _tree():
    with open(PANEL, "r", encoding="utf-8") as handle:
        return ast.parse(handle.read())


def _names(tree):
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names |= {node.arg for node in ast.walk(tree) if isinstance(node, ast.arg)}
    names |= {node.name for node in ast.walk(tree)
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            names.add(node.arg)
    return names


def test_no_credential_word_names_the_request_marker():
    names = _names(_tree())
    leftovers = sorted(name for name in names if "token" in name.lower())
    assert not leftovers, "the identity marker is still called %s" % leftovers
    assert "request_id" in names, "the marker lost its name"


def test_the_scan_result_goes_through_the_guard():
    tree = _tree()
    panels = [node for node in tree.body
              if isinstance(node, ast.ClassDef) and node.name == "WatchPanel"]
    assert panels, "WatchPanel is gone"
    methods = [node for node in panels[0].body
               if isinstance(node, ast.FunctionDef) and node.name == "_scan_result"]
    assert methods, "_scan_result is gone"
    calls = {node.func.id for node in ast.walk(methods[0])
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert "is_current" in calls, "a scan result can land without being checked"


@unittest.skipUnless(HAVE_QT, "needs PySide6")
def test_a_stale_scan_result_is_dropped_and_the_current_one_is_taken():
    from subflow_qt import watch_panel

    current = object()
    request = (current, "inbox", 0.0)
    assert watch_panel.is_current(request, current), "the current result was dropped"
    assert not watch_panel.is_current(request, object()), "a stale result was taken"
    assert not watch_panel.is_current(None, current), "a result was taken with no request"
