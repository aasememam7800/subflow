# -*- coding: utf-8 -*-
"""يطبع حارس المقاس الأدنى على الجهاز اللي بيشغّله، لكل لغة وكل حجم خط.

الرقم ٧٧٩ اللي في وصف 209 اتقاس على صندوق offscreen واحد، ولما اتقاس تاني
على صندوق تاني طلع ٦١٤. السؤال اللي محتاج إجابة هو رقم Windows حقيقي، لأن
ده الجهاز اللي الناس بتشغّل عليه: هل الحارس بيعدّي ارتفاع شاشة ٧٦٨ ولا لأ.

بيشتغل زي اختبارات الهندسة بالظبط: نفس النافذة، نفس السكربت الافتراضي، نفس
الخط، ومن غير أي بيانات تجريبية. الطباعة بس، وما بيفشلش.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402
tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from test_qt import FakeEngine  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    screen = app.primaryScreen()
    geo = screen.availableGeometry() if screen is not None else None
    print("platform=%s python=%s" % (sys.platform, sys.version.split()[0]))
    if geo is not None:
        print("screen available=%dx%d (this is the runner's virtual screen, "
              "not a laptop panel)" % (geo.width(), geo.height()))
    print("%-4s %-6s %-12s %-12s" % ("lang", "scale", "guard", "workspace ask"))
    for lang in ("en", "ar"):
        for scale in (100, 125, 140):
            i18n.set_language(lang)
            engine = FakeEngine()
            values = engine.load_settings()
            values["ui_language"] = lang
            theme.apply(app, True, 100)
            window = MainWindow(engine, values)
            window.show()
            app.processEvents()
            window.resize(1060, 760)
            app.processEvents()
            window.set_language(lang)
            window.set_font_scale(scale)
            for _ in range(6):
                app.processEvents()
            window.resize(1, 1)
            for _ in range(6):
                app.processEvents()
            guard = window.minimumSize()
            need = window.workspace.minimumSizeHint()
            print("%-4s %-6d %-12s %-12s" % (
                lang, scale, "%dx%d" % (guard.width(), guard.height()),
                "%dx%d" % (need.width(), need.height())))
            window.close()
            app.processEvents()


if __name__ == "__main__":
    main()
