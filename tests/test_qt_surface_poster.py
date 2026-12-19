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

    def test_a_loaded_file_shows_its_first_frame_before_play(self):
        from subflow_qt import media
        card = media.PlayerCard()
        card.resize(440, 300)
        card.show()
        self.addCleanup(card.deleteLater)
        self.assertTrue(card.load_video(self._clip()))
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
