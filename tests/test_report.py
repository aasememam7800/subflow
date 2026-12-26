# -*- coding: utf-8 -*-
"""اختبار تقرير المشكلة: بيتبني من غير PySide6 ومن غير أي سر."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import report  # noqa: E402
import brand


def stub():
    log = os.path.join(tempfile.mkdtemp(), "subflow.log")
    with open(log, "w", encoding="utf-8") as handle:
        handle.write("line one\nline two\n")
    return {"version": "4.0.0", "engine": "3.4.36", "logs": os.path.dirname(log),
            "run_log": log, "settings": {"ui_language": "ar", "google_api_key": "SECRET",
                                         "deepl_key": "", "dark": True}}


def test_collect_shape():
    data = report.collect(stub())
    for key in ("when", "ui_version", "engine_version", "python", "platform", "tools",
                "settings", "log_tail"):
        assert key in data, key
    assert data["ui_version"] == "4.0.0"
    assert data["engine_version"] == "3.4.36"


def test_secrets_removed():
    data = report.collect(stub())
    assert data["settings"]["google_api_key"] == "***"
    assert data["settings"]["deepl_key"] == ""
    assert data["settings"]["ui_language"] == "ar"
    text = report.render(data)
    assert "SECRET" not in text


def test_log_tail_and_render():
    data = report.collect(stub())
    assert data["log_tail"][-1] == "line two"
    text = report.render(data)
    assert brand.say("{product} problem report") in text
    assert "engine_version" in text


def test_write_file():
    target = os.path.join(tempfile.mkdtemp(), "report.txt")
    path = report.write(target, stub())
    assert os.path.exists(path)
    with open(path, encoding="utf-8") as handle:
        body = handle.read()
    assert "3.4.36" in body


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_"):
            func()
            print("PASS", name)
    print("4/4")
