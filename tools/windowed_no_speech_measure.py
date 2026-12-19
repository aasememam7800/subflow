# -*- coding: utf-8 -*-
"""قياسات شاشة حقيقية على ويندوز: صف «مفيش كلام» على رأس، وعلى main كخط أساس.

بيتشاف من workflow بيتشغّل بالـpush على فرع الهارنس، وكل بلوك بياخد شجرته من
checkout مثبّت على commit معيّن. البلوكين بيتطبعوا بعلامة واضحة وبالـcommit
والشجرة بتاعتهم، عشان محدش يخلط واحد بالتاني.

كل رقم سطر لوحده بعلامة، عشان يتقتبس من اللوج من غير تفسير.
السكربت ده مش جزء من كود المنتج ومش بيتنفّذ في أي مسار للمستخدم.
"""
import faulthandler
import os
import sys
import threading

BLOCK = os.environ.get("BLOCK") or "current"
APP = os.environ.get("APP_DIR") or os.getcwd()
for _p in (APP, os.path.join(APP, "tests"), os.path.join(APP, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WATCHDOG_SECONDS = int(os.environ.get("PROBE_WATCHDOG_SECONDS") or "150")

# اسم عربي طويل من غير أي محارف تحكم: مفيش عزل ولا wrapping في المدخل نفسه
NAME_PLAIN = ("ملف-عربي-باسم-طويل-جدا-لقياس-مكان-الاسم-في-صف-الطابور-"
              "على-شاشة-ويندوز-حقيقية-دون-محارف-تحكم.mp4")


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
    import i18n
    import filestate
    from subflow_qt import bidi, theme
    from subflow_qt.strings import tr
    from subflow_qt.window import MainWindow
    from test_qt import FakeEngine, make_video, make_srt

    print("========== BLOCK %s ==========" % BLOCK, flush=True)
    say("block_label", BLOCK)
    say("measured_commit", os.environ.get("MEASURED_COMMIT", "(unset)"))
    say("measured_tree", os.environ.get("MEASURED_TREE", "(unset)"))
    say("app_dir", APP)
    say("qt_platform", os.environ.get("QT_QPA_PLATFORM", "(unset)"))

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    theme.apply(app, True, 100)

    screen = app.primaryScreen()
    say("screen_geometry", "%dx%d" % (screen.geometry().width(), screen.geometry().height()))
    say("screen_available", "%dx%d" % (screen.availableGeometry().width(),
                                       screen.availableGeometry().height()))
    say("device_pixel_ratio", screen.devicePixelRatio())

    engine = FakeEngine()
    window = MainWindow(engine, engine.load_settings())
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    say("window_requested", "1440x900")
    say("window_actual", "%dx%d" % (window.width(), window.height()))
    say("window_clamped", window.width() != 1440 or window.height() != 900)

    # ---------- الصف ----------
    window.batch.add([make_video(None, NAME_PLAIN)])
    entry = window.batch.files[0]
    no_speech = getattr(filestate, "NO_SPEECH", None)
    if no_speech is not None:
        entry.phase = no_speech
        entry.state = no_speech
    else:
        entry.phase = filestate.DONE
        entry.state = "done"
    say("state_used", entry.state)
    say("name_input_has_control_chars", any(0x2066 <= ord(c) <= 0x2069 for c in NAME_PLAIN))
    window.workspace.queue.refresh_summary()
    window.workspace.queue.rebuild()
    app.processEvents()
    row = window.workspace.queue.rows[0]
    chip = row.chip
    metrics = row.name.fontMetrics()

    say("row_width", row.width())
    say("row_height", row.height())
    say("chip_text", chip.text())
    say("chip_sizehint_width", chip.sizeHint().width())
    say("chip_width", chip.width())
    say("chip_sizehint_equals_width", chip.sizeHint().width() == chip.width())
    room = row.width() - 22 - (chip.sizeHint().width() + 12)
    say("name_room", room)

    full_bidi = bidi.filename(NAME_PLAIN)
    actual = row.name.text()
    expected_bidi = metrics.elidedText(full_bidi, QtCore.Qt.ElideMiddle, max(0, room))
    expected_plain = metrics.elidedText(NAME_PLAIN, QtCore.Qt.ElideMiddle, max(0, room))
    say("name_full_bidi", full_bidi)
    say("name_actual", actual)
    say("name_expected_at_room_bidi", expected_bidi)
    say("name_actual_equals_expected_bidi", actual == expected_bidi)
    say("name_expected_at_room_plain", expected_plain)
    say("name_actual_len", len(actual))
    say("name_expected_bidi_len", len(expected_bidi))
    say("name_expected_plain_len", len(expected_plain))
    say("name_actual_advance_px", metrics.horizontalAdvance(actual))
    say("name_expected_bidi_advance_px", metrics.horizontalAdvance(expected_bidi))
    say("name_label_width_px", row.name.width())
    say("name_room_px", room)
    say("name_actual_advance_exceeds_label_width",
        metrics.horizontalAdvance(actual) > row.name.width())
    say("name_actual_has_ellipsis", "\u2026" in actual)
    say("name_clipped_without_ellipsis",
        ("\u2026" not in actual) and metrics.horizontalAdvance(actual) > row.name.width())
    diff = -1
    for index, (left, right) in enumerate(zip(actual, expected_bidi)):
        if left != right:
            diff = index
            break
    say("name_first_differing_index_vs_expected_bidi", diff)
    say("name_prefix_matches_expected_bidi", actual[:max(0, diff)] == expected_bidi[:max(0, diff)])

    # هل النص المخزّن اتحسب على عرض تاني؟ إعادة نفس الدالة على العرض الحالي
    before_fit = row.name.text()
    row._fit_name()
    app.processEvents()
    say("name_after_explicit_fit", row.name.text())
    say("name_changed_by_explicit_fit", row.name.text() != before_fit)
    say("name_after_fit_equals_expected_bidi", row.name.text() == expected_bidi)

    # نفس التخصيص بالنص الطويل القديم، في نفس الصف
    chip.setText(tr("state_no_speech"))
    app.processEvents()
    long_hint = chip.sizeHint().width()
    say("chip_sizehint_width_long_text", long_hint)
    say("name_room_long_text", row.width() - 22 - (long_hint + 12))
    say("name_room_difference_short_minus_long", room - (row.width() - 22 - (long_hint + 12)))
    chip.setText(tr("state_no_speech") if BLOCK == "baseline" else tr("state_no_speech_short"))
    app.processEvents()

    # ---------- اللون ----------
    say("chip_stylesheet", chip.styleSheet().replace("\n", " "))
    image = chip.grab().toImage()
    say("chip_pixel_centre", QtGui.QColor(image.pixel(image.width() // 2,
                                                     image.height() // 2)).name())
    say("chip_pixel_edge_0px", QtGui.QColor(image.pixel(0, image.height() // 2)).name())
    counts = {}
    for y in range(image.height()):
        for x in range(image.width()):
            key = QtGui.QColor(image.pixel(x, y)).name()
            counts[key] = counts.get(key, 0) + 1
    for hexname, count in sorted(counts.items(), key=lambda kv: -kv[1])[:4]:
        say("chip_pixels_%s" % hexname, count)
    say("row_bar_width", row.bar.width())
    say("row_bar_stylesheet", row.bar.styleSheet().replace("\n", " "))
    bar_image = row.bar.grab().toImage()
    say("row_bar_pixel_centre", QtGui.QColor(bar_image.pixel(bar_image.width() // 2,
                                                            bar_image.height() // 2)).name())

    out_dir = os.environ.get("PROBE_OUT") or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    chip.grab().save(os.path.join(out_dir, "chip_%s.png" % BLOCK))
    row.grab().save(os.path.join(out_dir, "row_%s.png" % BLOCK))
    window.grab().save(os.path.join(out_dir, "window_%s.png" % BLOCK))
    say("images_saved", out_dir)

    # ---------- كارت «مختلف» والمفاتيح بعد الحفظ ----------
    engine2 = FakeEngine()
    window2 = MainWindow(engine2, engine2.load_settings())
    window2.resize(1440, 900)
    window2.show()
    app.processEvents()
    window2.add_paths([make_video(None, "english.mp4")])
    window2.batch.files[0].language = "en"
    window2.add_paths([make_video(None, "arabic.mp4")])
    app.processEvents()
    window2.batch.files[1].language = "ar"
    try:
        from subflow_qt import preflight as preflight_mod
        MIXED_SOURCE = getattr(preflight_mod, "MIXED_SOURCE", None)
    except Exception as error:          # noqa: BLE001
        say("preflight_import_error", repr(error))
        MIXED_SOURCE = None
    say("mixed_supported_on_this_tree", MIXED_SOURCE is not None)
    if MIXED_SOURCE is None:
        # main قبل #173 ما يعرفش العلامة دي أصلًا، فمفيش حاجة تتقاس هنا
        say("mixed_skipped_reason", "this tree has no MIXED_SOURCE marker")
        dialog = None
        card = None
    else:
        PreflightDialog = preflight_mod.PreflightDialog
        dialog = PreflightDialog(window2.batch, window2)
        dialog.startRequested.connect(lambda: window2.start_batch())
        dialog.show()
        app.processEvents()
        card = dialog.preset_card
        card.refresh_source()
        app.processEvents()
        say("mixed_current_data", card.src.currentData())
        say("mixed_expected_marker", MIXED_SOURCE)
        say("mixed_item_text", card.src.currentText())
        model = card.src.model()
        item = model.item(card.src.count() - 1) if hasattr(model, "item") else None
        say("mixed_item_enabled", item.isEnabled() if item is not None else "(no item)")
        say("mixed_start_button_enabled", dialog.start_btn.isEnabled())
        dialog.start_btn.click()
        app.processEvents()
        client = window2.settings.get("client_preset") or {}
        saved = (getattr(engine2, "saved", None) or [{}])[-1]
        saved_client = saved.get("client_preset") or {}
        say("after_save_settings_preset_src", window2.settings.get("preset_src"))
        say("after_save_settings_client_preset_src", client.get("src"))
        say("after_save_batch_preset_src", window2.batch.preset.src)
        say("after_save_saved_language", saved.get("language"))
        say("after_save_saved_preset_src", saved.get("preset_src"))
        say("after_save_saved_client_preset_src", saved_client.get("src"))
        say("after_save_any_key_is_marker",
            MIXED_SOURCE in (window2.settings.get("preset_src"), client.get("src"),
                             window2.batch.preset.src, saved.get("language"),
                             saved.get("preset_src"), saved_client.get("src")))


    # ---------- أصلًا في اللغة المطلوبة ----------
    say("already_block_attempted", True)
    window3 = MainWindow(FakeEngine(), engine.load_settings())
    window3.resize(1440, 900)
    window3.show()
    app.processEvents()
    video = make_video(None, "english.mp4")
    window3.add_paths([video])
    app.processEvents()
    entry3 = window3.batch.files[0]
    srt_path = make_srt(os.path.dirname(video), "english.srt", lines=3)
    entry3.plan(window3.settings, "transcribe_translate", True)
    info = {"auto": {"srt": srt_path, "lines": 3, "translated": "", "burned": "",
                     "notes": ["already"], "errors": [], "state": "done",
                     "already_in": "en"},
            "state": "done"}
    window3._on_file_done(video, srt_path, "", 3, info)
    app.processEvents()
    translate = entry3.pipeline.get("translate")
    say("already_translate_state", translate.state)
    say("already_translate_result", translate.result)
    say("already_entry_state", entry3.state)

    timer.cancel()
    print("BLOCK %s PASS" % BLOCK, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        print("BLOCK %s FAIL" % BLOCK, flush=True)
        traceback.print_exc()
        sys.exit(1)
