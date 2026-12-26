# -*- coding: utf-8 -*-
"""Sardoon 4.x (واجهة PySide6). تشغيل: python subflow_qt_main.py"""
import brand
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
    engine.log("%s %s starting on engine %s" % (UI_NAME, UI_VERSION, engine.ENGINE_VERSION))
    # argv كل إقلاع: من غيره ما ينفعش نعرف إن ملف كليك يمين وصل، ولا أنه ضاع
    engine.log("Launch: argv " + engine.describe_argv(sys.argv[1:]))
    sys.excepthook = lambda *args: engine.log("Uncaught:\n" + "".join(traceback.format_exception(*args)))

    # ملف جاي من قايمة كليك يمين: النسخة اللي ماسكة الجلسة بتاخده، والنسخة دي
    # بتقفل من غير نافذة. الفحص قبل Qt عشان ما ندفعش تمن نافذة مش هتظهر.
    handed = explorer_menu.paths_from_argv(sys.argv[1:])
    if handed and engine.open_in_running_copy(handed):
        return 0

    # مجلد البيانات بيحمل اسم المنتج؛ الاسم القديم بيتنقل مرة واحدة قبل
    # ما أي حاجة تقرا منه، والحركة آمنة للقطع (شوف move_legacy_data_folder).
    try:
        moved = engine.move_legacy_data_folder(log=engine.log)
        if moved:
            engine.log("data folder: " + moved)
    except Exception:
        engine.log_exception("the data folder move could not run")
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
    # الثيم قبل أي نافذة، مش بعد ما نتأكد إننا صاحبين الجلسة: في نسخة تانية
    # مفتوحة بنطلّع رسالة هنا، والرسالة اللي بتطلع قبل الثيم بتبان مستطيل أبيض
    # على برنامج غامق. الثيم على QApplication كله، فمش محتاج نافذة.
    theme.apply(app, bool(settings.get("dark")), settings.get("font_scale", 100))
    # النبض: الشاهد بيدوّر على غيابه. الخيط الرئيسي بينبّض كل ثانية، وأول ما
    # يقف، الشاهد بيكتب اسم الدالة اللي وقف فيها بدل ما نسيبها تخمين.
    try:
        from PySide6 import QtCore as _QtCore
        heartbeat = _QtCore.QTimer(app)
        heartbeat.timeout.connect(engine.beat)
        heartbeat.start(1000)
    except Exception:
        engine.log_exception("heartbeat timer could not start")
    if not engine.claim_session():
        # نسخة تانية ماسكة الجلسة: بنجيب نافذتها لو نقدر، ونقول للمستخدم بوضوح،
        # وبعدين نقفل من غير ما نلمس النسخة التانية ولا إعداداتها.
        engine.log(brand.say("Another {product} window is open - leaving this copy"))
        from subflow_qt.strings import tr
        # النافذة مش بتبان أول ما العملية التانية تبدأ، فالرفع بيستنى لحد ما تظهر
        raised = engine.raise_other_window()
        engine.log("Raised the other window: %s" % raised)
        if handed and engine.open_in_running_copy(handed, wait=0):
            # النافذة قدام المستخدم والملفات وصلت طابورها: مفيش رسالة تزيد
            engine.log("Launch: handed the file(s) over after raising the window")
            return 0
        if raised and not handed:
            # المستخدم طلب البرنامج، والنافذة بقت قدامه: ده كل اللي كان عايزه
            return 0
        message = (tr("already_open_file_lost") % len(handed)) if raised \
            else tr("already_open_manual")
        QtWidgets.QMessageBox.information(None, brand.say("{product} 4"), message)
        return 0
    updates_enabled = sys.platform == "win32" and getattr(sys, "frozen", False)
    if updates_enabled:
        # A broken or blocked updater module must not stop the app. Everything
        # else works without it, and the check is optional in the first place.
        try:
            from subflow_qt.updater import UpdateNotice, hold_install_mutex
        except Exception:
            engine.log_exception("Updater unavailable - continuing without update checks")
            updates_enabled = False
    if updates_enabled:
        try:
            hold_install_mutex()
        except OSError:
            engine.log_exception("Could not create installer safety mutex")
            updates_enabled = False
    window = MainWindow(engine, settings)
    window.apply_direction()
    window.show()
    if handed:
        # نسخة أولى اتبدأت من كليك يمين: الملف بيتضاف ويبدأ من غير خطوة زيادة
        window.open_paths(handed)
    if updates_enabled:
        from pathlib import Path
        # A private location under the existing app data tree keeps downloads
        # out of the install directory and normally on a volume with MOTW.
        download_dir = Path(engine.logs_dir()).parent / "updates"
        # attach_update_notice puts the visible "check now" entry in the app
        # menu at the same moment the updater exists, so the entry and the
        # thing it drives cannot drift apart.
        window.attach_update_notice(UpdateNotice(window, engine.APP_VERSION, download_dir,
                                                 engine.log, settings))
    # الشاهد بيبدأ هنا بس، بعد كل مسار بيرجع بدري: جلسة بتشوف «on» من غير
    # نبض بتقرأ كأن فيه تغطية مش موجودة
    engine.watch("Qt beat timer")
    # الجلسة اللي قبل دي قفلت وهي بتقول؟ العملية مش بتشهد على موتها، اللي بعدها بيشهد
    try:
        from subflow_qt import closelog as _closelog
        import events as _events
        _closelog.report_previous(os.path.dirname(str(_events.session_dir() or "")),
                                  os.path.basename(str(_events.session_dir() or "")))
    except Exception:
        engine.log_exception("reading the previous session failed")
    code = app.exec()
    # بعد ما الحلقة خلصت فعلًا: النافذة كانت ظاهرة ولا لأ، والعملية عايشة ولا لأ،
    # وبعد كام مللي من الجواب
    try:
        from subflow_qt import closelog
        closelog.state_after_loop(code)
    except Exception:
        engine.log_exception("recording the close state failed")
    engine.end_session(code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
