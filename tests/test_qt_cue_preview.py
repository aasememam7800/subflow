# -*- coding: utf-8 -*-
"""اختبارات معاينة الكادر: نفس مسار الحرق، والفشل الصريح لما مفيش عرض.

الاختبارات اللي بتحتاج ffmpeg بتتخطى لو ffmpeg مش موجود أو نسخته من غير
libass، والاسم الكامل لكل تخطٍّ في EXPLICIT_SKIPS في tools/run_tests.py.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import subtitles
import video_clean
from subflow_qt import cue_preview
from subflow_qt.strings import _TABLE

WIDTH, HEIGHT = 320, 240
LONG_TEXT = "this is a long subtitle line that has to wrap somewhere near the edge of the frame"


def ffmpeg_path():
    try:
        return video_clean.tool_path("ffmpeg")
    except Exception:
        return shutil.which("ffmpeg")


HAVE_FFMPEG = bool(ffmpeg_path())
# زي tests/test_burn_isolation.py: التخطي هنا لغياب ffmpeg بس، ولو ffmpeg
# موجود من غير libass الفشل بيبان في الاختبار نفسه مش بيتخبى.
NEEDS_FFMPEG = unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg")


# ---------- قراءة الصور من غير أي مكتبة زيادة ----------

def png_size(path):
    """العرض والارتفاع من رأس PNG نفسه (IHDR)."""
    with open(path, "rb") as handle:
        head = handle.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"))


def gray_pixels(source, seconds=None):
    """الصورة كقيم رمادية (0-255)، عن طريق ffmpeg نفسه."""
    command = [ffmpeg_path(), "-v", "error"]
    if seconds is not None:
        command += ["-ss", "%.3f" % seconds]
    command += ["-i", source, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return done.stdout


def mean_abs_diff(left, right):
    count = min(len(left), len(right))
    if not count:
        return None
    return sum(abs(left[index] - right[index]) for index in range(count)) / float(count)


def text_bbox(data, threshold=120):
    """حدود البكسلات الفاتحة (النص) في كادر: (يسار، فوق، يمين، تحت)."""
    xs, ys = [], []
    for y in range(HEIGHT):
        row = data[y * WIDTH:(y + 1) * WIDTH]
        if not row:
            continue
        for x, value in enumerate(row):
            if value >= threshold:
                xs.append(x)
                ys.append(y)
    if not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def make_clip(path, seconds=2.0, color="black"):
    """فيديو اختبار: خلفية سادة عشان النص يبان لوحده."""
    subprocess.run([ffmpeg_path(), "-y", "-f", "lavfi",
                    "-i", "color=c=%s:size=%dx%d:rate=10:duration=%.1f"
                    % (color, WIDTH, HEIGHT, seconds),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", path],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return path


def burn_with_capture(video, srt, style, workdir, top=False):
    """بيشغّل الحرق الحقيقي (video_clean.burn_subs) ويسجّل الأمر ونسخة الترجمة."""
    out_dir = os.path.join(workdir, "out")
    work = os.path.join(workdir, "work")
    saved = (video_clean.OUT_DIR, video_clean.WORK_DIR, video_clean.run_cmd)
    video_clean.OUT_DIR, video_clean.WORK_DIR = out_dir, work
    real = saved[2]
    captured = {}

    def wrapper(cmd, job=None, cwd=None, **kwargs):
        captured.setdefault("cmd", list(cmd))
        captured["cwd"] = cwd
        source = os.path.join(cwd or "", "subs.srt")
        if os.path.exists(source):
            with open(source, encoding="utf-8") as handle:
                captured["subs"] = handle.read()
        return real(cmd, job, cwd, **kwargs)

    video_clean.run_cmd = wrapper
    try:
        job = {"cancel": threading.Event(), "proc": None}
        target = video_clean.burn_subs(video, srt, job, lambda text: None, style, top=top)
    finally:
        video_clean.OUT_DIR, video_clean.WORK_DIR, video_clean.run_cmd = saved
    return target, captured


def text_lines(srt_body):
    """سطور النص بس من ملف srt (من غير أرقام وأوقات)."""
    lines = []
    for block in str(srt_body or "").replace("\r", "").split("\n\n"):
        rows = [row for row in block.split("\n") if row.strip()]
        if len(rows) >= 3:
            lines.append("\n".join(rows[2:]))
    return lines


class CuePreviewRules(unittest.TestCase):
    """قواعد المعاينة من غير ffmpeg: نفس سلسلة الحرق، والفشل المعروف."""

    def test_the_filter_chain_is_the_one_the_burn_builds(self):
        # النص اللي الحرق بيبنيه بيه الفلتر، مقروء من الملف نفسه مش من ذاكرة
        with open(os.path.join(ROOT, "video_clean.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn('"subtitles=subs.srt:force_style=\'%s\'"', source)
        self.assertEqual(cue_preview.filter_chain("X=1"),
                         "subtitles=subs.srt:force_style='X=1'")
        self.assertEqual(cue_preview.SUB_NAME, "subs.srt")

    def test_only_the_chosen_cue_is_stretched(self):
        rows = [[1.0, 2.0, "one"], [3.0, 4.0, "two"], [5.0, 6.0, "three"]]
        out = cue_preview.preview_rows(rows, 1)
        self.assertEqual(len(out), 3)
        untouched = [row for row in out if row[2] != "two"]
        self.assertEqual(untouched, [[1.0, 2.0, "one"], [5.0, 6.0, "three"]])
        chosen = [row for row in out if row[2] == "two"][0]
        self.assertEqual(chosen[0], cue_preview.SPAN_START)
        self.assertGreaterEqual(chosen[1], cue_preview.SPAN_END)

    def test_the_frames_are_the_cue_start_and_the_cue_end(self):
        rows = [[1.25, 2.5, "one"]]
        self.assertEqual(cue_preview.frame_times(rows, 0), [1.25, 2.5])

    def test_no_cue_is_a_known_failure(self):
        for rows, index in (([], 0), ([[0.0, 1.0, "a"]], 3), ([[0.0, 1.0, "a"]], -1)):
            with self.assertRaises(cue_preview.PreviewError) as caught:
                cue_preview.render("/tmp/whatever.mp4", rows, index, "X=1")
            self.assertEqual(caught.exception.key, "cue_preview_no_cue")

    def test_a_missing_video_is_a_known_failure(self):
        with self.assertRaises(cue_preview.PreviewError) as caught:
            cue_preview.render(os.path.join(tempfile.mkdtemp(), "gone.mp4"),
                               [[0.0, 1.0, "a"]], 0, "X=1")
        self.assertEqual(caught.exception.key, "cue_preview_missing_video")

    def test_no_ffmpeg_is_a_known_failure(self):
        workdir = tempfile.mkdtemp()
        video = os.path.join(workdir, "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"not really a video")
        with self.assertRaises(cue_preview.PreviewError) as caught:
            cue_preview.render(video, [[0.0, 1.0, "a"]], 0, "X=1", ffmpeg="")
        self.assertEqual(caught.exception.key, "cue_preview_no_ffmpeg")

    def test_every_preview_key_is_in_the_catalog_in_both_languages(self):
        keys = [key for key in _TABLE if key.startswith("cue_preview")]
        self.assertGreaterEqual(len(keys), 15)
        for key in keys:
            arabic, english = _TABLE[key]
            self.assertTrue(arabic.strip(), key)
            self.assertTrue(english.strip(), key)
            self.assertEqual(arabic.count("%s") + arabic.count("%d"),
                             english.count("%s") + english.count("%d"), key)

    def test_every_catalog_string_has_both_languages(self):
        for key, pair in _TABLE.items():
            self.assertEqual(len(pair), 2, key)
            self.assertTrue(pair[0].strip(), key)
            self.assertTrue(pair[1].strip(), key)

    def test_the_worker_failure_line_carries_the_key_and_the_detail(self):
        from subflow_qt.pages_editor import _preview_failure
        line = _preview_failure(cue_preview.PreviewError("cue_preview_no_ffmpeg", "boom"))
        self.assertEqual(line.split("\n")[0], "cue_preview_no_ffmpeg")
        self.assertEqual(line.split("\n")[1], "boom")
        # أي خطأ مش متوقع بيتحول لفشل معروف، مش لاستثناء في الخيط
        self.assertEqual(_preview_failure(RuntimeError("odd")).split("\n")[0],
                         "cue_preview_failed")


@NEEDS_FFMPEG
class CuePreviewFrames(unittest.TestCase):
    """الفrames الحقيقية: نفس الفلتر، ونفس نسخة الترجمة، ونفس الصورة اللي الحرق بيطلعها."""

    @classmethod
    def setUpClass(cls):
        cls.workdir = tempfile.mkdtemp(prefix="cue-preview-test-")
        cls.video = make_clip(os.path.join(cls.workdir, "clip.mp4"))
        cls.style = video_clean.burn_style(22, "#FFFFFF", "Bottom", 2, "Arial")

    def srt(self, name, rows):
        path = os.path.join(self.workdir, name)
        subtitles.write_srt(path, rows)
        return path

    def test_both_frames_are_written_at_the_cue_times(self):
        rows = [[0.5, 1.5, "hello there"]]
        result = cue_preview.render(self.video, rows, 0, self.style)
        self.addCleanup(cue_preview.cleanup, result["workdir"])
        self.assertEqual(result["times"], [0.5, 1.5])
        for key in ("start", "end"):
            self.assertTrue(os.path.isfile(result[key]), key)
            self.assertEqual(png_size(result[key]), (WIDTH, HEIGHT))
        # النص مرسوم في الكادرين، وفي نفس المكان (نفس الكارت)، والفيديو اللي
        # تحتيه هو الكادر الحقيقي مش صورة رمادية
        start = gray_pixels(result["start"])
        end = gray_pixels(result["end"])
        start_box, end_box = text_bbox(start), text_bbox(end)
        self.assertIsNotNone(start_box)
        self.assertEqual(start_box, end_box)
        bare = gray_pixels(self.video, 0.5)
        self.assertIsNone(text_bbox(bare))
        self.assertGreater(mean_abs_diff(start, bare), 0.0)

    def test_the_command_and_the_subtitle_file_are_the_burn_s(self):
        rows = [[0.5, 1.5, "مرحبا 4.0.1"]]
        srt = self.srt("cue.srt", rows)
        burned, captured = burn_with_capture(self.video, srt, self.style, self.workdir)
        self.assertTrue(os.path.isfile(burned))
        result = cue_preview.render(self.video, rows, 0, self.style)
        self.addCleanup(cue_preview.cleanup, result["workdir"])

        command = captured["cmd"]
        self.assertEqual(command[command.index("-vf") + 1], cue_preview.filter_chain(self.style))
        with open(os.path.join(result["workdir"], cue_preview.SUB_NAME), encoding="utf-8") as handle:
            preview_body = handle.read()
        # نفس التنضيف بالحرف: RLM في آخر السطر العربي، ونفس النص
        self.assertEqual(text_lines(preview_body), text_lines(captured["subs"]))
        self.assertEqual(text_lines(preview_body), ["مرحبا 4.0.1\u200f"])

    def test_the_preview_frame_is_the_burn_frame(self):
        rows = [[0.5, 1.5, "hello there"]]
        srt = self.srt("match.srt", rows)
        burned, _captured = burn_with_capture(self.video, srt, self.style, self.workdir)
        preview = cue_preview.render(self.video, rows, 0, self.style)
        self.addCleanup(cue_preview.cleanup, preview["workdir"])
        same = mean_abs_diff(gray_pixels(burned, 0.5), gray_pixels(preview["start"]))
        other = cue_preview.render(self.video, [[0.5, 1.5, "completely different words"]],
                                   0, self.style)
        self.addCleanup(cue_preview.cleanup, other["workdir"])
        different = mean_abs_diff(gray_pixels(burned, 0.5), gray_pixels(other["start"]))
        # نفس النص: الفرق هو ضغط x264 بس. نص تاني: فرق أكبر بكتير.
        self.assertLess(same, 0.5)
        self.assertGreater(different, 5 * same + 0.5)

    def test_a_long_cue_breaks_its_lines_like_the_burn(self):
        rows = [[0.5, 1.5, LONG_TEXT]]
        srt = self.srt("long.srt", rows)
        burned, _captured = burn_with_capture(self.video, srt, self.style, self.workdir)
        preview = cue_preview.render(self.video, rows, 0, self.style)
        self.addCleanup(cue_preview.cleanup, preview["workdir"])
        short = cue_preview.render(self.video, [[0.5, 1.5, "hello"]], 0, self.style)
        self.addCleanup(cue_preview.cleanup, short["workdir"])
        burn_box = text_bbox(gray_pixels(burned, 0.5))
        preview_box = text_bbox(gray_pixels(preview["start"]))
        short_box = text_bbox(gray_pixels(short["start"]))
        self.assertIsNotNone(burn_box)
        self.assertIsNotNone(preview_box)
        # نفس الحدود زي الحرق (±2 بكسل)
        for got, wanted in zip(preview_box, burn_box):
            self.assertLessEqual(abs(got - wanted), 2, (preview_box, burn_box))
        # والسطر الطويل بيتكسر لسطرين، مش سطر واحد مقطوع
        self.assertGreater(burn_box[3] - burn_box[1], 1.6 * (short_box[3] - short_box[1]))

    def test_a_file_without_a_video_track_is_refused(self):
        audio = os.path.join(self.workdir, "voice.m4a")
        subprocess.run([ffmpeg_path(), "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                        "-c:a", "aac", audio],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        with self.assertRaises(cue_preview.PreviewError) as caught:
            cue_preview.render(audio, [[0.0, 0.5, "a"]], 0, self.style)
        self.assertEqual(caught.exception.key, "cue_preview_no_stream")

    def test_a_broken_file_reports_the_ffmpeg_error(self):
        broken = os.path.join(self.workdir, "broken.mp4")
        with open(broken, "wb") as handle:
            handle.write(b"\x00\x01\x02not a video at all" * 20)
        with self.assertRaises(cue_preview.PreviewError) as caught:
            cue_preview.render(broken, [[0.0, 0.5, "a"]], 0, self.style)
        self.assertEqual(caught.exception.key, "cue_preview_failed")
        self.assertTrue(caught.exception.detail)

    def test_a_cancelled_render_stops(self):
        rows = [[0.5, 1.5, "hello"]]
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(cue_preview.PreviewError) as caught:
            cue_preview.render(self.video, rows, 0, self.style, cancel=cancel)
        self.assertEqual(caught.exception.key, "cue_preview_cancelled")


class CuePreviewPage(unittest.TestCase):
    """الواجهة: الكادرين بيتعرضوا للكارت الحالي، والفشل بيتقال سببه."""

    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        import i18n
        from subflow_qt import theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self):
        from subflow_qt.window import MainWindow
        from test_qt import FakeEngine
        engine = FakeEngine({})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.editor)
        self.app.processEvents()
        return engine, window

    def clip(self):
        path = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(path, "wb") as handle:
            handle.write(b"placeholder")
        return path

    def load(self, page, rows=None):
        from PySide6 import QtWidgets  # noqa: F401
        path = os.path.join(tempfile.mkdtemp(), "edit.srt")
        subtitles.write_srt(path, rows or [[1.0, 2.5, "first line"], [3.0, 4.5, "second line"]])
        page.picker.set_path(path)
        self.app.processEvents()
        return path

    def stub(self, error=None, delay=0.0):
        """بديل للرسم: بيكتب صورتين صغيرتين من غير ffmpeg."""
        from PySide6 import QtGui
        from subflow_qt import pages_editor
        calls = []
        original = pages_editor.cue_preview.render

        def fake(video, rows, index, style, top=False, cancel=None):
            calls.append({"video": video, "rows": [list(row) for row in rows],
                          "index": index, "style": style, "top": top})
            if delay:
                time.sleep(delay)
            if cancel is not None and cancel.is_set():
                raise cue_preview.PreviewError("cue_preview_cancelled")
            if error is not None:
                raise error
            workdir = tempfile.mkdtemp(prefix="stub-preview-")
            paths = {}
            for key, colour in (("start", "#ff0000"), ("end", "#00ff00")):
                path = os.path.join(workdir, key + ".png")
                image = QtGui.QImage(8, 8, QtGui.QImage.Format_RGB32)
                image.fill(QtGui.QColor(colour))
                image.save(path)
                paths[key] = path
            row = rows[index]
            return {"start": paths["start"], "end": paths["end"],
                    "times": [float(row[0]), float(row[1])], "workdir": workdir}

        pages_editor.cue_preview.render = fake
        self.addCleanup(lambda: setattr(pages_editor.cue_preview, "render", original))
        return calls

    def select(self, page, row):
        """بيختار سطر زي ما المستخدم بيعمل.

        الويدجت بيسيب الاختيار فاضي في بعض البيئات بلا شاشة، والصفحة نفسها
        بترجع لـself.current في الحالة دي، فبنمشي على نفس المسار بدل ما
        الاختبار يعتمد على سلوك الويدجت.
        """
        # الصف لازم يكون موجود قبل ما نختاره: الجدول بيتملي من التحميل، وعلى
        # مشغّل بطيء الاختيار بييجي قبل الصف فيفضل على 0.
        from test_qt import wait_until
        self.assertTrue(wait_until(self.app, lambda: page.table.rowCount() > row, 8),
                        "the table only has %d row(s); row %d was never there to select"
                        % (page.table.rowCount(), row))
        page.table.selectRow(row)
        self.app.processEvents()
        if page._current_row() != row:
            # The table can keep a stale selection when a lot of tests have run
            # in one process, and _update_preview reads that selection back over
            # self.current. Clear it first, so the fallback below is what the
            # page actually sees.
            page.table.clearSelection()
            self.app.processEvents()
            page.current = row
            page._update_preview()
            self.app.processEvents()
        self.assertTrue(wait_until(self.app, lambda: page._current_row() == row, 8),
                        "selecting row %d left the page on row %d"
                        % (row, page._current_row()))

    def wait(self, page, timeout=8.0):
        from test_qt import wait_until
        return wait_until(self.app, lambda: not page.preview_runner.is_running(), timeout)

    def test_the_current_cue_is_rendered_into_two_frames(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        calls = self.stub()
        self.select(page, 1)
        page.render_frames()
        self.assertTrue(self.wait(page))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["index"], 1)
        self.assertEqual([row[2] for row in calls[0]["rows"]], ["first line", "second line"])
        for key in ("start", "end"):
            self.assertFalse(page.frame_labels[key].pixmap().isNull(), key)
        self.assertIn("00:00:03,000", page.frame_captions["start"].text())
        self.assertIn("00:00:04,500", page.frame_captions["end"].text())
        self.assertIn("Cue 2", page.preview_status.text())
        self.assertIn("burn's own path", page.preview_status.text())

    def test_the_style_comes_from_the_burn_page(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        burn = window.burn.current_burn()
        self.assertEqual(page._style_for_preview()["style"], burn["style"])
        self.assertEqual(page._style_for_preview()["top"], burn["top"])
        window.burn.pos_box.setCurrentIndex(window.burn.pos_box.findData("Top"))
        self.assertTrue(page._style_for_preview()["top"])

    def test_the_frames_are_cleared_when_the_cue_changes(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        self.stub()
        self.select(page, 0)
        page.render_frames()
        self.assertTrue(self.wait(page))
        self.assertFalse(page.frame_labels["start"].pixmap().isNull())
        self.select(page, 1)
        self.assertTrue(page.frame_labels["start"].pixmap().isNull())
        self.assertEqual(page.frame_captions["start"].text(), "")
        self.assertIn("cleared", page.preview_status.text())

    def test_a_render_that_finishes_for_another_cue_is_dropped(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        self.stub(delay=0.3)
        self.select(page, 0)
        page.render_frames()
        self.select(page, 1)
        self.assertTrue(self.wait(page))
        self.assertTrue(page.frame_labels["start"].pixmap().isNull())

    def test_a_missing_ffmpeg_is_said_in_the_user_s_words(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        self.stub(error=cue_preview.PreviewError("cue_preview_no_ffmpeg"))
        page.render_frames()
        self.assertTrue(self.wait(page))
        self.assertIn("ffmpeg is not available", page.preview_status.text())
        self.assertTrue(page.frame_labels["start"].pixmap().isNull())

    def test_an_ffmpeg_failure_keeps_the_reason(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        self.stub(error=cue_preview.PreviewError("cue_preview_failed", "Invalid data found"))
        page.render_frames()
        self.assertTrue(self.wait(page))
        self.assertIn("Could not render the frame", page.preview_status.text())
        self.assertIn("Invalid data found", page.preview_status.text())

    def test_no_video_is_refused_before_any_thread_starts(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        calls = self.stub()
        page.render_frames()
        self.assertFalse(page.preview_runner.is_running())
        self.assertEqual(calls, [])
        self.assertIn("Choose a video file first", page.preview_status.text())

    def test_no_cue_is_refused(self):
        engine, window = self.make()
        page = window.editor
        page.video_picker.set_path(self.clip())
        calls = self.stub()
        page.render_frames()
        self.assertEqual(calls, [])
        self.assertIn("no cue", page.preview_status.text())

    def test_rendering_does_not_block_the_window(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        self.stub(delay=0.4)
        started = time.time()
        page.render_frames()
        self.assertLess(time.time() - started, 0.3)
        self.assertTrue(page.is_busy())
        self.assertFalse(page.preview_btn.isEnabled())
        # النافذة لسه بتستجيب والأزرار التانية بتشتغل
        window.show_page(window.logs)
        self.app.processEvents()
        self.assertTrue(self.wait(page))
        self.assertFalse(page.is_busy())
        self.assertTrue(page.preview_btn.isEnabled())

    def test_the_cancel_button_stops_the_preview(self):
        engine, window = self.make()
        page = window.editor
        self.load(page)
        page.video_picker.set_path(self.clip())
        self.stub(delay=0.4)
        page.render_frames()
        page.cancel()
        self.assertTrue(self.wait(page))
        self.assertIn("cancelled", page.preview_status.text().lower())

    def test_the_button_is_disabled_without_rows(self):
        engine, window = self.make()
        page = window.editor
        self.assertFalse(page.preview_btn.isEnabled())
        self.load(page)
        self.assertTrue(page.preview_btn.isEnabled())


if __name__ == "__main__":
    unittest.main()
