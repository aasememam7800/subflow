# -*- coding: utf-8 -*-
"""مالقاش اتنين في نفس الخانة في شبكة «قبل البدء».

العيب: `family_note` كانت في الصف 2 ممتدة على الأعمدة 0-5، وفي نفس الصف
`device_hint` في 4-5. النصّين بيترسموا فوق بعض، واللي بيبان جملة مش مقروءة -
في العربي عند ١٤٠٪ كانت أوضح، وفي أي مقاس تاني كانت موجودة برضه.

الفحص بيسأل عن الشكل: كل عنصر في الشبكة بياخد (صف، عمود، مدى) ومحدش بياخد
خانة أخدها غيره.
"""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture

if HAVE_QT:
    from PySide6 import QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class NoTwoLabelsShareACell(WorkspaceFixture, unittest.TestCase):
    def test_the_preset_grid_has_no_overlapping_cells(self):
        from subflow_qt.preflight import PreflightDialog
        _engine, window = self.make(lang="ar")
        folder, paths = self.files("one.mp4")
        window.add_paths(paths)
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        dialog.resize(1100, 760)
        dialog.show()
        self.app.processEvents()

        grids = dialog.findChildren(QtWidgets.QGridLayout)
        self.assertTrue(grids, "the preset grid was not found")
        for grid in grids:
            taken = {}
            for index in range(grid.count()):
                item = grid.itemAt(index)
                widget = item.widget()
                if widget is None:
                    continue
                row, column, row_span, column_span = grid.getItemPosition(index)
                for r in range(row, row + max(1, row_span)):
                    for c in range(column, column + max(1, column_span)):
                        other = taken.get((r, c))
                        self.assertIsNone(
                            other,
                            "%s and %s both occupy row %d column %d, so one is drawn "
                            "over the other" % (
                                other.objectName() or other.__class__.__name__ if other else "?",
                                widget.objectName() or widget.__class__.__name__, r, c))
                        taken[(r, c)] = widget


if __name__ == "__main__":
    unittest.main(verbosity=2)
