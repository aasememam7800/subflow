# -*- coding: utf-8 -*-
"""دخان النافذة على ويندوز: بنشوف الـmodal اللي بيظهر فعلًا، مش بنستبدله بمسجّل.

الطريقة: الـmodal بيدخل event loop متداخل، فالتايمرات اللي بتتجدول قبل ما يتفتح
بتشتغل جواه. فبنحجز التسلسل كله قبل أي حاجة: القفل عند 0، والفحص عند 600ms،
والإنهاء عند 1500ms. الفحص بيقرا QApplication.activeModalWidget() ويسجّل
الكائن والظهور والعنوان والأزرار، وبعدين يرد.

كل سيناريو على نافذة جديدة، وكل صف بيقول المتوقع والملحوظ جنب بعض.
السكربت ده مش جزء من كود المنتج ومش بيتنفّذ في أي مسار للمستخدم.
"""
import faulthandler
import os
import sys
import threading
import time

BLOCK = os.environ.get("BLOCK") or "current"
APP = os.environ.get("APP_DIR") or os.getcwd()
for _p in (APP, os.path.join(APP, "tests"), os.path.join(APP, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WATCHDOG_SECONDS = int(os.environ.get("PROBE_WATCHDOG_SECONDS") or "120")


def arm_watchdog():
    def kill():
        print("WATCHDOG: %ds elapsed, dumping every thread" % WATCHDOG_SECONDS, flush=True)
        try:
            faulthandler.dump_traceback(file=sys.stdout, all_threads=True)
        finally:
            os._exit(1)
    timer = threading.Timer(WATCHDOG_SECONDS, kill)
    timer.daemon = True
    timer.start()
    return timer


def say(name, value):
    print("[%s] %s = %s" % (BLOCK, name, value), flush=True)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass
    timer = arm_watchdog()

    from PySide6 import QtCore, QtGui, QtWidgets
    import shiboken6
    import i18n
    from subflow_qt import theme
    from subflow_qt.window import MainWindow
    from test_qt import FakeEngine, make_video, wait_until

    print("========== CLOSE SMOKE BLOCK %s ==========" % BLOCK, flush=True)
    say("block_label", BLOCK)
    say("measured_commit", os.environ.get("MEASURED_COMMIT", "(unset)"))
    say("measured_tree", os.environ.get("MEASURED_TREE", "(unset)"))
    say("qt_platform", os.environ.get("QT_QPA_PLATFORM", "(unset)"))

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    theme.apply(app, True, 100)

    class SpontaneousClose(QtGui.QCloseEvent):
        """قفل بيقول إنه جاي من نظام النوافذ، زي ما بيحصل لما شخص يدوس X.

        الحدث متولّد هنا ومتبعوت بـsendEvent، مش متولّد من نظام النوافذ؛ اللي
        بيتقاس هو المسار اللي الحدث الحقيقي بيمشي فيه.
        """
        def spontaneous(self):
            return True

    def make_busy(label, quitting=False):
        engine = FakeEngine({"a.mp4": "slow"})
        window = MainWindow(engine, engine.load_settings())
        window.resize(1024, 720)
        window.show()
        app.processEvents()
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        running = wait_until(app, lambda: window.batch.files[0].state == "running", timeout=25)
        say("%s_busy_reached" % label, running)
        say("%s_is_busy" % label, window.is_busy())
        say("%s_thread_running" % label, bool(window.thread and window.thread.isRunning()))
        tray = getattr(window, "tray", None)
        say("%s_tray_visible" % label, bool(tray is not None and tray.isVisible()))
        if quitting:
            window._quitting = True
            say("%s_quitting_set" % label, True)
        return window

    def observe_modal():
        modal = QtWidgets.QApplication.activeModalWidget()
        if modal is None:
            return {"exists": False}
        info = {"exists": True,
                "class": modal.metaObject().className(),
                "visible": modal.isVisible(),
                "title": modal.windowTitle()}
        if isinstance(modal, QtWidgets.QMessageBox):
            info["text"] = modal.text()
            info["buttons"] = [button.text() for button in modal.buttons()]
        return info

    def answer_modal(modal, answer):
        if not isinstance(modal, QtWidgets.QMessageBox) or answer is None:
            return "no answer given"
        target = modal.button(QtWidgets.QMessageBox.Yes if answer else QtWidgets.QMessageBox.No)
        if target is None:
            return "the button was not found"
        target.click()
        return "clicked %s" % ("Yes" if answer else "No")

    def run_scenario(label, action, answer, expected_modal, quitting=False, note=""):
        window = make_busy(label, quitting)
        state = {"modal": None, "answered": None, "done": False}

        def trigger():
            if action == "close":
                QtWidgets.QApplication.sendEvent(window, SpontaneousClose())
            elif action == "destroy":
                destroy(window)
            else:
                raise SystemExit("unknown action %r" % action)

        def do_inspect():
            info = observe_modal()
            state["modal"] = info
            if info.get("exists"):
                state["answered"] = answer_modal(QtWidgets.QApplication.activeModalWidget(),
                                                 answer)

        def do_finish():
            still = QtWidgets.QApplication.activeModalWidget()
            if still is not None:
                state["modal_still_open_at_finish"] = observe_modal()
                try:
                    still.reject()
                except Exception as error:  # noqa: BLE001
                    say("%s_reject_error" % label, repr(error))
            state["done"] = True

        QtCore.QTimer.singleShot(0, trigger)
        QtCore.QTimer.singleShot(600, do_inspect)
        QtCore.QTimer.singleShot(1500, do_finish)
        deadline = time.time() + 30
        while time.time() < deadline and not state["done"]:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.02)
        say("%s_note" % label, note)
        say("%s_expected_modal" % label, expected_modal)
        info = state["modal"] or {"exists": "not inspected"}
        say("%s_modal_exists" % label, info.get("exists"))
        say("%s_modal_class" % label, info.get("class"))
        say("%s_modal_visible" % label, info.get("visible"))
        say("%s_modal_title" % label, info.get("title"))
        say("%s_modal_text" % label, info.get("text"))
        say("%s_modal_buttons" % label, info.get("buttons"))
        say("%s_answer" % label, state["answered"])
        say("%s_finished_within_30s" % label, state["done"])
        return window

    try:
        from qt_teardown import destroy
        helper = True
    except Exception as error:  # noqa: BLE001
        helper = False
        destroy = None
        say("teardown_helper_error", repr(error))
    say("teardown_helper_available", helper)

    # ---------- 1) قفل الشخص زي ما هو: مسار شريط النظام ----------
    window = run_scenario(
        "user_close_as_is", "close", None,
        "either the tray branch hides it, or the quit question appears",
        note="no _quitting: this is what an X does while the tray icon is visible")
    say("user_close_as_is_window_visible", window.isVisible())
    say("user_close_as_is_still_busy", window.is_busy())

    # ---------- 2) مسار Quit، والجواب «لأ» ----------
    window = run_scenario(
        "user_close_no", "close", False,
        "a visible quit question, answered No; window stays and the run continues",
        quitting=True, note="_quitting set: the Quit menu and Ctrl+Q path")
    say("user_close_no_window_visible", window.isVisible())
    say("user_close_no_still_busy", window.is_busy())

    # ---------- 3) مسار Quit، والجواب «أيوه» ----------
    window = run_scenario(
        "user_close_yes", "close", True,
        "a visible quit question, answered Yes; window closes and workers stop",
        quitting=True, note="_quitting set")
    say("user_close_yes_window_visible", window.isVisible())
    say("user_close_yes_busy_ended",
        wait_until(app, lambda: not window.is_busy(), timeout=25))
    say("user_close_yes_thread_stopped",
        not (window.thread and window.thread.isRunning()))

    # ---------- 4) تنظيف الاختبار على نافذة شغالة ----------
    if helper:
        window = run_scenario(
            "teardown", "destroy", True,
            "no modal at all on the head with the eighth commit; a modal before it",
            note="the same teardown the test fixtures run")
        say("teardown_window_still_alive", shiboken6.isValid(window))
        if shiboken6.isValid(window):
            say("teardown_still_busy", window.is_busy())
            say("teardown_thread_stopped",
                not (window.thread and window.thread.isRunning()))
            say("teardown_standing_down_after", getattr(window, "_standing_down", "(absent)"))

    timer.cancel()
    print("CLOSE SMOKE %s PASS" % BLOCK, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        print("CLOSE SMOKE %s FAIL" % BLOCK, flush=True)
        traceback.print_exc()
        sys.exit(1)
