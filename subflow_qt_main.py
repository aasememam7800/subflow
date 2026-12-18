# -*- coding: utf-8 -*-
"""SubFlow 4.x (واجهة PySide6). تشغيل: python subflow_qt_main.py"""
import sys
import traceback


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    import engine
    import explorer_menu
    import i18n
    if getattr(sys, "frozen", False):
        engine.run_cli_mode(sys.argv)      # لو اتطلب وضع أداة بيخرج هنا، وإلا بيكمّل عادي
    from PySide6 import QtWidgets
    from subflow_qt import theme
    from subflow_qt.window import MainWindow

    engine.start_log()
    from subflow_qt import UI_NAME, UI_VERSION
    engine.log("%s %s starting on engine %s" % (UI_NAME, UI_VERSION, engine.APP_VERSION))
    sys.excepthook = lambda *args: engine.log("Uncaught:\n" + "".join(traceback.format_exception(*args)))

    # ملف جاي من قايمة كليك يمين: النسخة اللي ماسكة الجلسة بتاخده، والنسخة دي
    # بتقفل من غير نافذة. الفحص قبل Qt عشان ما ندفعش تمن نافذة مش هتظهر.
    handed = explorer_menu.paths_from_argv(sys.argv[1:])
    if handed and engine.open_in_running_copy(handed):
        return 0

    settings = engine.load_settings()
    try:
        i18n.load()
    except Exception:
        engine.log_exception("i18n.load failed")
    i18n.set_language(settings.get("ui_language", "ar"))

    # تقريب DPI: من غير كده 125% و150% بيتقرّبوا لـ100% أو 200% والواجهة تبقى غلط الحجم
    try:
        from PySide6 import QtCore
        QtWidgets.QApplication.setHighDpiScaleFactorRoundingPolicy(
            QtCore.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        engine.log_exception("high-DPI rounding policy failed")

    app = QtWidgets.QApplication(sys.argv)
    if not engine.claim_session():
        # نسخة تانية ماسكة الجلسة: بنجيب نافذتها لو نقدر، ونقول للمستخدم بوضوح،
        # وبعدين نقفل من غير ما نلمس النسخة التانية ولا إعداداتها.
        engine.log("Another SubFlow window is open - leaving this copy")
        from subflow_qt.strings import tr
        raised = engine.raise_other_window()
        engine.log("Raised the other window: %s" % raised)
        QtWidgets.QMessageBox.information(
            None, "SubFlow 4", tr("already_open_raised") if raised else tr("already_open_manual"))
        return 0
    theme.apply(app, bool(settings.get("dark")), settings.get("font_scale", 100))
    window = MainWindow(engine, settings)
    window.apply_direction()
    window.show()
    if handed:
        # نسخة أولى اتبدأت من كليك يمين: الملف بيتضاف ويبدأ من غير خطوة زيادة
        window.open_paths(handed)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
