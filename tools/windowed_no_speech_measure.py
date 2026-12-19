# -*- coding: utf-8 -*-
"""قياسات شاشة حقيقية على ويندوز: صف «مفيش كلام» والشيب واسم الملف واللون.

بيتشاف من workflow بيتشغّل باليد، والـcheckout فيه مثبّت على الرأس المقصود
(34c5d88) مش على الفرع اللي شايل السكربت. كل رقم بيطبع كسطر لوحده بعلامة
واضحة، عشان يتقتبس من اللوج من غير تفسير.

السكربت ده مش جزء من كود المنتج ومش بيتنفّذ في أي مسار للمستخدم.
"""
import faulthandler
import os
import sys
import threading

APP = os.environ.get("APP_DIR") or os.getcwd()
for _p in (APP, os.path.join(APP, "tests"), os.path.join(APP, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WATCHDOG_SECONDS = int(os.environ.get("PROBE_WATCHDOG_SECONDS") or "120")


def arm_watchdog():
    """مفيش انتظار لقتل الـjob: بعد المدة دي بنطبع الـstacks ونخرج بفشل."""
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
    print("%s = %s" % (name, value), flush=True)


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

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    theme.apply(app, True, 100)

    say("commit_measured", os.environ.get("MEASURED_COMMIT", "(not exported)"))
    say("qt_platform", os.environ.get("QT_QPA_PLATFORM", "(unset)"))
    screen = app.primaryScreen()
    say("screen_geometry", "%dx%d" % (screen.geometry().width(), screen.geometry().height()))
    avail = screen.availableGeometry()
    say("screen_available", "%dx%d" % (avail.width(), avail.height()))
    say("device_pixel_ratio", screen.devicePixelRatio())

    # ---------- 1) صف «مفيش كلام» على شاشة حقيقية ----------
    engine = FakeEngine()
    window = MainWindow(engine, engine.load_settings())
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    say("window_requested", "1440x900")
    say("window_actual", "%dx%d" % (window.width(), window.height()))
    say("window_clamped", window.width() != 1440 or window.height() != 900)

    name = ("ملف-عربي-باسم-طويل-جدا-لقياس-مكان-الاسم-في-صف-الطابور-"
            "على-شاشة-ويندوز-حقيقية.mp4")
    say("entry_name_length", len(name))
    window.batch.add([make_video(None, name)])
    entry = window.batch.files[0]
    entry.phase = filestate.NO_SPEECH
    entry.state = filestate.NO_SPEECH
    window.workspace.queue.refresh_summary()
    window.workspace.queue.rebuild()
    app.processEvents()
    row = window.workspace.queue.rows[0]
    chip = row.chip

    say("row_width", row.width())
    say("row_height", row.height())
    say("chip_text_current", chip.text())
    say("chip_text_old_would_be", tr("state_no_speech"))
    say("chip_sizehint_width_current", chip.sizeHint().width())
    say("chip_width_current", chip.width())
    say("chip_sizehint_equals_width", chip.sizeHint().width() == chip.width())
    say("chip_height", chip.height())

    # نفس تخصيص queue.py:370 بالحرف: room = width - 22 - (chip.sizeHint + 12)
    room_current = row.width() - 22 - (chip.sizeHint().width() + 12)
    say("name_room_current", room_current)

    # نفس الحساب بالنص القديم (الجملة الكاملة) في نفس الشيب ونفس الصف
    chip.setText(tr("state_no_speech"))
    app.processEvents()
    old_hint = chip.sizeHint().width()
    say("chip_sizehint_width_old_text", old_hint)
    room_old = row.width() - 22 - (old_hint + 12)
    say("name_room_old_text", room_old)
    say("name_room_gained_by_short_text", room_current - room_old)
    chip.setText(tr("state_no_speech_short"))
    app.processEvents()

    full = bidi.filename(entry.name)
    rendered = row.name.text()
    say("name_full", full)
    say("name_rendered", rendered)
    say("name_elided", rendered != full)
    if rendered != full and "\u2026" in rendered:
        prefix, _, suffix = rendered.partition("\u2026")
        say("elision_prefix_is_a_prefix", full.startswith(prefix))
        say("elision_suffix_is_a_suffix", bool(suffix) and full.endswith(suffix))
        say("elision_is_middle", full.startswith(prefix) and bool(suffix) and full.endswith(suffix))
    say("name_elide_mode_recomputed",
        row.name.fontMetrics().elidedText(full, QtCore.Qt.ElideMiddle, max(0, room_current)))
    say("name_label_width", row.name.width())
    # هل النص المخزّن اتحسب على عرض أضيق من العرض النهائي؟ بنعيد نفس الدالة
    # على العرض الحالي ونشوف هل النص بيتغيّر.
    before_fit = row.name.text()
    row._fit_name()
    app.processEvents()
    say("name_after_explicit_fit", row.name.text())
    say("name_changed_by_explicit_fit", row.name.text() != before_fit)
    say("row_width_after_fit", row.width())

    # اللون: الستايل شيت زي ما هو، وبعده البكسلات المرسومة فعلًا
    say("chip_stylesheet", chip.styleSheet().replace("\n", " "))
    image = chip.grab().toImage()
    say("chip_grab_size", "%dx%d" % (image.width(), image.height()))
    centre = QtGui.QColor(image.pixel(image.width() // 2, image.height() // 2)).name()
    say("chip_pixel_centre", centre)
    say("chip_pixel_left_edge_1px", QtGui.QColor(image.pixel(1, image.height() // 2)).name())
    say("chip_pixel_left_edge_0px", QtGui.QColor(image.pixel(0, image.height() // 2)).name())
    counts = {}
    for y in range(image.height()):
        for x in range(image.width()):
            key = QtGui.QColor(image.pixel(x, y)).name()
            counts[key] = counts.get(key, 0) + 1
    for hexname, count in sorted(counts.items(), key=lambda kv: -kv[1])[:6]:
        say("chip_colour_count_%s" % hexname, count)
    say("chip_against_4d7f76", "#4d7f76" in counts)
    say("chip_against_6b7178", "#6b7178" in counts)
    say("chip_against_182b28", "#182b28" in counts)
    say("chip_against_20252a", "#20252a" in counts)

    out_dir = os.environ.get("PROBE_OUT") or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    chip.grab().save(os.path.join(out_dir, "chip.png"))
    row.grab().save(os.path.join(out_dir, "row.png"))
    window.grab().save(os.path.join(out_dir, "window.png"))
    say("images_saved", out_dir)

    # ---------- 1b) الحد والخلفية والنص: الحالتين جنب بعض ----------
    # الستايل بيتبني في _chip من نفس الtuple اللي STATE_COLORS شايلها،
    # فبنطبع التلاتة للحالتين ونقيس البكسلات المرسومة لكل واحدة.
    from subflow_qt.queue import STATE_COLORS, _chip
    from subflow_qt.state import WAITING as WAITING_STATE
    for label_state, key in (("no_speech", "no_speech"),
                             ("old_waiting_fallback", WAITING_STATE)):
        border, background, foreground = STATE_COLORS[key]
        say("colours_%s_border" % label_state, border)
        say("colours_%s_background" % label_state, background)
        say("colours_%s_text" % label_state, foreground)
        probe_chip = _chip("", key)
        probe_chip.resize(probe_chip.sizeHint())
        probe_chip.show()
        app.processEvents()
        say("stylesheet_%s" % label_state, probe_chip.styleSheet().replace("\n", " "))
        probe_image = probe_chip.grab().toImage()
        say("pixels_%s_centre" % label_state,
            QtGui.QColor(probe_image.pixel(probe_image.width() // 2,
                                           probe_image.height() // 2)).name())
        say("pixels_%s_edge_1px" % label_state,
            QtGui.QColor(probe_image.pixel(1, probe_image.height() // 2)).name())
        seen = {}
        for y in range(probe_image.height()):
            for x in range(probe_image.width()):
                key_hex = QtGui.QColor(probe_image.pixel(x, y)).name()
                seen[key_hex] = seen.get(key_hex, 0) + 1
        for hexname, count in sorted(seen.items(), key=lambda kv: -kv[1])[:5]:
            say("pixels_%s_count_%s" % (label_state, hexname), count)
        probe_chip.grab().save(os.path.join(out_dir, "chip_%s.png" % label_state))
        probe_chip.deleteLater()

    # ---------- 1c) شريط الصف الشمال، بياخد لون الحد ----------
    say("row_bar_width", row.bar.width())
    say("row_bar_height", row.bar.height())
    say("row_bar_stylesheet", row.bar.styleSheet().replace("\n", " "))
    bar_image = row.bar.grab().toImage()
    say("row_bar_pixel_centre",
        QtGui.QColor(bar_image.pixel(bar_image.width() // 2,
                                     bar_image.height() // 2)).name())
    row.bar.grab().save(os.path.join(out_dir, "bar.png"))

    # ---------- 2) كارت «مختلف»: موجود، ظاهر، ومقفول ----------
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
    from subflow_qt.preflight import MIXED_SOURCE, PreflightDialog
    dialog = PreflightDialog(window2.batch, window2)
    dialog.show()
    app.processEvents()
    card = dialog.preset_card
    card.refresh_source()
    app.processEvents()
    say("mixed_current_data", card.src.currentData())
    say("mixed_expected_marker", MIXED_SOURCE)
    say("mixed_item_count", card.src.count())
    say("mixed_item_text", card.src.currentText())
    model = card.src.model()
    item = model.item(card.src.count() - 1) if hasattr(model, "item") else None
    say("mixed_item_enabled", item.isEnabled() if item is not None else "(no item)")
    say("mixed_start_button_enabled", dialog.start_btn.isEnabled())
    dialog.start_btn.click()
    app.processEvents()
    say("mixed_preset_src_after_start", window2.batch.preset.src)
    say("mixed_settings_preset_src_after_start", window2.settings.get("preset_src"))
    saved = (getattr(engine2, "saved", None) or [{}])[-1]
    say("mixed_saved_language_after_start", saved.get("language"))
    say("mixed_saved_preset_src_after_start", saved.get("preset_src"))

    # ---------- 3) صف «أصلًا بالإنجليزي»: تم + السبب ----------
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
    print("PROBE PASS", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        print("PROBE FAIL", flush=True)
        traceback.print_exc()
        sys.exit(1)
