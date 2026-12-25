# -*- coding: utf-8 -*-
"""كل ملف في «قبل البدء» بيتوصل له، مش أول سبعة وبس.

العيب: الجدول كان `ScrollBarAlwaysOff` بارتفاع ثابت 238 بكسل. من الملف
السابع الباقي مش على الشاشة، ومفيش شريط تمرير يوصّلك له، فلغته ما تتظبطش
والفحص ما بيقولش إن فيه باقي.

القياس على اللي المستخدم بيشوفه: الصف الأخير لازم يبقى جوه الشاشة بعد
التمرير، مش بس `rowCount` صح.
"""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, wait_until

if HAVE_QT:
    from PySide6 import QtCore, QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ThePreflightTableScrolls(WorkspaceFixture, unittest.TestCase):
    def _dialog(self, count):
        _engine, window = self.make(lang="en")
        folder, paths = self.files(*["clip%02d.mp4" % i for i in range(count)])
        window.add_paths(paths)
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        # من غير عرض وترتيب، الـviewport ارتفاعه صفر والشريط مالوش معنى
        dialog.resize(1100, 760)
        dialog.show()
        self.app.processEvents()
        return dialog

    def test_twelve_files_are_all_reachable(self):
        dialog = self._dialog(12)
        table = dialog.table
        self.assertEqual(table.rowCount(), 12)
        self.assertNotEqual(table.verticalScrollBarPolicy(),
                            QtCore.Qt.ScrollBarAlwaysOff,
                            "the table still refuses to scroll, so every row past the "
                            "fixed height is unreachable")
        self.assertGreater(table.verticalScrollBar().maximum(), 0,
                           "twelve files fit in a fixed height and nothing can be "
                           "scrolled, which is the defect")
        last = table.item(11, 0)
        self.assertIsNotNone(last)
        table.scrollToItem(last, QtWidgets.QAbstractItemView.PositionAtCenter)
        rect = table.visualItemRect(last)
        viewport = table.viewport().rect()
        self.assertTrue(viewport.contains(rect.center()),
                        "the last row is not on screen after scrolling: row rect %r, "
                        "viewport %r" % (rect, viewport))
        box = table.cellWidget(11, 2)
        self.assertIsInstance(box, QtWidgets.QComboBox,
                              "the last file has no language box to set")
        self.assertTrue(box.isVisibleTo(table),
                        "the last file's language box is not reachable on screen")

    def test_the_height_follows_the_files_and_stops_at_the_screen(self):
        """الارتفاع بيتحرك مع الملفات، وبيقف عند سقف من الشاشة.

        القياس على ارتفاع الجدول نفسه، مش على الدالة اللي بتحسبه: دالة صح
        مش بتوصل للشاشة مش إصلاح.
        """
        small = self._dialog(3).table.height()
        big = self._dialog(12).table.height()
        self.assertLess(small, big,
                        "the table is the same height for three files and twelve")
        screen = QtWidgets.QApplication.primaryScreen().availableGeometry().height()
        self.assertLess(big, int(screen * 0.5),
                        "the table takes more than half the screen (%d of %d)"
                        % (big, screen))


    def test_the_row_is_as_tall_as_the_font_needs(self):
        """ارتفاع الصف من مقاس الخط، مش 30 ثابتة.

        الاختبار بيبني النافذة على 140% زي ما التطبيق بيعمل، ويقيس القاعدة
        (ارتفاع الخط + الهامش) والنتيجة على الشاشة: الصف 44 مش 30.
        """
        _engine, window = self.make(lang="en")
        self.addCleanup(window.set_font_scale, window.settings.get("font_scale", 100))
        window.set_font_scale(140)
        folder, paths = self.files(*["clip%02d.mp4" % i for i in range(3)])
        window.add_paths(paths)
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        table = dialog.table
        needed = table.fontMetrics().height() + 14
        self.assertEqual(max(30, needed),
                         table.verticalHeader().defaultSectionSize(),
                         "the row height is not following the font: the font needs "
                         "%d and the row is %d"
                         % (needed, table.verticalHeader().defaultSectionSize()))
        self.assertGreaterEqual(table.verticalHeader().defaultSectionSize(), 44,
                                "at 140%% the row is %d pixels, and the Arabic row "
                                "needs 44"
                                % table.verticalHeader().defaultSectionSize())


if __name__ == "__main__":
    unittest.main(verbosity=2)
