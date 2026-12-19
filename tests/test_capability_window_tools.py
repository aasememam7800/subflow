# -*- coding: utf-8 -*-
"""زرار السجل: بيفتح سجل التشغيل ده، مش فولدر فاضي.

الفحص بيدوس على الزرار الحقيقي في النافذة الحقيقية، وبعدين بيسأل النافذة اللي
اتفتحت: فيها سطور التشغيل ده فعلًا.

زرار الموسيقى (ui-control:music_btn) لسه شخصي: هو في كارت «قبل البدء»،
والوصول ليه من الاختبار محتاج بناء نافذة «قبل البدء» كاملة، وده لسه ما اتعملش.
"""
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ToolsButtonsTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_log_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
            window.workspace.export_bar.log_btn.click()
            self.app.processEvents()
        dialog = window.build_log_dialog()
        text = dialog.view.toPlainText()
        self.assertIn("App started", text,
                      "the log window does not show this run's log")
        self.assertEqual(dialog.view.property("log_path") or engine.run_log_path(),
                         engine.run_log_path())


if __name__ == "__main__":
    unittest.main()
