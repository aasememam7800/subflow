# -*- coding: utf-8 -*-
"""اختصارات المحرر: المسافة والأقواس، ومتى ما يشتغلوش.

القاعدة: المفتاح بيوصل للاختصار لما الفوكس على الجدول أو على الصفحة. لما يكون
في مربع نص بنكتب، ولما يكون على زرار بنسيب Qt يدوّسه، فما فيش حرف بيتاكل ولا
حاجة بتتنفّذ مرتين.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from PySide6.QtTest import QTest
    from subflow_qt import pages_editor
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False

if HAVE_QT:
    from subflow_qt.strings import tr  # noqa: E402
else:  # pragma: no cover
    def tr(key):
        return key


def _seconds(text):
    text = str(text).strip().replace(".", ",")
    hours, minutes, rest = text.split(":")
    seconds, millis = rest.split(",") if "," in rest else (rest, "0")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int((millis + "000")[:3]) / 1000.0


def read_srt(path):
    rows = []
    with open(path, encoding="utf-8-sig") as handle:
        for block in handle.read().split("\n\n"):
            lines = [line for line in block.strip().splitlines() if line.strip()]
            if len(lines) >= 2 and "-->" in lines[1]:
                left, right = lines[1].split("-->")
                rows.append([_seconds(left), _seconds(right), " ".join(lines[2:])])
    return rows


def write_srt(path, rows):
    with open(path, "w", encoding="utf-8") as handle:
        for index, (start, end, text) in enumerate(rows, 1):
            handle.write("%d\n%s --> %s\n%s\n\n" % (
                index, _stamp(start), _stamp(end), text))
    return path


def _stamp(seconds):
    millis = int(round(float(seconds) * 1000))
    hours, millis = divmod(millis, 3600000)
    minutes, millis = divmod(millis, 60000)
    secs, millis = divmod(millis, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


class _StubEngine:
    APP_VERSION = "0.0.0"

    def __init__(self):
        self.saved = []

    def read_subs(self, path):
        return read_srt(path)

    def save_subs(self, path, rows):
        write_srt(path, rows)
        self.saved.append((path, [list(row) for row in rows]))
        return path

    def log_exception(self, note):
        pass

    def output_dir(self):
        return tempfile.gettempdir()

    def friendly_error(self, error):
        return str(error)


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class EditorKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.engine = _StubEngine()
        self.page = pages_editor.EditorPage(self.engine, {})
        self.page.retranslate()
        self.page.show()
        self.app.processEvents()

    def load(self, rows=None):
        rows = rows or [[1.0, 2.0, "one"], [3.0, 4.0, "two"], [5.0, 6.0, "three"]]
        path = write_srt(os.path.join(self.folder, "a.srt"), rows)
        self.page.load_file(path)
        self.app.processEvents()
        return path

    def select(self, rows):
        model = self.page.table.selectionModel()
        model.clearSelection()
        flags = QtCore.QItemSelectionModel.Select | QtCore.QItemSelectionModel.Rows
        for row in rows:
            model.select(self.page.table.model().index(row, 0), flags)
        self.page.current = rows[0]
        self.app.processEvents()

    def focus_table(self):
        self.page.table.setFocus()
        self.app.processEvents()

    # ---------- الأقواس ----------
    def test_the_closing_bracket_moves_the_selected_cue_later(self):
        self.load()
        self.focus_table()
        self.select([1])
        QTest.keyClick(self.page.table, QtCore.Qt.Key_BracketRight)
        self.assertAlmostEqual(self.page.rows[1][0], 3.1, places=3)
        self.assertAlmostEqual(self.page.rows[1][1], 4.1, places=3)
        self.assertAlmostEqual(self.page.rows[0][0], 1.0, places=3)

    def test_the_opening_bracket_moves_the_selected_cue_earlier(self):
        self.load()
        self.focus_table()
        self.select([1])
        QTest.keyClick(self.page.table, QtCore.Qt.Key_BracketLeft)
        self.assertAlmostEqual(self.page.rows[1][0], 2.9, places=3)
        self.assertAlmostEqual(self.page.rows[1][1], 3.9, places=3)

    def test_the_bracket_moves_every_selected_cue(self):
        self.load()
        self.focus_table()
        self.select([0, 2])
        QTest.keyClick(self.page.table, QtCore.Qt.Key_BracketRight)
        self.assertAlmostEqual(self.page.rows[0][0], 1.1, places=3)
        self.assertAlmostEqual(self.page.rows[2][0], 5.1, places=3)
        self.assertAlmostEqual(self.page.rows[1][0], 3.0, places=3)

    def test_the_bracket_never_goes_below_zero(self):
        self.load([[0.05, 0.6, "start"]])
        self.focus_table()
        self.select([0])
        QTest.keyClick(self.page.table, QtCore.Qt.Key_BracketLeft)
        self.assertEqual(self.page.rows[0][0], 0.0)
        self.assertGreaterEqual(self.page.rows[0][1], 0.2)

    def test_the_nudge_is_what_gets_saved(self):
        path = self.load()
        self.focus_table()
        self.select([1])
        QTest.keyClick(self.page.table, QtCore.Qt.Key_BracketRight)
        self.assertTrue(self.page.dirty)
        self.page.save()
        saved = read_srt(path)
        self.assertAlmostEqual(saved[1][0], 3.1, places=3)
        self.assertAlmostEqual(saved[1][1], 4.1, places=3)

    # ---------- المسافة ----------
    def test_space_previews_the_cue_under_the_cursor(self):
        self.load()
        self.focus_table()
        self.select([1])
        calls = []
        self.page.render_frames = lambda: calls.append(self.page.current)
        QTest.keyClick(self.page.table, QtCore.Qt.Key_Space)
        self.assertEqual(calls, [1])

    def test_space_does_not_fire_while_the_find_box_has_focus(self):
        self.load()
        self.page.find_edit.setFocus()
        self.app.processEvents()
        calls = []
        self.page.render_frames = lambda: calls.append("preview")
        QTest.keyClick(self.page.find_edit, QtCore.Qt.Key_Space)
        self.assertEqual(calls, [])
        self.assertEqual(self.page.find_edit.text(), " ")

    def test_space_does_not_fire_while_a_button_has_focus(self):
        self.load()
        button = self.page.op_buttons["tidy"]
        button.setFocus()
        self.app.processEvents()
        previews, tidies = [], []
        self.page.render_frames = lambda: previews.append("preview")
        self.page.tidy = lambda: tidies.append("tidy")
        QTest.keyClick(button, QtCore.Qt.Key_Space)
        # اللي بيهمنا: الاختصار ما اشتغلش، فما فيش تنفيذ مرتين. تدويس الزرار
        # نفسه سلوك Qt، والاختبار ما بيحكمش عليه.
        self.assertEqual(previews, [])
        self.assertLessEqual(len(tidies), 1)

    def test_a_bracket_typed_in_the_find_box_is_a_character_not_a_nudge(self):
        self.load()
        self.page.find_edit.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.page.find_edit, QtCore.Qt.Key_BracketRight)
        self.assertAlmostEqual(self.page.rows[0][0], 1.0, places=3)
        self.assertEqual(self.page.find_edit.text(), "]")

    def test_a_bracket_typed_inside_a_cell_editor_is_text_not_a_nudge(self):
        # أخطر حالة: المستخدم بيكتب في الخلية، والقوس جزء من النص. لو الاختصار
        # اشتغل هنا، الحرف بيتاكل والسطر بيتحرك في نفس اللحظة.
        self.load()
        self.focus_table()
        self.select([1])
        before = [list(row) for row in self.page.rows]
        self.page.table.editItem(self.page.table.item(1, 3))
        self.app.processEvents()
        editor = self.page.table.findChild(QtWidgets.QLineEdit)
        self.assertIsNotNone(editor, "the cell editor did not open")
        QTest.keyClicks(editor, " ]x")
        self.app.processEvents()
        self.assertIn("]x", editor.text())
        self.assertEqual(self.page.rows, before, "the cue moved while the cell was being edited")

    # ---------- الاكتشاف والربط القديم ----------
    def test_the_nudge_buttons_show_their_key(self):
        self.assertIn("[", self.page.op_buttons["earlier"].toolTip())
        self.assertIn("]", self.page.op_buttons["later"].toolTip())
        self.assertIn(" ", self.page.preview_btn.toolTip())

    def test_the_old_bindings_still_work(self):
        path = self.load()
        self.focus_table()
        self.select([0])
        QTest.keyClick(self.page.table, QtCore.Qt.Key_BracketRight)
        QTest.keyClick(self.page, QtCore.Qt.Key_S, QtCore.Qt.ControlModifier)
        self.assertFalse(self.page.dirty)
        self.assertAlmostEqual(read_srt(path)[0][0], 1.1, places=3)
        # التراجع لسه شغال على التعديل
        QTest.keyClick(self.page, QtCore.Qt.Key_Z, QtCore.Qt.ControlModifier)
        self.assertAlmostEqual(self.page.rows[0][0], 1.0, places=3)
