# -*- coding: utf-8 -*-
"""دخان النافذة على ويندوز: قفل الشخص مقابل تنظيف الاختبار، والمتوقع مقابل الملحوظ.

بيتبني على نافذة MainWindow حقيقية على QPA حقيقي، والانشغال من شغل حقيقي مع
محرك وهمي (FakeEngine) — مفيش موديلات ومفيش تفريغ. سؤال الإغلاق نفسه مستبدل
بمسجّل، فالـmodal الحقيقي ما بيتفتحش في أي مسار هنا، واللوج بيقول كده صريح.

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


class Recorder(object):
    """بديل ask_quit: بيعدّ السؤال ويرد باللي إحنا عايزينه، من غير أي modal."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.answer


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
    say("modal_question_displayed", "no - ask_quit is replaced by a recorder on every path")

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    theme.apply(app, True, 100)

    class SpontaneousClose(QtGui.QCloseEvent):
        """قفل بيقول إنه جاي من نظام النوافذ، زي ما بيحصل لما شخص يدوس X.

        الحدث نفسه متولّد هنا ومتبعوت بـsendEvent، مش متولّد من نظام النوافذ؛
        اللي بيتقاس هو نفس المسار اللي الحدث الحقيقي بيمشي فيه.
        """
        def spontaneous(self):
            return True

    def busy_window(label):
        engine = FakeEngine({"a.mp4": "slow"})
        window = MainWindow(engine, engine.load_settings())
        window.resize(1024, 720)
        window.show()
        app.processEvents()
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        running = wait_until(app, lambda: window.batch.files[0].state == "running", timeout=20)
        say("%s_busy_reached" % label, running)
        say("%s_is_busy" % label, window.is_busy())
        say("%s_thread_running" % label,
            bool(window.thread and window.thread.isRunning()))
        say("%s_standing_down_before" % label, getattr(window, "_standing_down", "(absent)"))
        return window

    # ---------- 1) قفل الشخص، والجواب «لأ» ----------
    window = busy_window("user_no")
    recorder = Recorder(False)
    window.ask_quit = recorder
    event = SpontaneousClose()
    say("user_no_event_spontaneous", event.spontaneous())
    QtWidgets.QApplication.sendEvent(window, event)
    app.processEvents()
    say("user_no_expected_asked_times", 1)
    say("user_no_asked_times", recorder.calls)
    say("user_no_expected_window_visible", True)
    say("user_no_window_visible", window.isVisible())
    say("user_no_expected_still_busy", True)
    say("user_no_still_busy", window.is_busy())
    say("user_no_event_accepted", event.isAccepted())

    # ---------- 2) قفل الشخص، والجواب «أيوه» ----------
    window = busy_window("user_yes")
    recorder = Recorder(True)
    window.ask_quit = recorder
    event = SpontaneousClose()
    QtWidgets.QApplication.sendEvent(window, event)
    app.processEvents()
    say("user_yes_expected_asked_times", 1)
    say("user_yes_asked_times", recorder.calls)
    stopped = wait_until(app, lambda: not window.is_busy(), timeout=20)
    say("user_yes_expected_busy_ends", True)
    say("user_yes_busy_ended", stopped)
    say("user_yes_window_visible", window.isVisible())
    say("user_yes_thread_stopped", not (window.thread and window.thread.isRunning()))
    say("user_yes_standing_down_after", getattr(window, "_standing_down", "(absent)"))

    # ---------- 3) تنظيف الاختبار على نافذة شغالة ----------
    window = busy_window("teardown")
    recorder = Recorder(True)
    window.ask_quit = recorder
    try:
        from qt_teardown import destroy
    except Exception as error:  # noqa: BLE001
        say("teardown_helper_available", False)
        say("teardown_helper_error", repr(error))
        destroy = None
    if destroy is not None:
        say("teardown_helper_available", True)
        destroy(window)
        app.processEvents()
        say("teardown_expected_asked_times_on_this_tree",
            "0 on the head with the eighth commit, at least 1 before it")
        say("teardown_asked_times", recorder.calls)
        alive = shiboken6.isValid(window)
        say("teardown_window_still_alive", alive)
        if alive:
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
