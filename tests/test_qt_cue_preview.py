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
        # الصفحة القديمة (pages_editor) اتشالت، والدالة الحيّة هي اللي البانل
        # بيستخدمها - الاختبار بيتحول عليها بدل ما يروح مع الملف الميت.
        from subflow_qt.cuepreview_panel import preview_failure as _preview_failure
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

    def test_the_preview_changes_when_the_style_or_the_position_changes(self):
        """تغيير الموضع أو الحجم لازم يغيّر الكادر، مش يفضل صورة قديمة."""
        rows = [[0.5, 1.5, "hello there"]]
        bottom = cue_preview.render(self.video, rows, 0, self.style, top=False)
        self.addCleanup(cue_preview.cleanup, bottom["workdir"])
        top = cue_preview.render(self.video, rows, 0, self.style, top=True)
        self.addCleanup(cue_preview.cleanup, top["workdir"])
        bottom_px = gray_pixels(bottom["start"])
        top_px = gray_pixels(top["start"])
        self.assertGreater(mean_abs_diff(bottom_px, top_px), 0.0)
        bottom_box, top_box = text_bbox(bottom_px), text_bbox(top_px)
        self.assertIsNotNone(bottom_box)
        self.assertIsNotNone(top_box)
        self.assertNotEqual(bottom_box, top_box)
        # ونفس الشيء مع حجم خط مختلف
        bigger = cue_preview.render(
            self.video, rows, 0,
            video_clean.burn_style(34, "#FFFFFF", "Bottom", 2, "Arial"), top=False)
        self.addCleanup(cue_preview.cleanup, bigger["workdir"])
        self.assertGreater(mean_abs_diff(bottom_px, gray_pixels(bigger["start"])), 0.0)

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


if __name__ == "__main__":
    unittest.main()
