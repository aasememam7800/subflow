# -*- coding: utf-8 -*-
"""دخان على media.py: الكارت والموجة بيرسموا حاجة المستخدم بيشوفها.

الشاشة دي هي اللي هيتبني عليها المعاينة الحية، فالمطلوب هنا مش تغطية كاملة:
إن الكائن الحقيقي بيتعمل، وبيتصرف زي ما المستخدم متوقع في الحالات اللي
بتفرق - ملف مش بيتفك، وملف مفيهوش صوت.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False


class _Row:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class MediaSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()

    def setUp(self):
        from subflow_qt import media
        self.media = media
        self.card = media.PlayerCard()
        self.wave = media.Waveform()

    def test_a_file_that_will_not_decode_says_so_instead_of_an_empty_box(self):
        # الملف ده مش فيديو: لازم الكارت يقول إنه مش قادر، مش يفضل مربع فاضي
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "broken.mp4")
        with open(broken, "wb") as handle:
            handle.write(b"not a video at all")
        loaded = self.card.load_video(broken)
        if self.media.HAVE_MEDIA:
            # بالباكند: المشغّل بيتبني والملف بيتسند، والفشل بييجي من الديكودر
            self.assertTrue(loaded)
        else:
            # من غير باكند: بيرجّع False، والإطار المرسوم بيفضل زي ما هو
            self.assertFalse(loaded)
        # في الحالتين الكارت ما بيدّعيش إنه شغال
        self.assertFalse(self.card.playing)

    def test_the_card_draws_the_cue_text_over_the_frame(self):
        self.card.set_text("سطر الترجمة")
        self.assertIn("سطر الترجمة", self.card.surface.text or "")

    def test_the_time_readout_is_seconds_of_the_real_duration(self):
        self.card.set_duration(83.5)
        self.card.set_position(12.0)
        # الساعات:دقايق:ثواني - 12 ثانية و83.5 ثانية = دقيقة و24
        self.assertIn("0:00:12", self.card.time.text())
        self.assertIn("0:01:24", self.card.time.text())

    def test_the_waveform_appears_for_a_file_with_cues(self):
        # ملف فيه كلام: الموجة لازم تطلع بأعمدة، مش شاشة فاضية
        rows = [_Row(0.0, 2.0, "a"), _Row(2.0, 4.5, "b")]
        self.wave.set_data(rows, 4.5)
        self.assertTrue(self.wave.peaks)
        self.assertGreater(len(self.wave.peaks), 10)
        self.assertEqual(self.wave.duration, 4.5)

    def test_peaks_from_the_file_win_over_the_derived_shape(self):
        rows = [_Row(0.0, 2.0, "a")]
        peaks = [0.1, 0.9, 0.4, 0.7]
        self.wave.set_data(rows, 2.0, peaks=peaks)
        self.assertEqual(self.wave.peaks, peaks)

    def test_a_file_the_player_cannot_open_says_so(self):
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "clip.xyz")
        with open(broken, "wb") as handle:
            handle.write(b"nope")
        self.card.load_video(broken)
        if not self.media.HAVE_MEDIA:
            self.assertTrue(self.card.error.isVisibleTo(self.card))
            self.assertIn("clip.xyz", self.card.error.text())

    def test_loading_a_file_never_starts_playback(self):
        # المستخدم هو اللي بيشغّل، مش التطبيق لما الشغل يخلص
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "clip.mp4")
        with open(path, "wb") as handle:
            handle.write(b"x")
        self.card.load_video(path)
        self.assertFalse(self.card.playing)

    def test_the_playing_state_is_read_from_the_enum_qt6_actually_has(self):
        """QMediaPlaybackState مكانش موجود في Qt6، فالحالة كانت بترجع False دايمًا."""
        from subflow_qt import media
        self.assertTrue(media.HAVE_MEDIA)
        from PySide6.QtMultimedia import QMediaPlayer
        surface = media.VideoSurface()
        self.addCleanup(surface.deleteLater)

        class FakePlayer(object):
            def __init__(self, state):
                self._state = state

            def playbackState(self):
                return self._state

        surface.player = FakePlayer(QMediaPlayer.PlaybackState.PlayingState)
        self.assertTrue(surface.is_playing())
        surface.player = FakePlayer(QMediaPlayer.PlaybackState.PausedState)
        self.assertFalse(surface.is_playing())

    def test_the_burned_file_can_be_loaded_when_it_exists(self):
        folder = tempfile.mkdtemp()
        burned = os.path.join(folder, "clip_burned.mp4")
        with open(burned, "wb") as handle:
            handle.write(b"x")
        self.card.load_burned(burned)
        self.assertEqual(self.card.burned_path, burned)
        # وملف مش موجود ما بيغيّرش اللي مفتوح
        self.assertFalse(self.card.load_burned(os.path.join(folder, "missing.mp4")))
        self.assertEqual(self.card.burned_path, burned)


if __name__ == "__main__":
    unittest.main()
