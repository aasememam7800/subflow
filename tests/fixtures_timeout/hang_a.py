# -*- coding: utf-8 -*-
"""Fixture: a test that never returns.

It is deliberately NOT named test_*.py so the runner never collects it in a
normal run; only the file-timeout tests point the runner at it by name.
"""
import time


def test_never_returns():
    while True:
        time.sleep(0.2)
