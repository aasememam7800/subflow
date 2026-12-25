# -*- coding: utf-8 -*-
"""Fixture: a TestCase whose second method never returns.

Same purpose as hang_a.py - not named test_*.py, so a normal run never collects
it - but this one hangs inside a TestCase method, which is the shape the
folder-watch file hung in on 2026-12-25. The first method passes, so the
progress file has to name the second one, not the file and not the first.
"""
import time
import unittest


class HangsInAMethod(unittest.TestCase):
    def test_this_one_finishes(self):
        self.assertTrue(True)

    def test_this_one_never_returns(self):
        while True:
            time.sleep(0.2)
