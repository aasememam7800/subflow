# -*- coding: utf-8 -*-
"""سطح الفيديو: الصورة بحجمها، والسطر بيمشي مع الوقت، والفشل بيتقال.

سراج شاف «سطح أحمر/فاضي، سطر لا يتبع الوقت، لا حرق حي على السطح». اللي هنا
بيقيس التلاتة: السطر اللي على السطح بيتغيّر مع مكان المشغّل، والتشغيل بيبدأ
من أول السطر مش من نصه، والصورة بتحافظ على نسبتها جوّه السطح، والملف اللي
مش بيتفك بيقول السبب بدل ما يسيب مربع فاضي.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False


class Row(object):
    """سطر زي اللي في LineSet: بداية، نهاية، ونص، وعَلم المراجعة."""

    def __init__(self, start, end, text, flagged=False, low=False):
        self.start, self.end, self.text = start, end, text
        self.flagged = bool(flagged)
        self.low = bool(low)


def lookup_over(rows):
    """دالة البحث اللي الشاشة بتدّيها للكارت: الثواني ← (فهرس، سطر)."""
    def find(seconds):
        for index, row in enumerate(rows):
            if row.start <= seconds <= row.end:
                return index, row
        return None
    return find


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class VideoSurfaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()

    def card(self, rows=None):
        from subflow_qt.media import PlayerCard
        card = PlayerCard()
        card.resize(440, 300)
        card.show()
        self.addCleanup(card.deleteLater)
        if rows:
            card.set_cue_lookup(lookup_over(rows))
            card.set_duration(rows[-1].end)
        return card

    # ---------- الحرق الحي ----------
    def test_the_burn_on_the_surface_follows_the_playhead(self):
        """الصورة بتعرض السطر اللي الوقت واقف جوّاه، مش السطر المختار بس."""
        rows = [Row(0.0, 1.0, "أول سطر"), Row(1.3, 2.5, "تاني سطر"),
                Row(2.6, 3.8, "تالت سطر")]
        card = self.card(rows)
        card.show_cue(0, rows[0].text)
        self.assertEqual(card.surface.text, "أول سطر")
        # المشغّل بيتقدّم: نفس المسار اللي بيشتغل كل ربع ثانية (_tick)
        card.playing = True
        card.surface.position_ms = lambda: 1600
        card._tick()
        self.assertEqual(card.surface.text, "تاني سطر",
                         "the surface still shows the selected line, not the time")
        card.surface.position_ms = lambda: 2700
        card._tick()
        self.assertEqual(card.surface.text, "تالت سطر")

    def test_the_list_follows_the_video_without_pulling_it_back(self):
        """القايمة بتتعلّم على سطر الفيديو، والمشغّل ما بيرجعش لورا مع كل سطر."""
        rows = [Row(0.0, 1.0, "أ"), Row(1.3, 2.5, "ب")]
        card = self.card(rows)
        followed = []
        card.cueFollowed.connect(followed.append)
        card.set_position(1.5)
        card.follow_position()
        self.assertEqual(followed, [1], "the list was not told which cue is playing")

        import tempfile
        from subflow_qt.lines import LinesPanel
        from subflow_qt.state import LineSet
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "lines.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nأ\n\n"
                         "2\n00:00:01,300 --> 00:00:02,500\nب\n\n")
        from test_qt import FakeEngine
        lineset = LineSet(FakeEngine())
        lineset.load(path)
        panel = LinesPanel(lineset)
        self.addCleanup(panel.deleteLater)
        sought = []
        panel.seekRequested.connect(sought.append)
        panel.select_source(1, seek=False)
        self.assertEqual(sought, [],
                         "the player was pulled back to the cue's start while playing")
        panel.select_source(0, seek=True)
        self.assertEqual(sought, [0.0], "choosing a cue by hand no longer moves the player")

    def test_playback_starts_at_the_burn_not_in_the_gap_between_two_lines(self):
        """لو الوقت واقف في فراغ بين سطرين، التشغيل يبدأ من أول السطر الجاي."""
        rows = [Row(0.0, 1.0, "أ"), Row(2.0, 3.0, "ب")]
        card = self.card(rows)
        card.set_position(1.4)
        found = card.start_at_burn()
        self.assertIsNotNone(found, "playback started in the gap with no cue")
        self.assertEqual(found[0], 1)
        self.assertEqual(card.surface.text, "ب")
        self.assertAlmostEqual(card.position, 2.0, places=2,
                               msg="playback started in the middle of the cue")

    def test_play_starts_with_the_burn_and_keeps_following(self):
        """زرار التشغيل: بيبدأ من أول السطر اللي الوقت فيه، والسطر يظهر معاه."""
        rows = [Row(0.0, 1.0, "أ"), Row(1.3, 2.5, "ب")]
        card = self.card(rows)
        card.set_position(0.4)
        card.play_btn.click()
        self.assertTrue(card.playing)
        self.assertEqual(card.surface.text, "أ")

    # ---------- الصورة ----------
    def test_the_video_keeps_its_shape_inside_the_surface(self):
        """الصورة 16:9 في النص، والحافة السودا حواليه — مش صورة متكوّكة."""
        from subflow_qt.media import VideoSurface
        surface = VideoSurface()
        self.addCleanup(surface.deleteLater)
        frame = surface.frame_rect(QtCore.QRect(0, 0, 440, 300))
        self.assertAlmostEqual(frame.width() / frame.height(), 16 / 9.0, places=2)
        self.assertAlmostEqual(frame.left(), (440 - frame.width()) / 2.0, places=1)
        self.assertAlmostEqual(frame.top(), (300 - frame.height()) / 2.0, places=1)

    def test_a_resized_surface_puts_the_video_where_the_frame_is(self):
        """الصورة بتتظبط على مستطيلها بعد أي resize، مش بتفضل بمقاس قديم."""
        from subflow_qt.media import VideoSurface

        class FakeItem(object):
            def __init__(self):
                self.size = None
                self.pos = None
                self.fits = 0

            def setSize(self, size):
                self.size = (size.width(), size.height())
                self.fits += 1

            def setPos(self, x, y):
                self.pos = (x, y)

        surface = VideoSurface()
        self.addCleanup(surface.deleteLater)
        surface.resize(440, 300)
        item = FakeItem()
        surface.video_item = item
        surface._fit_video_item()
        frame = surface.frame_rect()
        self.assertEqual(item.size, (frame.width(), frame.height()))
        self.assertEqual(item.pos, (frame.left(), frame.top()))

    def test_a_repaint_does_not_refit_the_video(self):
        """إعادة الرسم بنفس المقاس ما بتلمسش الصورة: الوميض كان من الـrefit ده."""
        from subflow_qt.media import VideoSurface

        class CountingItem(object):
            def __init__(self):
                self.fits = 0

            def setSize(self, _size):
                self.fits += 1

            def setPos(self, _x, _y):
                pass

        surface = VideoSurface()
        self.addCleanup(surface.deleteLater)
        surface.resize(440, 300)
        item = CountingItem()
        surface.video_item = item
        surface._fit_video_item()
        surface._fit_video_item()
        surface._fit_video_item()
        self.assertEqual(item.fits, 1, "the video is refitted on every paint")

    def test_the_video_area_is_bigger_than_the_old_strip(self):
        """المساحة بتاعة الفيديو بتاخد نسبة الصورة من عرضها، مش شريط رفيع."""
        from subflow_qt.media import VideoSurface
        surface = VideoSurface()
        self.addCleanup(surface.deleteLater)
        surface.resize(440, 400)
        hint = surface.sizeHint()
        self.assertGreaterEqual(hint.height(), 240,
                                "a 440 px wide surface asks for only %d px of height"
                                % hint.height())

    def test_a_file_that_will_not_open_says_so_on_the_surface(self):
        """ملف مش بيتفك: السطح بيقول السبب، ما بيسيبش مربع فاضي."""
        import tempfile
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "مكسور.mp4")
        with open(broken, "wb") as handle:
            handle.write(b"not a video")
        card = self.card()
        card.load_video(broken)
        from subflow_qt import media
        if not media.HAVE_MEDIA:
            self.assertTrue(card.surface.message, "the surface stayed silent about the file")
        else:
            # المشغّل بيقول الفشل بعد ما يحاول يفتح الملف: بنستنى الإشارة
            import time
            deadline = time.time() + 5.0
            while time.time() < deadline and not card.surface.message:
                self.app.processEvents()
                time.sleep(0.02)
        self.assertTrue(card.surface.message,
                        "the surface stayed an empty box instead of saying the file "
                        "will not open (label: %r)" % card.error.text())

    # ---------- الكارت اللي تحت ----------
    def test_the_style_preview_steps_aside_when_the_video_shows_the_burn(self):
        """الفيديو بيحرق السطر حي، فالمعاينة الصغيرة بتاخد مساحة من غير فايدة."""
        from subflow_qt.media import LineDetail
        detail = LineDetail()
        detail.resize(440, 400)
        detail.show()
        self.addCleanup(detail.deleteLater)
        detail.show_line(0, Row(0.0, 1.0, "سطر"), {"font_size": 28})
        self.app.processEvents()
        self.assertTrue(detail.preview.isVisibleTo(detail))
        detail.set_has_video(True)
        self.app.processEvents()
        self.assertFalse(detail.preview.isVisibleTo(detail),
                         "the duplicate preview is still taking the video's space")
        detail.set_has_video(False)
        self.app.processEvents()
        self.assertTrue(detail.preview.isVisibleTo(detail))

    def test_the_detail_card_shows_no_empty_boxes_when_no_line_is_selected(self):
        """مفيش سطر مختار: الكارت بيقول كده، مش بيعرض صناديق فاضية."""
        from subflow_qt.media import LineDetail
        detail = LineDetail()
        detail.resize(440, 400)
        detail.show()
        self.addCleanup(detail.deleteLater)
        detail.show_line(-1, None, {"font_size": 28})
        self.app.processEvents()
        for name in ("times_holder", "preview", "speed", "speed_bar"):
            widget = getattr(detail, name)
            self.assertFalse(widget.isVisibleTo(detail),
                             "%s is an empty box with nothing to show" % name)
        self.assertTrue(detail.empty_hint.isVisibleTo(detail))

    # ---------- الموجة ----------
    def test_the_hover_time_is_not_a_tooltip_on_top_of_a_line(self):
        """زمن الماوس بيترسم في مسطرته، مش تلميح راكب على سبانات السطور."""
        from subflow_qt.media import Waveform
        wave = Waveform()
        wave.resize(400, 90)
        wave.show()
        self.addCleanup(wave.deleteLater)
        wave.set_data([Row(0.0, 2.0, "أ"), Row(2.0, 4.0, "ب")], 4.0)
        from PySide6 import QtGui
        event = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(200, 30),
                                  QtCore.QPointF(200, 30), QtCore.Qt.NoButton,
                                  QtCore.Qt.NoButton, QtCore.Qt.NoModifier)
        wave.mouseMoveEvent(event)
        self.assertEqual(wave.toolTip(), "",
                         "a tooltip is still floating over the cue spans")
        self.assertIsNotNone(wave.hover, "the hover time was not recorded")


if __name__ == "__main__":
    unittest.main()
