# -*- coding: utf-8 -*-
"""The start control has to be where the queue is, and on screen when it opens.

Aasem opened the app from Explorer, went looking for the button that starts the
queue, and could not find it: it lived at the bottom of the page's scrolling
column, under the options card, so at the default window size it sat past the
fold while the page's own "there is more below" hint admitted it. These tests
are the structural claim that it sits with the queue and stays visible at the
narrow end of the window sizes we support.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import tkstub  # noqa: E402

tkstub.install()

from test_qt import FakeEngine, HAVE_QT, destroy, make_video  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class StartControlTests(unittest.TestCase):
    def make(self):
        from PySide6 import QtWidgets
        from subflow_qt.pages import TranscribePage
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        engine = FakeEngine()
        page = TranscribePage(engine, engine.load_settings())
        self.addCleanup(destroy, page)
        return app, page

    def test_the_start_control_is_in_the_queue_card(self):
        _app, page = self.make()
        node, chain = page.start_btn.parentWidget(), []
        while node is not None:
            chain.append(node)
            node = node.parentWidget()
        self.assertIn(page.queue_card, chain,
                      "the start button is not inside the queue card: %r"
                      % ([type(w).__name__ for w in chain],))

    def test_the_start_control_is_on_screen_at_the_narrow_width(self):
        from PySide6 import QtCore
        app, page = self.make()
        page.resize(1024, 760)
        page.show()
        app.processEvents()
        viewport = page.scroll.viewport()
        top_left = page.start_btn.mapTo(viewport, QtCore.QPoint(0, 0))
        rect = QtCore.QRect(top_left, page.start_btn.size())
        self.assertTrue(viewport.rect().contains(rect),
                        "the start button is outside the visible area at 1024x760: "
                        "button %r inside viewport %r"
                        % (rect.getRect(), viewport.rect().getRect()))

    def test_start_is_disabled_and_says_why_while_the_queue_is_empty(self):
        from subflow_qt.strings import tr
        app, page = self.make()
        page.show()
        app.processEvents()
        self.assertFalse(page.start_btn.isEnabled(), "start is enabled with nothing queued")
        self.assertEqual(tr("why_start_empty"), page.start_btn.toolTip())
        page.add_paths([make_video(None, "clip.mp4")])
        app.processEvents()
        self.assertTrue(page.start_btn.isEnabled(),
                        "start stayed disabled after a file was queued")


if __name__ == "__main__":
    unittest.main(verbosity=2)
