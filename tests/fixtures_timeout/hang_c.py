# -*- coding: utf-8 -*-
"""Fixture: a second file that never returns, to prove two hangs are both kept.

Same shape as hang_a.py and, like it, outside test_*.py collection.
"""
import time


def test_also_never_returns():
    while True:
        time.sleep(0.2)
