# -*- coding: utf-8 -*-
"""يقيس حارس المقاس الأدنى على الجهاز اللي بيشغّله، تحت مقياس عرض ويندوز.

الرقم ٧٧٩ اللي في وصف 209 ماجاش على ويندوز ولا على أي صندوق تاني (٦١٤).
والسؤال اللي بيحكم على «هل محتاجين scroll area» مش الحارس لوحده: ويندوز بيبقى
فيه display scaling شغّال (١٢٥٪ عادة على لابتوب ١٣٦٦×٧٦٨)، وحجم خط البرنامج
مضاعف تاني مستقل عنه. الاتنين بيتضاعفوا، فالشاشة المنطقية اللي البرنامج بيشوفها
بتصغر، والحارس بيكبر.

فالقياس بيتاخد مرتين: display scale ١٠٠ و١٢٥، وكل مرة بيطبع الشاشة المنطقية
اللي البرنامج بيشوفها فعلًا، والحارس، وطلب مقاس أكبر من الشاشة عشان يبان
البرنامج بيرجّعه ولا بيسيبه يطلع برّه.

مش بيفبرك DPI: بيطلب per-monitor awareness من ويندوز وبيقول اللي حصل، وبيقرا
QT_SCALE_FACTOR من البيئة زي ما هو.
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


def _dpi_awareness():
    """بيطلب من ويندوز إن العملية تبقى DPI-aware، وبيرجّع اللي حصل فعلًا."""
    if sys.platform != "win32":
        return "not windows (no DPI awareness to set)"
    try:
        import ctypes
        result = ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor
        if result == 0:
            return "per-monitor (SetProcessDpiAwareness(2) returned S_OK)"
        return "shcore refused with 0x%08x" % (result & 0xffffffff)
    except Exception as error:                                  # noqa: BLE001
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
            return "system aware (fallback after %s)" % error
        except Exception as second:                             # noqa: BLE001
            return "could not set it: %s / %s" % (error, second)


AWARENESS = _dpi_awareness()

from PySide6 import QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from test_qt import FakeEngine  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402


def build(app, lang, scale):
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
    return window


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    screen = app.primaryScreen()
    geo = screen.geometry() if screen is not None else None
    available = screen.availableGeometry() if screen is not None else None
    factor = os.environ.get("QT_SCALE_FACTOR") or "(unset)"
    dpr = screen.devicePixelRatio() if screen is not None else 0
    print("platform=%s python=%s" % (sys.platform, sys.version.split()[0]))
    print("dpi_awareness=%s" % AWARENESS)
    print("QT_SCALE_FACTOR=%s devicePixelRatio=%s" % (factor, dpr))
    if geo is not None:
        print("screen geometry=%dx%d available=%dx%d"
              % (geo.width(), geo.height(), available.width(), available.height()))
    print("%-4s %-6s %-12s %-12s" % ("lang", "scale", "guard", "workspace ask"))
    for lang in ("en", "ar"):
        for scale in (100, 125, 140):
            window = build(app, lang, scale)
            guard = window.minimumSize()
            need = window.workspace.minimumSizeHint()
            print("%-4s %-6d %-12s %-12s" % (
                lang, scale, "%dx%d" % (guard.width(), guard.height()),
                "%dx%d" % (need.width(), need.height())))
            window.close()
            app.processEvents()

    # طلب مقاس أكبر من الشاشة المنطقية: البرنامج بيرجّعه ولا بيسيبه يطلع برّه؟
    window = build(app, "en", 140)
    want = (available.width() + 400, available.height() + 400)
    window.resize(*want)
    for _ in range(6):
        app.processEvents()
    got = window.size()
    guard = window.minimumSize()
    print("oversize request=%dx%d -> window=%dx%d guard=%dx%d screen_available=%dx%d"
          % (want[0], want[1], got.width(), got.height(),
             guard.width(), guard.height(), available.width(), available.height()))
    print("clamped_to_screen=%s exceeds_screen=%s"
          % (got.width() <= available.width() and got.height() <= available.height(),
             got.width() > available.width() or got.height() > available.height()))
    window.close()
    app.processEvents()


if __name__ == "__main__":
    main()
