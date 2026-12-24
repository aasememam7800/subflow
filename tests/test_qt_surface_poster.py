# -*- coding: utf-8 -*-
"""ملف اتفتح: السطح بيعرض كادر، مش مربع أسود لحد ما المستخدم يشغّل.

Qt مابيرسمش أي إطار على QGraphicsVideoItem قبل ما المشغّل يشتغل، فالملف
اللي اتفتح كان بيسيب السطح فاضي على 0:00:00 — وده اللي في تسجيل عاصم:
الزمن معروف (0:21:18)، والشارة وأزرار التشغيل مكانهم، والصورة مش موجودة.
المستخدم ما بيعرفش من الشاشة إذا كان الملف اتفتح أصلًا.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402
from qt_teardown import destroy  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False


def bright_share(widget):
    """نسبة البكسلات الفاتحة: خلفية السطح تصميمها غامق، والصورة فيها فاتح."""
    image = widget.grab().toImage()
    bright = samples = 0
    for x in range(0, image.width(), 7):
        for y in range(0, image.height(), 7):
            colour = image.pixelColor(x, y)
            samples += 1
            if max(colour.red(), colour.green(), colour.blue()) > 90:
                bright += 1
    return (bright / float(samples)) if samples else 0.0


def dominant_colour(widget):
    """اللون اللي بيغطي أكتر بكسلات على السطح: القياس اللي بنضبط عليه السماحية."""
    image = widget.grab().toImage()
    counts = {}
    for x in range(0, image.width(), 5):
        for y in range(0, image.height(), 5):
            name = image.pixelColor(x, y).name()
            counts[name] = counts.get(name, 0) + 1
    if not counts:
        return "none"
    return sorted(counts.items(), key=lambda item: -item[1])[0][0]


def colour_share(widget, rgb, tolerance=12):
    """نسبة بكسلات قريبة من لون معيّن: بيفرّق بين كادر المقطع وكادر تاني."""
    image = widget.grab().toImage()
    want_r, want_g, want_b = rgb
    close = samples = 0
    for x in range(0, image.width(), 5):
        for y in range(0, image.height(), 5):
            colour = image.pixelColor(x, y)
            samples += 1
            if (abs(colour.red() - want_r) <= tolerance
                    and abs(colour.green() - want_g) <= tolerance
                    and abs(colour.blue() - want_b) <= tolerance):
                close += 1
    return (close / float(samples)) if samples else 0.0


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SurfacePosterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()

    def _clip(self):
        from subflow_qt import media
        if not media.HAVE_MEDIA:
            self.skipTest("no media backend here, so no frame can be produced")
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed, so a clip cannot be made")
        folder = tempfile.mkdtemp()
        clip = os.path.join(folder, "clip.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", "testsrc=size=320x180:rate=10:duration=2",
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                        clip], check=True)
        return clip

    # كادر أول بلون مش موجود في أي ستايل: ماجنتا مشبعة. لو السطح عرض
    # خلفية الثيم أو كادر أبيض أو أسود، الرقم ده بيسقط.
    FIRST_FRAME_RGB = (255, 0, 255)

    def _magenta_clip(self):
        """مقطع أول كادره ماجنتا ثابت، مش أي كادر لامع."""
        from subflow_qt import media
        if not media.HAVE_MEDIA:
            self.skipTest("no media backend here, so no frame can be produced")
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg is not installed, so a clip cannot be made")
        folder = tempfile.mkdtemp()
        clip = os.path.join(folder, "magenta.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", "color=c=0xFF00FF:size=320x180:rate=10:duration=2",
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                        clip], check=True)
        return clip

    def test_the_surface_shows_the_clip_s_own_first_frame_and_stays_at_the_start(self):
        """الكادر اللي على السطح هو كادر المقطع نفسه، والمشغّل لسه على البداية.

        الاختبار التاني بيتأكد إن السطح مش فاضي. ده بيسأل سؤال أقرب للسطح:
        الكادر اللي وصل هو كادر المقطع (ماجنتاه) ولا أي حاجة تانية مرسومة،
        والمشغّل ما اتحركش لوحده - لا في اللحظة اللي بنقيس فيها ولا بعد شوية.
        """
        from subflow_qt import media
        card = media.PlayerCard()
        card.resize(440, 300)
        card.show()
        self.addCleanup(destroy, card)
        self.assertTrue(card.load_video(self._magenta_clip(), autoplay=False))
        share = 0.0
        for _ in range(100):
            self.app.processEvents()
            time.sleep(0.05)
            share = colour_share(card.surface, self.FIRST_FRAME_RGB, tolerance=12)
            if share > 0.1:
                break
        # اللون السايد على السطح بيتطبع دايمًا، مش بس لما الاختبار يسقط:
        # منه بنعرف إزاي x264320 بيرجّع الماجنتا بعد الترميز، وبالتالي إيه
        # أضيق سماحية آمنة بدل ٧٠ اللي ممكن لون تاني قريب منها يعدّيها.
        print("surface dominant colour: %s, position_ms: %d"
              % (dominant_colour(card.surface), card.surface.position_ms()))
        self.assertGreater(
            share, 0.1,
            "the surface does not show the clip's own first frame (%.1f%% of it is magenta): "
            "either nothing arrived or something else is painted there" % (share * 100))
        self.assertFalse(card.playing, "showing the first frame started playback")
        self.assertLessEqual(
            card.surface.position_ms(), 100,
            "the clip is not at the start (%d ms), so the surface may be showing a later "
            "frame rather than the first one" % card.surface.position_ms())
        # ومش بس في اللحظة دي: مشغّل بيبدأ بعد جزء من الثانية كان هيعدي قياس واحد
        for _ in range(10):
            self.app.processEvents()
            time.sleep(0.05)
        self.assertLessEqual(
            card.surface.position_ms(), 300,
            "the clip moved off the start on its own (%d ms) while nothing was playing"
            % card.surface.position_ms())

    def test_a_loaded_file_shows_its_first_frame_before_play(self):
        from subflow_qt import media
        card = media.PlayerCard()
        card.resize(440, 300)
        card.show()
        self.addCleanup(destroy, card)
        self.assertTrue(card.load_video(self._clip(), autoplay=False))
        # الكادر بييجي بعد التشغيل/الإيقاف، فبنستنى الإطار مش اللحظة
        share = 0.0
        for _ in range(100):
            self.app.processEvents()
            time.sleep(0.05)
            share = bright_share(card.surface)
            if share > 0.1:
                break
        self.assertGreater(share, 0.1,
                           "the surface shows only its dark background (%.1f%% bright): "
                           "no frame arrived before play" % (share * 100))
        self.assertFalse(card.playing, "showing the first frame started playback")


if __name__ == "__main__":
    unittest.main()
