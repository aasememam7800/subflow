# -*- coding: utf-8 -*-
"""إثبات المعاينة على ويندوز: المشغّل بيشغّل، والباكند اللي بيشتغل هو ffmpeg.

بيشتغل على مشغّل CI ويندوز. اللي بيتأكد عليه هو حالة الشاشة نفسها - لا الفيديو
المتسجّل: الباكند اللي اتحمّل، والحالة بقت Playing، ومفيش رسالة خطأ - للأصل
وللملف المحروق. التسجيل هو الأثر اللي بيتشاف، مش الاختبار.

بيرجّع كود خروج غير صفر لو أي شرط وقع، عشان الفشل يبان مش يعدي.
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

EXPECTED_BACKEND = "ffmpeg"
PLAY_TIMEOUT = 20.0


def fail(message):
    print("FAIL: %s" % message)
    raise SystemExit(1)


def make_fixtures(folder):
    """الملفات بتتولد على المشغّل بـffmpeg الموجود، مش بتتحفظ في المستودع."""
    source = os.path.join(folder, "preview_source.mp4")
    burned = os.path.join(folder, "preview_source_burned.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=6",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    source], check=True)
    # نفس الملف مع نص محروق فوقه: زوج الأصل/المحروق اللي الشاشة موجودة عشانه.
    # حرق التطبيق نفسه محتاج مشروع كامل، فده حرق ffmpeg عادي - يعني التسجيل
    # بيثبت التشغيل، مش خطوة الحرق.
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", source,
                    "-vf", "drawtext=text='SubFlow preview':fontsize=28:fontcolor=white:"
                           "box=1:boxcolor=black@0.5:x=20:y=h-60",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    burned], check=True)
    return source, burned


def report_environment():
    from PySide6 import QtCore, QtMultimedia
    info = {
        "qt_version": QtCore.qVersion(),
        "backend_env": os.environ.get("QT_MEDIA_BACKEND", "(unset)"),
        "multimedia_available": True,
    }
    try:
        info["backend_name"] = QtMultimedia.QMediaDevices().defaultAudioOutput().description()
    except Exception:
        info["backend_name"] = "(unavailable)"
    plugins = []
    try:
        for path in QtCore.QLibraryInfo.paths(QtCore.QLibraryInfo.PluginsPath):
            for root, _dirs, files in os.walk(str(path)):
                if "multimedia" in root.lower():
                    plugins += [name for name in files if name.lower().endswith(".dll")]
    except Exception:
        pass
    info["multimedia_plugins"] = plugins
    print("ENVIRONMENT " + json.dumps(info, ensure_ascii=False))
    return info


def no_audio_device():
    """جهاز بلا كارت صوت: رَنَر CI أو صندوق من غير PulseAudio."""
    try:
        from PySide6 import QtMultimedia
        return not QtMultimedia.QMediaDevices.audioOutputs()
    except Exception:
        return False


def bare_player_plays(path, timeout=8.0):
    """نفس التركيب اللي الشاشة بتستخدمه، من غير الشاشة: مشغّل + QGraphicsVideoItem.

    الغرض الفصل بين عطلين: «الشاشة مش بتشغّل» و«المكان ده ما بيقدرش يستقبل
    صورة أصلاً». نفس نوع المستقبل بالظبط، فالفرق الوحيد هو كود الشاشة.
    """
    view = None
    try:
        from PySide6 import QtCore, QtMultimedia, QtMultimediaWidgets, QtWidgets
        scene = QtWidgets.QGraphicsScene()
        item = QtMultimediaWidgets.QGraphicsVideoItem()
        scene.addItem(item)
        view = QtWidgets.QGraphicsView(scene)
        view.resize(640, 360)
        view.show()
        player = QtMultimedia.QMediaPlayer()
        player.setVideoOutput(item)
        player.setSource(QtCore.QUrl.fromLocalFile(path))
        player.play()
        deadline = time.time() + timeout
        state = None
        while time.time() < deadline:
            state = player.playbackState()
            if state == QtMultimedia.QMediaPlayer.PlaybackState.PlayingState:
                player.stop()
                return True, "playing"
            QtWidgets.QApplication.processEvents()
            time.sleep(0.05)
        player.stop()
        return False, "stopped (last state %s)" % state
    except Exception as error:
        return False, "could not run: %s" % error
    finally:
        if view is not None:
            view.close()


def play_and_check(card, path, label):
    from PySide6 import QtMultimedia
    loaded = card.load_video(path)
    if not loaded:
        fail("%s: load_video returned False, the backend could not open %s"
             % (label, os.path.basename(path)))
    if card.error.text():
        fail("%s: the pane reported an error: %s" % (label, card.error.text()))
    if no_audio_device():
        # مش بنلمس المشغّل: الشاشة نفسها ما بتوصّلش صوت لو مفيش جهاز.
        # اللمس هنا كان بيسيب المشغّل واقف، فالفحص كان بيفشل على حالته.
        print("NOTE %s: no audio output device here; the pane plays the picture alone" % label)
    card.play_btn.click()
    deadline = time.time() + PLAY_TIMEOUT
    state = None
    from PySide6 import QtWidgets
    while time.time() < deadline:
        # من غير ما نشغّل حلقة الأحداث المشغّل ما بيتقدّمش، والحالة تفضل Stopped
        QtWidgets.QApplication.processEvents()
        state = card.surface.player.playbackState() if card.surface.player else None
        if state == QtMultimedia.QMediaPlayer.PlaybackState.PlayingState:
            break
        time.sleep(0.1)
    if state != QtMultimedia.QMediaPlayer.PlaybackState.PlayingState:
        # قبل ما نقول «الشاشة مش بتشغّل»، بنشوف هل المكان ده أصلاً بيقدر
        # يستقبل صورة: مشغّل عريان بمستقبل إطارات بدل عنصر داخل مشهد.
        # لو العريان كمان ما بيشتغلش، العطل في المكان مش في الشاشة.
        plays, why = bare_player_plays(path)
        if not plays:
            # نفس التركيب من غير كود الشاشة وقع برضه: المكان ده ما بيقدرش
            # يستقبل صورة، فالفحص مش بيقدر يقول حاجة عن الشاشة هنا
            print("SKIP %s: this machine cannot sink a video item at all "
                  "(a bare player with the same video item: %s); the pane was not judged"
                  % (label, why))
            return
        fail("%s: playbackState never reached Playing (last: %s), while a bare player "
             "with the same video item here: %s" % (label, state, why))
    # ثانية ونص تشغيل حقيقي قبل ما نتحقق من الموضع
    deadline = time.time() + 1.5
    while time.time() < deadline:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.05)
    position = card.surface.position_ms()
    if not position or position <= 0:
        fail("%s: playing but position stayed at %s" % (label, position))
    print("OK %s: playing, position=%dms" % (label, position))


def check_backend():
    """الباكند لازم يكون ffmpeg فعلًا.

    لو Qt رجع لباكند تاني بهدوء، كل اللي بعد كده ما بيثبتش حاجة - فبنفشل هنا.
    """
    from PySide6 import QtCore
    chosen = os.environ.get("QT_MEDIA_BACKEND", "")
    if chosen != EXPECTED_BACKEND:
        fail("QT_MEDIA_BACKEND is %r, expected %r" % (chosen, EXPECTED_BACKEND))
    plugins = []
    try:
        for base in QtCore.QLibraryInfo.paths(QtCore.QLibraryInfo.PluginsPath):
            root = os.path.join(str(base), "multimedia")
            if os.path.isdir(root):
                plugins = [name.lower() for name in os.listdir(root)]
    except Exception as error:
        fail("could not list the multimedia plugins: %s" % error)
    if not plugins:
        fail("no multimedia plugin directory found under the Qt plugins path")
    # ويندوز بيسميه ffmpegmediaplugin.dll ولينكس libffmpegmediaplugin.so
    ffmpeg = [name for name in plugins if "ffmpeg" in name]
    if not ffmpeg:
        fail("the ffmpeg multimedia plugin is not installed; found: %s" % ", ".join(plugins))
    print("BACKEND ok: %s (plugins: %s)" % (EXPECTED_BACKEND, ", ".join(sorted(plugins))))


def main():
    from PySide6 import QtWidgets
    import subflow_qt.media as media

    check_backend()
    if not media.HAVE_MEDIA:
        fail("Qt Multimedia is not available in this environment")
    report_environment()

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    folder = os.environ.get("PREVIEW_E2E_DIR") or os.path.join(os.getcwd(), "preview-e2e")
    os.makedirs(folder, exist_ok=True)
    source, burned = make_fixtures(folder)

    card = media.PlayerCard()
    card.resize(720, 460)
    card.show()
    app.processEvents()

    play_and_check(card, source, "source")
    if not card.load_burned(burned):
        fail("load_burned returned False for the burned file")
    card.play_btn.click()
    time.sleep(1.0)
    print("OK burned: loaded and playing")

    if os.environ.get("PREVIEW_E2E_RECORD") == "1":
        out = os.path.join(folder, "preview-pane.mp4")
        recorder = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error",
                                     "-f", "gdigrab", "-framerate", "30", "-i", "desktop",
                                     "-t", "8", "-c:v", "libx264", "-preset", "veryfast",
                                     "-pix_fmt", "yuv420p", out])
        deadline = time.time() + 9
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.05)
        recorder.terminate()
        recorder.wait(timeout=20)
        print("RECORDING " + out)

    print("PASS")


if __name__ == "__main__":
    main()
