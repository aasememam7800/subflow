import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/tmp/q1/tests"); sys.path.insert(0, "/tmp/q1")
import i18n
from PySide6 import QtWidgets
from subflow_qt import theme
from test_qt import FakeEngine, make_video, wait_until
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
i18n.load(); i18n.set_language("ar")
engine = FakeEngine({}); values = engine.load_settings(); values["ui_language"] = "ar"
theme.apply(app, True, 100)
from subflow_qt.window import MainWindow
w = MainWindow(engine, values); w.apply_direction(); w.resize(1024, 760); w.show(); app.processEvents()
os.makedirs("/tmp/render_files2", exist_ok=True)
w.add_paths([make_video("/tmp/render_files2", "one.mp4"), make_video("/tmp/render_files2", "two.mp4")])
app.processEvents()
w.start_batch()
while w.is_busy():
    app.processEvents()
app.processEvents()
q = w.workspace.queue
print("states", [e.state for e in w.batch.files], "redo visible", [r.redo.isVisible() for r in q.rows],
      "start enabled", q.start_btn.isEnabled(), "tip", q.start_btn.toolTip())
w.grab().save("/tmp/q1/w1024_done.png")
w.close()
