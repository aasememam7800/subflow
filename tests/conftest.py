# -*- coding: utf-8 -*-
"""Per-test timeouts for Qt tests without forced widget cleanup.

A Qt test can hang inside an event-loop callback, and the global 180-second
pytest timeout costs too much time before the job shows where. Give GUI modules
shorter deadlines by collection name, and let Qt own its own widget lifecycle.
"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QT_TIMEOUTS = (("test_theme", 10), ("test_qt", 60))


def pytest_collection_modifyitems(config, items):
    for item in items:
        name = getattr(getattr(item, "module", None), "__name__", "") or ""
        short = name.rsplit(".", 1)[-1]
        for prefix, seconds in QT_TIMEOUTS:
            if short.startswith(prefix):
                item.add_marker(pytest.mark.timeout(seconds))
                break
