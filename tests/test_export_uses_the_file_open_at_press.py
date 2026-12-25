# -*- coding: utf-8 -*-
"""التصدير بيصدّر الملف اللي كان مفتوح وقت ما الشخص داس «تصدير».

الباب: زرار التصدير. `_export_as` بتقرا مسار الترجمة من `self.lineset.path`
— والقراية دي كانت جوّه الدالة اللي بتتنفّذ على خيط تاني. فلو المستخدم فتح
ملف تاني والتصدير لسه ما اشتغلش، vtt/txt/ass/docx/pdf بيطلعوا نسخة من الملف
الجديد وباسم القديم.

الاختبار بيمسك اللحظة اللي بينهم بدل ما يسابق الخيط: بياخد الدالة اللي
الطابور هيشغّلها (قبل ما تتشغّل)، بيغيّر الملف المفتوح، وبعد كده بيشغّلها.
ده بالظبط الترتيب اللي بيحصل في الحياة: الخيط بيقوم بعد ما الزرار اشتغل.
"""
import os
import unittest
from unittest import mock

import subflow_qt.worker as qworker
from test_qt import (FakeEngine, HAVE_QT, WorkspaceFixture, make_srt, make_video,
                     wait_until)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ExportUsesTheFileOpenWhenPressed(WorkspaceFixture, unittest.TestCase):
    def test_switching_files_before_the_export_runs_still_exports_the_first(self):
        engine, window = self.make(lang="en")
        first = make_srt(None, "first.srt", lines=3)
        second = make_srt(None, "second.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(first), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(first)
        self.app.processEvents()

        started = []

        def capture(_runner, func, on_error=None, run_id=None):
            started.append(func)
            return True

        with mock.patch.object(qworker.TaskRunner, "start", capture):
            window.export(["vtt"])          # الباب: فعل التصدير نفسه

        # الشخص فتح ترجمة تانية والتصدير لسه ما نزلش على الخيط
        window.lineset.load(second)

        self.assertTrue(started, "the export never reached a worker")
        for func in started:
            func(None)

        self.assertEqual([path for path, _kind in engine.exported], [first],
                         "the export read the file that was open when its worker "
                         "finally ran, not the one that was open when Export was "
                         "pressed")

    def test_the_status_line_still_says_which_format_finished(self):
        """الحارس: المسار اتقفل، ومفيش رسالة اتغيّرت معاه."""
        engine, window = self.make(lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.export(["vtt"])
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "exported", []),
                                   timeout=15))
        self.assertEqual([path for path, _kind in engine.exported], [path])
        self.assertTrue(wait_until(
            self.app,
            lambda: "VTT" in window.workspace.lines.strip_text.text(),
            timeout=15),
            "the export finished but the status line does not name the format: %r"
            % window.workspace.lines.strip_text.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
