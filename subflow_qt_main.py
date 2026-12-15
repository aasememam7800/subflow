# -*- coding: utf-8 -*-
"""SubFlow 4.x (واجهة PySide6). تشغيل: python subflow_qt_main.py"""
import sys
import traceback


def install_crash_hook(engine):
    """أي استثناء غير متوقع: لوج، وحزمة تقرير جنب اللوج، ورسالة بمسارها.

    من غير ده، الانهيار عند المستخدم بيسيب سطر واحد في اللوج ومفيش حاجة نبعت.
    """
    def hook(kind, value, trace):
        text = "".join(traceback.format_exception(kind, value, trace))
        try:
            engine.log("Uncaught:\n" + text)
        except BaseException:
            pass
        path = ""
        try:
            import report
            path = report.write_crash(text)
            engine.log("Crash report written: " + path)
        except BaseException:
            try:
                engine.log_exception("writing the crash report failed")
            except BaseException:
                pass
        try:
            show_crash_dialog(path, str(value))
        except BaseException:
            try:
                engine.log_exception("the crash dialog failed")
            except BaseException:
                pass

    sys.excepthook = hook


def show_crash_dialog(path, summary=""):
    """رسالة صغيرة فيها مسار الحزمة وزرار نسخ. بترجع على طول لو مفيش واجهة."""
    from PySide6 import QtWidgets
    from subflow_qt.strings import tr
    if QtWidgets.QApplication.instance() is None:
        return
    box = QtWidgets.QMessageBox()
    box.setIcon(QtWidgets.QMessageBox.Critical)
    box.setWindowTitle("SubFlow 4")
    box.setText(tr("crash_body") % (path or "?"))
    if summary:
        box.setInformativeText(summary[:400])
    copy = box.addButton(tr("crash_copy"), QtWidgets.QMessageBox.ActionRole)
    box.addButton(QtWidgets.QMessageBox.Close)
    box.exec()
    if box.clickedButton() is copy and path:
        QtWidgets.QApplication.clipboard().setText(path)


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    import engine
    import i18n
    if getattr(sys, "frozen", False):
        engine.run_cli_mode(sys.argv)      # لو اتطلب وضع أداة بيخرج هنا، وإلا بيكمّل عادي
    from PySide6 import QtWidgets
    from subflow_qt import theme
    from subflow_qt.window import MainWindow

    engine.start_log()
    from subflow_qt import UI_NAME, UI_VERSION
    engine.log("%s %s starting on engine %s" % (UI_NAME, UI_VERSION, engine.APP_VERSION))
    install_crash_hook(engine)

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
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
