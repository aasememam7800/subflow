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

    # ---------- الفتح والتشغيل ----------
    def test_opening_a_video_starts_playing_without_a_press(self):
        """الملف بيتفتح شغّال من أول السطر، مش واقف على أول إطار.

        التشغيل بيبدأ لما الملف يبقى جاهز، مش لحظة الفتح: play() على مشغّل
        لسه بيحمّل بيرجع Paused على 0، وده اللي بيسيب السطح على إطار واقف.
        """
        from unittest import mock
        from PySide6 import QtMultimedia
        rows = [Row(0.0, 1.0, "أول سطر"), Row(1.3, 2.5, "تاني سطر")]
        card = self.card(rows)
        played = []
        with mock.patch.object(card.surface, "attach_video", return_value=True), \
                mock.patch.object(card.surface, "play", side_effect=lambda: played.append(True)):
            opened = card.load_video("/tmp/opened-here.mp4")
            self.assertTrue(opened, "the file was reported as not opened")
            self.assertEqual(played, [], "playback was started before the file was ready")
            card._on_media_ready(QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia)
        self.assertEqual(played, [True],
                         "the video opened and nothing started it: a person sees a still frame")
        self.assertTrue(card.playing, "the card does not know it is playing")
        self.assertEqual(card.surface.text, "أول سطر",
                         "playback started somewhere other than the burn: %r" % (card.surface.text,))

    def test_a_press_before_the_file_is_ready_is_not_undone_by_the_autoplay(self):
        """اللي بيدوس play قبل ما الملف يجهز: التشغيل التلقائي ما يعملش حاجة تانية."""
        from unittest import mock
        from PySide6 import QtMultimedia
        rows = [Row(0.0, 1.0, "أول سطر")]
        card = self.card(rows)
        calls = []
        with mock.patch.object(card.surface, "attach_video", return_value=True), \
                mock.patch.object(card.surface, "play", side_effect=lambda: calls.append("play")), \
                mock.patch.object(card.surface, "pause", side_effect=lambda: calls.append("pause")):
            card.load_video("/tmp/opened-here.mp4")
            card.play_btn.click()
            self.assertEqual(calls, ["play"], "the press did not start playback: %r" % (calls,))
            card._on_media_ready(QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia)
        self.assertEqual(calls, ["play"],
                         "the autoplay touched a playback the person had already started: %r"
                         % (calls,))
        self.assertTrue(card.playing, "the card stopped saying it is playing")

    def test_a_person_who_paused_before_the_file_was_ready_is_not_overruled(self):
        """اللي داس play وبعدها pause قبل ما الملف يجهز: التشغيل التلقائي ما يرجعش يشغّله."""
        from unittest import mock
        from PySide6 import QtMultimedia
        card = self.card([Row(0.0, 1.0, "أول سطر")])
        calls = []
        with mock.patch.object(card.surface, "attach_video", return_value=True), \
                mock.patch.object(card.surface, "play", side_effect=lambda: calls.append("play")), \
                mock.patch.object(card.surface, "pause", side_effect=lambda: calls.append("pause")):
            card.load_video("/tmp/opened-here.mp4")
            card.play_btn.click()
            card.play_btn.click()
            self.assertEqual(calls, ["play", "pause"], "the two presses did not start and stop it")
            card._on_media_ready(QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia)
        self.assertEqual(calls, ["play", "pause"],
                         "the autoplay started a video the person had paused: %r" % (calls,))
        self.assertFalse(card.playing, "the card says it is playing after a pause")

    def test_the_ready_signal_is_wired_to_the_autoplay(self):
        """الإشارة موصولة فعلًا، مش الدالة شغالة لما الاختبار يناديها بإيده.

        العيب اللي البرانش ده بيمنعه: الفيديو بيفتح وبيقف. لو الربط اتشال،
        كل الاختبارات التانية تفضل خضراء والتشغيل التلقائي يرجع يختفي.
        """
        from unittest import mock
        from subflow_qt import media
        card = media.PlayerCard()
        self.addCleanup(card.deleteLater)
        player = mock.Mock()
        card.surface.player = player
        card._watch_player()
        wired = [call.args[0] for call in player.mediaStatusChanged.connect.call_args_list]
        self.assertIn(card._on_media_ready, wired,
                      "nothing connects the media status to the autoplay, so the only live "
                      "path into it is unwitnessed: %r" % (wired,))

    def test_a_path_that_is_not_there_is_not_reported_as_opened(self):
        """مسار مش موجود مش فيديو اتفتح: الرسالة بتتقال بدل سطح أسود ساكت."""
        from subflow_qt import media
        if not media.HAVE_MEDIA:
            self.skipTest("no media backend here to open a path with")
        card = self.card()
        opened = card.load_video("/tmp/not-a-real-video-subflow.mp4")
        self.assertFalse(opened, "a path that does not exist was reported as an opened video")
        self.assertTrue(card.surface.message,
                        "the surface stayed an empty box about a file that is not there")
        self.assertFalse(card.playing, "the card says it is playing a file that is not there")

    # ---------- البوستر مش بيوقف التشغيل ----------
    def _surface_with_fake_player(self):
        from subflow_qt import media
        surface = media.VideoSurface()
        self.addCleanup(surface.deleteLater)
        calls = []

        class Player(object):
            def play(self):
                calls.append("play")

            def pause(self):
                calls.append("pause")

            def setPosition(self, ms):
                calls.append(("position", ms))

            def playbackState(self):
                from PySide6 import QtMultimedia
                if "pause" in calls:
                    return QtMultimedia.QMediaPlayer.PlaybackState.PausedState
                if "play" in calls:
                    return QtMultimedia.QMediaPlayer.PlaybackState.PlayingState
                return QtMultimedia.QMediaPlayer.PlaybackState.StoppedState

        surface.player = Player()
        return surface, calls

    def test_a_play_request_disarms_the_first_frame_poster(self):
        """طلب تشغيل معناه مفيش بوستر: البوستر بيعمل play/pause عشان إطار واقف."""
        surface, _calls = self._surface_with_fake_player()
        surface.poster_pending = True
        surface.play()
        self.assertFalse(surface.poster_pending,
                         "a play request left the first-frame poster armed, so the "
                         "loaded file would be paused at 0 instead of playing")

    def test_the_first_frame_trick_does_not_pause_or_rewind_a_playing_video(self):
        """لو البوستر اتسلّح والتشغيل شغال، ما يوقّفش وما يرجّعش الوقت لصفر."""
        from PySide6 import QtMultimedia
        surface, calls = self._surface_with_fake_player()
        surface.poster_pending = True
        surface.play()
        surface.poster_pending = True
        surface._on_media_status(QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia)
        self.assertNotIn("pause", calls,
                         "the first-frame trick paused a video that was playing: %r" % (calls,))
        self.assertNotIn(("position", 0), calls,
                         "the first-frame trick pulled the playhead back to 0: %r" % (calls,))

    # ---------- اللي على السطح بيقرا من نفس الملف اللي الحرق بياخده ----------
    def test_the_surface_reads_the_same_lineset_the_burn_takes_its_file_from(self):
        """الشرط على المصدر مش على النص: السطح والحرف بيقروا نفس الـlineset."""
        import tempfile
        from subflow_qt.state import LineSet, Batch
        from subflow_qt import workspace as workspace_module

        folder = tempfile.mkdtemp(prefix="surface-source-")
        translated = os.path.join(folder, "clip.ar.srt")
        with open(translated, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nأهلاً بيك\n\n")

        class Engine(object):
            def __getattr__(self, name):
                def anything(*args, **kwargs):
                    return None
                return anything

        engine = Engine()
        lineset = LineSet(engine)
        lineset.load(translated)
        board = workspace_module.Workspace(engine, {}, Batch(engine, {}), lineset)
        self.addCleanup(board.deleteLater)

        self.assertIs(board.lineset, lineset,
                      "the workspace is not holding the lineset that was given to it")
        lookup = board.player._lookup
        self.assertIs(getattr(lookup, "__self__", None), board,
                      "the surface draws through something other than this workspace: %r" % (lookup,))
        self.assertIs(getattr(lookup, "__func__", None), type(board).cue_at,
                      "the surface draws through %r rather than the workspace's cue_at" % (lookup,))

        found = board.cue_at(0.0)
        self.assertIsNotNone(found, "the workspace found no line at the start of the file")
        self.assertEqual(found[1].text, "أهلاً بيك",
                         "the line the surface would draw is not the translated one: %r"
                         % (found[1].text,))
        self.assertEqual(os.path.abspath(board.lineset.path), os.path.abspath(translated),
                         "the burn's source is not the file the surface is reading")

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

    def test_the_detail_card_does_not_touch_its_widgets_twice(self):
        """نفس الحالة مرتين: مفيش setVisible تاني.

        كل setVisible جوه resize بيعمل دورة تخطيط، ودورة التخطيط بترجّع
        resizeEvent — فاللمس المتكرر كان بيلف في حلقة ووقّع البرنامج.
        """
        from subflow_qt.media import LineDetail
        detail = LineDetail()
        detail.resize(440, 400)
        detail.show()
        self.addCleanup(detail.deleteLater)
        detail.show_line(0, Row(0.0, 1.0, "سطر"), {"font_size": 28})
        self.app.processEvents()
        before = dict(detail._visible)
        detail._apply_visibility()
        detail._apply_visibility()
        self.assertEqual(dict(detail._visible), before,
                         "the card wanted to change visibility with nothing changed")

    def test_a_real_window_survives_resizing_across_the_short_card_boundary(self):
        """النافذة الحقيقية بتتصغّر وتتكبّر حوالين حد الكارت القصير: بترجع.

        ده اللي كان بيوقّع البرنامج: إخفاء صناديق الكارت بيغيّر ارتفاعه،
        والارتفاع بيرجّع resizeEvent، والنداء جوه نداء لحد ما الستاك يخلص.
        """
        import tempfile
        from subflow_qt.window import MainWindow
        from test_qt import FakeEngine
        import i18n
        i18n.set_language("ar")
        from subflow_qt import theme
        theme.apply(self.app, True, 100)
        engine = FakeEngine()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "clip.mp4")
        with open(path, "wb") as handle:
            handle.write(b"v" * 512)
        srt = os.path.join(folder, "clip.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nسطر\n\n")
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.addCleanup(window.close)
        window.add_paths([path])
        window.batch.files[0].srt = srt
        window.show_file(0)
        for _ in range(4):
            self.app.processEvents()
        # شريط الحرق مفتوح: هو اللي بيزوّد الضغط على ارتفاع الكارت
        window.workspace._toggle_burn_panel(True)
        for _ in range(4):
            self.app.processEvents()
        detail = window.workspace.detail
        for height in (760, 240, 700, 200, 600, 300, 760):
            window.resize(1060, height)
            for _ in range(4):
                self.app.processEvents()
            self.assertFalse(detail._applying, "the card was left mid-application")
        self.assertLess(window.workspace.detail.height(), 900)

    def test_a_resize_storm_does_not_re_enter_the_layout(self):
        """تصغير وتكبير الكارت مرارًا: بيرجع، ما بيلفّش في حلقة.

        على الكود القديم ده بينفجر (RecursionError أو segfault) لأن إخفاء
        الصناديق بيغيّر الارتفاع، والارتفاع بيستدعي resizeEvent من الأول.
        """
        from subflow_qt.media import LineDetail
        detail = LineDetail()
        detail.show()
        self.addCleanup(detail.deleteLater)
        detail.show_line(0, Row(0.0, 1.0, "سطر طويل شوية عشان الكارت يحتاج مساحة"), {"font_size": 28})
        for height in (200, 320, 240, 400, 180, 360, 250, 300):
            detail.resize(440, height)
            for _ in range(3):
                self.app.processEvents()
            self.assertFalse(detail._applying, "a resize left the card mid-application")
            # بيرجع بارتفاع معقول: مش بيكبر لحد ما الشاشة تخلص (حلقة)
            self.assertLess(detail.height(), 600,
                            "the card grew to %d px on a %d px request" % (detail.height(), height))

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
