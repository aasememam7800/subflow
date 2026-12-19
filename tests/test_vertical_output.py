"""Real FFmpeg coverage for the opt-in social crop and legacy burn."""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import delivery_qa
import subtitles
import vertical_output
import video_clean


REVIEW = json.loads((Path(__file__).parent / "fixtures" / "vertical_output_review.json").read_text(encoding="utf-8"))


class VerticalOutputTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        self.ffprobe = video_clean.tool_path("ffprobe")
        self.assertTrue(self.ffmpeg and self.ffprobe, "vertical export tests require FFmpeg/ffprobe")
        patch = mock.patch.multiple(video_clean, OUT_DIR=str(self.base / "output"),
                                    WORK_DIR=str(self.base / "work"))
        patch.start()
        self.addCleanup(patch.stop)
        self.srt = self.base / "caption's source.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nLook closely at the frame!\n",
                            encoding="utf-8")

    def _clip(self, *, audio=True, sar="1/1", duration=1):
        video = self.base / "wide clip.mp4"
        command = [self.ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                   f"color=c=0x183248:s=320x180:r=4:d={duration}"]
        if audio:
            command += ["-f", "lavfi", "-i", f"sine=r=44100:d={duration}", "-c:a", "aac"]
        command += ["-vf", f"drawbox=x=0:y=0:w=70:h=180:c=red:t=fill,setsar={sar}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)]
        subprocess.run(command, check=True, capture_output=True, timeout=60)
        return str(video)

    def _export(self, video, style, *, with_measurements=False):
        job = {"cancel": threading.Event(), "proc": None}
        result = video_clean.burn_vertical(video, str(self.srt), job, lambda _: None, style)
        return result[:3] if with_measurements else result[:2]

    def _probe(self, style):
        return vertical_output.CaptionFitProbe(
            self.ffmpeg, self.base, style, vertical_output.caption_layout(style),
            lambda args, **kw: subprocess.run(args, check=True, **kw))

    @staticmethod
    def _rails(probe, bounds):
        return probe.layout.left, vertical_output.WIDTH - probe.layout.right, bounds

    def _report(self, path, **kwargs):
        return delivery_qa.check_delivery(path, str(self.srt), ffmpeg=self.ffmpeg,
                                          ffprobe=self.ffprobe, **kwargs)

    def _legacy_export(self, video):
        job = {"cancel": threading.Event(), "proc": None}
        return video_clean.burn_subs(video, str(self.srt), job, lambda _: None)

    @staticmethod
    def _check(report, check_id):
        return next(item for item in report["checks"] if item["id"] == check_id)

    def _streams(self, path):
        probe = subprocess.run([self.ffprobe, "-v", "error", "-show_streams", "-of", "json", path],
                               check=True, capture_output=True, timeout=60)
        return json.loads(probe.stdout)["streams"]

    def _bounds(self, path, timestamp="0.25"):
        # On this dark fixture, white pixels come from the real rendered ASS
        # caption, not just its declared margins. Thick outlines may extend a
        # few additional pixels, kept off overlays by inset preset margins.
        pixels = subprocess.run([self.ffmpeg, "-v", "error", "-ss", timestamp, "-i", path,
                                 "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                check=True, capture_output=True, timeout=60).stdout
        width, height = vertical_output.WIDTH, vertical_output.HEIGHT
        self.assertEqual(len(pixels), width * height)
        points = [(n % width, n // width) for n, b in enumerate(pixels) if b > 205]
        self.assertGreater(len(points), 200, "no visible caption rendered")
        leftmost = min(x for x, _ in points)
        rightmost = max(x for x, _ in points)
        uppermost = min(y for _, y in points)
        lowermost = max(y for _, y in points)
        return leftmost, rightmost, uppermost, lowermost, len(points)

    def _wide_reference(self, font, size, rows):
        # Render the same caption, font, line breaks and vertical position,
        # with relaxed side margins. A bright-pixel deficit in the normal
        # export would detect a missing glyph, word or line for this fixture.
        ass = self.base / "reference.ass"
        subtitles.write_ass(ass, rows, font=font, size=size, outline=3, position="Bottom",
                            play_res=(1080, 1920), margins=(10, 10, 720),
                            literal=True, wrap_style=2)
        reference = str(self.base / "reference.mp4")
        subprocess.run([self.ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=0x183248:s=1080x1920:r=4:d=1", "-vf", "ass=reference.ass",
                        "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", reference],
                       cwd=self.base, check=True, capture_output=True, timeout=60)
        return self._bounds(reference)

    def test_platform_encodes_crop_and_draw_inside_safe_band(self):
        video = self._clip()
        original_srt = self.srt.read_bytes()
        # Expected visual anchors and reference font metrics are independent
        # of the preset code. Stay close to the anchor, not just inside a wide safe area.
        expected = {"tiktok": (540, 320, 760, 970, "Arial", 54),
                    "reels": (540, 245, 835, 977, "Segoe UI", 52),
                    "shorts": (473, 96, 850, 982, "Arial", 50)}
        for key, (center, left, right_edge, band_top, font, size) in expected.items():
            with self.subTest(platform=key):
                style = vertical_output.preset(key)
                path, rows = self._export(video, style)
                self.assertTrue(path.endswith(f"_{key}_9x16.mp4"))
                streams = self._streams(path)
                self.assertEqual([s["codec_name"] for s in streams], ["h264", "aac"])
                v, a = streams
                self.assertEqual((v["width"], v["height"], v["sample_aspect_ratio"], v["pix_fmt"]),
                                 (1080, 1920, "1:1", "yuv420p"))
                self.assertEqual((a["sample_rate"], a["channels"]), ("48000", 2))
                self.assertEqual(rows[0][:2], [0.0, 1.0])
                self.assertGreater(len(rows[0][2].splitlines()), 1)
                self.assertEqual(" ".join(rows[0][2].split()), "Look closely at the frame!")
                raw = Path(path).read_bytes()
                self.assertLess(raw.index(b"moov"), raw.index(b"mdat"))
                x1, x2, y1, y2, count = self._bounds(path)
                rx1, rx2, ry1, ry2, reference_count = self._wide_reference(font, size, rows)
                self.assertAlmostEqual(x2 - x1, rx2 - rx1, delta=2)
                self.assertAlmostEqual(y2 - y1, ry2 - ry1, delta=2)
                self.assertLess(abs(count - reference_count), reference_count * 0.04)
                self.assertAlmostEqual((x1 + x2) / 2, center, delta=6)
                self.assertGreaterEqual(x1, left)
                self.assertLess(x2, right_edge)
                self.assertGreaterEqual(y1, band_top)
                # Glyphs sit a few pixels inside the ASS baseline/descender
                # margin. A whole-line shift must not pass on containment alone.
                self.assertGreaterEqual(y2, 1180)
                self.assertLess(y2, 1200)
                # At the left edge, red from the cropped-away side would
                # register a much higher red channel than blue.
                pixel = subprocess.run([self.ffmpeg, "-v", "error", "-i", path,
                                        "-vf", "crop=2:2:0:0", "-frames:v", "1",
                                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                       check=True, capture_output=True, timeout=60).stdout
                self.assertLess(pixel[0], pixel[2])
        self.assertEqual(self.srt.read_bytes(), original_srt)

    def test_anamorphic_silent_clip_and_top_placement(self):
        subtitles.write_srt(self.srt, [(0.0, 0.5, "Look closely at the frame!"),
                                       (0.5, 1.0, "Go now.")], newline="\n")
        path, rows = self._export(self._clip(audio=False, sar="4/3"),
                                  {**vertical_output.preset("shorts"), "position": "Top"})
        v, = self._streams(path)
        self.assertEqual((v["width"], v["height"], v["sample_aspect_ratio"]), (1080, 1920, "1:1"))
        self.assertEqual([row[:2] for row in rows], [[0.0, 0.5], [0.5, 1.0]])
        widths = []
        for time in ("0.25", "0.75"):
            with self.subTest(time=time):
                x1, x2, y1, y2, _count = self._bounds(path, time)
                self.assertAlmostEqual((x1 + x2) / 2, 473, delta=6)
                self.assertGreaterEqual(x1, 96)
                self.assertLess(x2, 850)
                self.assertGreaterEqual(y1, 325)  # Minimum Top edge clearance.
                self.assertLess(y1, 345)          # And close to that anchor.
                self.assertLess(y2, 543)          # Inside the independently expected top band.
                widths.append(x2 - x1)
        # The second cue is much shorter. Checking the width change proves
        # the second frame contains the new cue rather than a stale first one.
        self.assertGreater(widths[0] - widths[1], 40)

    def test_horizontal_keeps_dimensions_and_audio_behavior(self):
        job = {"cancel": threading.Event(), "proc": None}
        path = video_clean.burn_subs(self._clip(), str(self.srt), job, lambda _: None)
        self.assertTrue(path.endswith("_subtitled.mp4"))
        v, a = self._streams(path)
        self.assertEqual((v["width"], v["height"]), (320, 180))
        self.assertEqual((a["sample_rate"], a["channels"]), ("44100", 1))

    def test_cancel_removes_partial_output_and_temporary_ass(self):
        video = self._clip()
        temp_paths = []

        real_run = video_clean.run_cmd

        def cancel(cmd, job, cwd, **kwargs):
            if "-c:v" not in cmd:
                return real_run(cmd, job, cwd=cwd, **kwargs)
            temp_paths.append(Path(cwd))
            self.assertTrue((Path(cwd) / "captions.ass").is_file())
            Path(cmd[-1]).write_bytes(b"partial video")
            raise video_clean.Cancelled()

        with mock.patch.object(video_clean, "run_cmd", side_effect=cancel):
            with self.assertRaises(video_clean.Cancelled):
                self._export(video, vertical_output.preset("tiktok"))
        self.assertEqual(list((self.base / "output").iterdir()), [])
        self.assertFalse(temp_paths[0].exists())

    def test_rewrap_preserves_cue_times_and_strips_position_overrides(self):
        self.srt.write_text("1\n00:00:00,100 --> 00:00:01,200\n{\\an8}One short line then another line.\n\n"
                            "2\n00:00:01,500 --> 00:00:03,000\nهذا نص (123)\n",
                            encoding="utf-8")
        style = {**vertical_output.preset("reels"), "line_length": 13}
        layout = vertical_output.caption_layout(style)
        measure = vertical_output.CaptionFitProbe(self.ffmpeg, self.base, style, layout,
                                                  lambda args, **kw: subprocess.run(args, check=True, **kw))
        rows = vertical_output.prepared_rows(self.srt, layout, measure)
        self.assertEqual([row[:2] for row in rows], [[0.1, 1.2], [1.5, 3.0]])
        self.assertEqual(" ".join(rows[0][2].split()), "One short line then another line.")
        self.assertTrue(all(len(line) <= 13 for line in rows[0][2].splitlines()))
        self.assertTrue(rows[1][2].endswith("\u200f"))

    def test_oversized_caption_fails_before_an_unusable_file_is_written(self):
        video = self._clip()
        for text in ("W" * 16, "W" * 60, "too much text " * 24):
            with self.subTest(text=text):
                self.srt.write_text(f"1\n00:00:00,000 --> 00:00:01,000\n{text}\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "1"):
                    self._export(video, vertical_output.preset("tiktok"))
                self.assertFalse((self.base / "output").exists())

    def test_exact_arabic_caption_keeps_its_number_on_one_line(self):
        cue = "خليك جوّه الكادر (123)"
        subtitles.write_srt(self.srt, [(0, 1, cue)], newline="\n")
        path, rows = self._export(self._clip(), vertical_output.preset("tiktok"))
        self.assertEqual(rows[0][2].rstrip(subtitles.RLM), cue)
        x1, x2, y1, y2, _count = self._bounds(path)
        self.assertGreaterEqual(x1, 320)
        self.assertLess(x2, 760)
        self.assertLess(y2 - y1, 65)
        self.assertEqual(subtitles.vertical_line_length(cue, "arabic"), 16)

    def test_long_arabic_cue_wraps_into_two_measured_lines_inside_the_rails(self):
        first, second = "خليك جوّه الكادر (123)", "وبعدها بصّ قدامك"
        subtitles.write_srt(self.srt, [(0, 1, first + " " + second)], newline="\n")
        try:
            path, rows = self._export(self._clip(), vertical_output.preset("tiktok"))
        except vertical_output.CaptionFitError as error:
            self.fail(f"The shaped two-line cue should fit: {error}")
        self.assertEqual([line.rstrip(subtitles.RLM) for line in rows[0][2].splitlines()], [first, second])
        x1, x2, y1, y2, _count = self._bounds(path)
        self.assertGreaterEqual(x1, 320)
        self.assertLess(x2, 760)
        self.assertGreater(y2 - y1, 65)
        self.assertGreaterEqual(y1, 970)
        self.assertLess(y2, 1200)

    def test_reviewer_korean_tiktok_cue_compacts_without_splitting_words(self):
        fixture = REVIEW["korean_tiktok"]
        style = vertical_output.preset("tiktok")
        probe = self._probe(style)
        self.assertEqual(probe.layout.ass_margins, tuple(fixture["style"][f"Margin{edge}"] for edge in "LRV"))
        self.assertEqual(probe.layout.size, fixture["style"]["FontSize"])
        self.assertEqual(probe(fixture["reviewer_lines"]), dict.fromkeys(fixture["reviewer_lines"], True))
        subtitles.write_srt(self.srt, [(0, 3.8, fixture["cue"])], newline="\n")
        path, rows, bounds = self._export(self._clip(duration=4), style, with_measurements=True)
        self.assertEqual(len(rows[0][2].splitlines()), 3)
        self.assertEqual(rows[0][2].split(), fixture["cue"].split())
        x1, x2, y1, y2, _count = self._bounds(path)
        self.assertGreaterEqual(x1, 320)
        self.assertLess(x2, 760)
        self.assertGreaterEqual(y1, 970)
        self.assertLess(y2, 1200)
        rail = delivery_qa.check_caption_rails(rows, self._rails(probe, bounds))
        self.assertEqual((rail["severity"], rail["status"]), (delivery_qa.HARD, delivery_qa.PASS))

    def test_long_shorts_word_passes_while_real_overflow_still_fails_both_gates(self):
        fixture = REVIEW["english_shorts"]
        style = vertical_output.preset("shorts")
        probe = self._probe(style)
        self.assertEqual(probe.layout.ass_margins, tuple(fixture["style"][f"Margin{edge}"] for edge in "LRV"))
        self.assertEqual((style["font_name"], probe.layout.size),
                         (fixture["style"]["FontName"], fixture["style"]["FontSize"]))
        clip = self._clip(duration=4)
        subtitles.write_srt(self.srt, [(0, 3.8, fixture["cue"])], newline="\n")
        passed, rows, bounds = self._export(clip, style, with_measurements=True)
        self.assertEqual(rows[0][2].split(), fixture["cue"].split())
        self.assertIn(fixture["word"], bounds)  # This indivisible word exceeds the target.
        self.assertGreater(len(fixture["word"]), style["line_length"])
        vertical = self._report(passed, rendered_rows=rows, rendered_rails=self._rails(probe, bounds))
        self.assertEqual(vertical["verdict"], delivery_qa.VERDICT_PASS)
        self.assertEqual(self._check(vertical, "caption_rails")["severity"], delivery_qa.HARD)
        no_measurement = self._report(passed, rendered_rows=rows, rendered_rails=self._rails(probe, {}))
        self.assertEqual(self._check(no_measurement, "caption_rails")["status"], delivery_qa.UNVERIFIED)
        self.assertEqual(no_measurement["verdict"], delivery_qa.VERDICT_UNVERIFIED)
        horizontal = self._report(self._legacy_export(clip))
        self.assertEqual(horizontal["verdict"], delivery_qa.VERDICT_PASS)
        self.assertEqual(self._check(horizontal, "chars_per_line")["severity"], delivery_qa.HARD)

        overflow = "W" * 43
        oversize = [[0.0, 3.8, overflow]]
        subtitles.write_srt(self.srt, oversize, newline="\n")
        self.assertEqual(probe([overflow]), {overflow: False})
        x1, x2 = probe.bounds[overflow]
        self.assertGreater(x2 - x1, 754)  # Measured ink, not a guessed character width.
        with self.assertRaises(vertical_output.CaptionFitError):
            self._export(clip, style)
        # Feed the true overflow measurement to QA independently: it must
        # fail even if a future caller ever bypasses the export preflight.
        vertical = self._report(passed, rendered_rows=oversize, rendered_rails=self._rails(probe, probe.bounds))
        rule = self._check(vertical, "caption_rails")
        self.assertEqual((rule["severity"], rule["status"], rule["cues"]),
                         (delivery_qa.HARD, delivery_qa.FAIL, [1]))
        horizontal = self._report(self._legacy_export(clip))
        rule = self._check(horizontal, "chars_per_line")
        self.assertEqual((rule["severity"], rule["status"], rule["cues"]),
                         (delivery_qa.HARD, delivery_qa.FAIL, [1]))

    def test_positioning_only_cue_is_dropped_but_empty_qa_stays_hard(self):
        style = vertical_output.preset("tiktok")
        raw_rows = [[0.0, 1.0, REVIEW["positioning_only"]], [1.3, 3.8, "خليك جوّه الكادر (123)"]]
        subtitles.write_srt(self.srt, raw_rows, newline="\n")
        clip = self._clip(duration=4)
        # Match the reviewer's simulated parsed rows, independent of whether
        # a particular subtitle reader strips overrides on its own.
        with mock.patch.object(subtitles, "read_subs", return_value=raw_rows):
            path, rows, bounds = self._export(clip, style, with_measurements=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:2], [1.3, 3.8])
        self.assertEqual(rows[0][2].rstrip(subtitles.RLM), raw_rows[1][2])
        rails = self._rails(self._probe(style), bounds)
        report = self._report(path, rendered_rows=rows, rendered_rails=rails)
        self.assertEqual((report["cues"], report["verdict"]), (1, delivery_qa.VERDICT_PASS))
        invalid = self._report(path, rendered_rows=[[0.0, 1.0, ""], *rows], rendered_rails=rails)
        empty = self._check(invalid, "empty")
        self.assertEqual((empty["severity"], empty["status"], empty["cues"]),
                         (delivery_qa.HARD, delivery_qa.FAIL, [1]))
        self.assertEqual(invalid["verdict"], delivery_qa.VERDICT_FAIL)
