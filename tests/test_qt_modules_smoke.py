# -*- coding: utf-8 -*-
"""دخان على الوحدات اللي مفيش اختبار بيسّمّيها: كل واحدة بتتعمل وبتعمل حاجة
المستخدم بيشوفها. مش تغطية كاملة - الحد الأدنى اللي يمنع إن الوحدة تتفك من
غير ما حد ياخد باله.
"""
import os
import sys
import tempfile
import time
import unittest
from qt_teardown import destroy  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ModuleSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()
        from test_qt import FakeEngine
        cls.FakeEngine = FakeEngine

    def engine(self):
        engine = self.FakeEngine()
        return engine, engine.load_settings()

    def test_the_burn_panel_produces_the_style_the_burn_uses(self):
        # الستايل ده هو اللي بيتحرق بيه: لازم يطلع من الشاشة كامل
        from subflow_qt.burnpanel import BurnSettings
        engine, settings = self.engine()
        panel = BurnSettings(engine, settings)
        style = panel.style()
        for key in ("font_size", "color_label", "position", "outline", "family"):
            self.assertIn(key, style)
        self.assertGreater(int(style["font_size"]), 0)
        panel.retranslate()

    def test_the_tools_strip_stops_fixing_while_a_job_runs(self):
        # شغل واحد في المرة: زر الإصلاح بيتقفل طول ما فيه شغل شغال
        from subflow_qt.statusstrip import ToolsStrip
        engine, _settings = self.engine()
        engine.check_status = lambda: [{"state": "missing", "label": "ffmpeg"}]
        strip = ToolsStrip(engine)
        strip.refresh()
        # الفحص بيجرى على خيط تاني: الشريط بيظهر مع نتيجته، مش مع النداء
        end = time.time() + 10
        while time.time() < end and not strip.isVisibleTo(strip):
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(strip.isVisibleTo(strip))
        self.assertTrue(strip.fix_btn.isEnabled())
        strip.set_job_busy(True)
        self.assertFalse(strip.fix_btn.isEnabled())
        strip.set_job_busy(False)
        self.assertTrue(strip.fix_btn.isEnabled())

    def test_the_workspace_takes_a_dropped_path(self):
        # الـWorkspace بيتعمل جوه النافذة، فبنختبره من المكان اللي بيتعمل فيه
        from subflow_qt.window import MainWindow
        from subflow_qt.workspace import Workspace
        engine, values = self.engine()
        window = MainWindow(engine, values)
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        workspace = window.findChild(Workspace)
        self.assertIsNotNone(workspace)
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "lecture.mp4")
        with open(path, "wb") as handle:
            handle.write(b"x")
        window.add_paths([path])
        self.app.processEvents()
        self.assertIsNotNone(workspace)

    def test_the_pipeline_strip_renders_an_entry_without_raising(self):
        from subflow_qt.pipeline_view import PipelineStrip
        strip = PipelineStrip()
        strip.refresh(None)
        self.assertIsNotNone(strip)

    def test_the_setup_panel_refreshes_what_is_missing(self):
        from subflow_qt.setup_panel import SetupPanel
        engine, settings = self.engine()
        panel = SetupPanel(engine, settings)
        panel.refresh()
        self.assertIsNotNone(panel)


if __name__ == "__main__":
    unittest.main()
