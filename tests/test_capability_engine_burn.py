# -*- coding: utf-8 -*-
"""عائلة burn: الحرق بيطلّع ملف بيفتح وبيتشغّل بره البرنامج.

الفحص بيمشي على كل عضو (8 أعضاء). الفيديو بيتولّد هنا بـffmpeg نفسه، والناتج
بيتقاس بـffprobe: مسار صورة، مسار صوت، ومدة. لو ffmpeg مش موجود في البيئة،
كل مدخل بيثبت إنه بيقول كده وبيقف - مش بيعدّي من غير ما يعمل حاجة.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.burn"]

ARABIC = "السلام عليكم"


def srt_text(rows):
    def stamp(seconds):
        millis = int(round(float(seconds) * 1000))
        hours, millis = divmod(millis, 3600000)
        minutes, millis = divmod(millis, 60000)
        secs, millis = divmod(millis, 1000)
        return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)
    out = ""
    for index, (start, end, body) in enumerate(rows, 1):
        out += "%d\n%s --> %s\n%s\n\n" % (index, stamp(start), stamp(end), body)
    return out


def probe(path):
    ffprobe = video_clean.tool_path("ffprobe")
    if not ffprobe:
        return {}
    done = subprocess.run([ffprobe, "-v", "quiet", "-print_format", "json",
                           "-show_format", "-show_streams", path],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    import json
    try:
        return json.loads(done.stdout.decode("utf-8", "replace"))
    except Exception:
        return {}


class BurnFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self._real = (video_clean.OUT_DIR, video_clean.WORK_DIR)
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        self.addCleanup(self._restore)

    def _restore(self):
        video_clean.OUT_DIR, video_clean.WORK_DIR = self._real

    def video(self, name="clip.mp4", seconds=2):
        ffmpeg = video_clean.tool_path("ffmpeg")
        if not ffmpeg:
            return ""
        target = os.path.join(self.home, name)
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=%d" % seconds,
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%d" % seconds,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", target], check=True)
        return target

    def subtitle(self, name="clip.srt"):
        path = os.path.join(self.home, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(srt_text([(0.0, 1.0, ARABIC), (1.0, 2.0, "سطر تاني")]))
        return path

    def job(self):
        return engine.new_job()

    # ---- الأعضاء ----

    def burn_colors(self):
        colors = engine.burn_colors()
        self.assertTrue(colors)
        for label, value in colors:
            self.assertTrue(str(label).strip())
            self.assertRegex(str(value), r"^#[0-9A-Fa-f]{6}$")

    def burn_positions(self):
        positions = engine.burn_positions()
        self.assertTrue(positions)
        self.assertEqual(len(positions), len(dict(positions)))
        self.assertIn("Bottom", [value for _label, value in positions])

    def burn_fonts(self):
        fonts = engine.burn_fonts()
        self.assertTrue(fonts)
        self.assertEqual(len(fonts), len(set(fonts)))

    def burn_style(self):
        colors = dict(engine.burn_colors())
        label = list(colors)[0]
        style = engine.burn_style(24, label, "Bottom", 2, "Cairo")
        self.assertIn("FontSize=24", style)
        self.assertIn("FontName=Cairo", style)
        self.assertIn("Outline=2", style)
        self.assertIn("Alignment=2", style)          # 2 = تحت
        red, green, blue = colors[label][1:3], colors[label][3:5], colors[label][5:7]
        self.assertIn(("&H00%s%s%s" % (blue, green, red)).upper(), style.upper())
        self.assertRegex(style, r"Alignment=\d+")
        other = engine.burn_style(18, label, "Bottom", 1, "Cairo")
        self.assertIn("FontSize=18", other)
        self.assertNotEqual(style, other)
        default = engine.burn_style(18, label, "Bottom", 1)
        self.assertIn("Arial", default, "the default font is not the one the app uses")

    def font_for_srt(self):
        arabic = self.subtitle("arabic.srt")
        japanese = os.path.join(self.home, "japanese.srt")
        with open(japanese, "w", encoding="utf-8") as handle:
            handle.write(srt_text([(0.0, 1.0, "\u3053\u3093\u306b\u3061\u306f")]))
        arabic_font = engine.font_for_srt(arabic)
        japanese_font = engine.font_for_srt(japanese)
        self.assertTrue(arabic_font)
        self.assertTrue(japanese_font)
        self.assertNotEqual(arabic_font, japanese_font,
                            "a Japanese file was given the Arabic font")
        self.assertEqual(japanese_font, "Yu Gothic")
        self.assertEqual(engine.font_for_srt(os.path.join(self.home, "gone.srt")), "Arial")

    def has_video_stream(self):
        clip = self.video()
        if not clip:
            self.assertFalse(engine.has_video_stream(os.path.join(self.home, "gone.mp4")))
            return
        self.assertTrue(engine.has_video_stream(clip))
        audio = os.path.join(self.home, "sound.wav")
        with open(audio, "wb") as handle:
            handle.write(b"RIFF")
        self.assertFalse(engine.has_video_stream(audio))
        self.assertFalse(engine.has_video_stream(os.path.join(self.home, "gone.wav")))

    def burn(self):
        clip = self.video()
        subs = self.subtitle()
        if not clip:
            with self.assertRaises(RuntimeError) as caught:
                engine.burn(os.path.join(self.home, "gone.mp4"), subs, self.job(),
                            lambda text: None, "FontSize=18")
            self.assertIn("ffmpeg", str(caught.exception))
            return
        said = []
        target = engine.burn(clip, subs, self.job(), said.append, "FontSize=18")
        self.assertTrue(os.path.exists(target), "the burn left no file")
        info = probe(target)
        kinds = [stream.get("codec_type") for stream in info.get("streams", [])]
        self.assertIn("video", kinds, "the burned file has no picture")
        self.assertIn("audio", kinds, "the burned file has no sound")
        duration = float(info.get("format", {}).get("duration") or 0)
        self.assertGreater(duration, 1.0)
        self.assertLess(duration, 4.0)
        self.assertTrue(said, "the burn said nothing while it ran")
        # ملف صوت: مفيش حرق، والسبب مكتوب
        audio = os.path.join(self.home, "sound.wav")
        with open(audio, "wb") as handle:
            handle.write(b"RIFF")
        with self.assertRaises(RuntimeError) as caught:
            engine.burn(audio, subs, self.job(), lambda text: None, "FontSize=18")
        self.assertTrue(str(caught.exception).strip())

    def preview_burn(self):
        clip = self.video(seconds=3)
        subs = self.subtitle()
        if not clip:
            with self.assertRaises(RuntimeError) as caught:
                engine.preview_burn(os.path.join(self.home, "gone.mp4"), subs, self.job(),
                                    lambda text: None, "FontSize=18", seconds=1)
            self.assertIn("ffmpeg", str(caught.exception))
            return
        target = engine.preview_burn(clip, subs, self.job(), lambda text: None,
                                     "FontSize=18", seconds=1)
        self.assertTrue(os.path.exists(target))
        info = probe(target)
        duration = float(info.get("format", {}).get("duration") or 0)
        self.assertGreater(duration, 0)
        self.assertLess(duration, 2.5, "the preview burned more than the seconds it was given")
        self.assertTrue(os.path.basename(target).endswith("_preview.mp4"))

    # ---- الفحص ----

    def test_engine_burn(self):
        check_member('family.burn', 'engine:burn', self.burn)

    def test_engine_burn_colors(self):
        check_member('family.burn', 'engine:burn_colors', self.burn_colors)

    def test_engine_burn_fonts(self):
        check_member('family.burn', 'engine:burn_fonts', self.burn_fonts)

    def test_engine_burn_positions(self):
        check_member('family.burn', 'engine:burn_positions', self.burn_positions)

    def test_engine_burn_style(self):
        check_member('family.burn', 'engine:burn_style', self.burn_style)

    def test_engine_font_for_srt(self):
        check_member('family.burn', 'engine:font_for_srt', self.font_for_srt)

    def test_engine_preview_burn(self):
        check_member('family.burn', 'engine:preview_burn', self.preview_burn)

    def test_engine_has_video_stream(self):
        check_member('family.burn', 'engine:has_video_stream', self.has_video_stream)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:burn', 'engine:burn_colors', 'engine:burn_fonts', 'engine:burn_positions', 'engine:burn_style', 'engine:font_for_srt', 'engine:has_video_stream', 'engine:preview_burn']), sorted(members('family.burn')))

if __name__ == "__main__":
    unittest.main()
