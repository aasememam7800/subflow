import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import i18n
from PySide6 import QtWidgets, QtCore
from subflow_qt import theme
from test_qt import FakeEngine, make_video

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
i18n.load()
i18n.set_language("ar")

def build(width, height, busy=False, name="shot"):
    engine = FakeEngine({})
    values = engine.load_settings()
    values["ui_language"] = "ar"
    theme.apply(app, True, 100)
    from subflow_qt.window import MainWindow
    window = MainWindow(engine, values)
    window.apply_direction()
    window.resize(width, height)
    window.show()
    app.processEvents()
    folder = "/tmp/render_files"
    os.makedirs(folder, exist_ok=True)
    window.add_paths([make_video(folder, "clip one.mp4"), make_video(folder, "clip two.mp4")])
    app.processEvents()
    if busy:
        window.busy = True
        window._set_controls_busy()
        app.processEvents()
    out = "/tmp/q1/%s.png" % name
    window.grab().save(out)
    q = window.workspace.queue
    btn = q.start_btn
    print(name, "size", window.size().width(), window.size().height(),
          "start visible", btn.isVisible(), "start enabled", btn.isEnabled(),
          "text", repr(btn.text()), "pause visible", q.pause_btn.isVisible(),
          "count", repr(q.count.text()))
    window.close()

build(1024, 760, name="w1024")
build(1400, 900, name="w1400")
build(1024, 760, busy=True, name="w1024_busy")
