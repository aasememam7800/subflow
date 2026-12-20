import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/tmp/q1/tests"); sys.path.insert(0, "/tmp/q1")
import i18n
from PySide6 import QtWidgets
from subflow_qt import theme
from test_qt import FakeEngine, make_video
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
i18n.load(); i18n.set_language("ar")
engine = FakeEngine({}); values = engine.load_settings(); values["ui_language"]="ar"
theme.apply(app, True, 100)
from subflow_qt.window import MainWindow
for width in (1024, 1400):
    w = MainWindow(engine, values); w.apply_direction(); w.resize(width, 760 if width==1024 else 900); w.show()
    app.processEvents()
    os.makedirs("/tmp/render_files", exist_ok=True)
    w.add_paths([make_video("/tmp/render_files", "a.mp4")]); app.processEvents()
    q = w.workspace.queue
    print(width, "panel", q.width(),
          "title", q.title.sizeHint().width(), "count", q.count.sizeHint().width(),
          "start", q.start_btn.sizeHint().width(), "clear", q.clear_btn.sizeHint().width(),
          "add", q.add_btn.sizeHint().width(), "title_width_now", q.title.width(),
          "title_text", repr(q.title.text()))
    w.close()
