# -*- coding: utf-8 -*-
"""عائلة translate: الترجمة بتشتغل على المحرك اللي اتختار، وبتقول لما مفيش طريق.

الفحص بيمشي على كل عضو (10 أعضاء). الترجمة نفسها بتتقاس من غير ما تنزّل موديل:
طبقة المحرك بتتستبدل بواحدة بترجّع نص معروف، والباقي - التنضيف، الذاكرة،
إعادة التقطيع، الكتابة، ورسالة «مفيش طريق» - بيتنفّذ زي ما هو. اللي بيتأكد
عليه هو اللي الصف بيقوله: المحرك اللي اتختار هو اللي اشتغل، والناتج مكتوب،
ولما مفيش طريق البرنامج بيقوله بدل ما يطلع ملف زي الأصل.
"""
import os
import shutil
import struct
import tempfile
import unittest
import wave
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import translate as translate_layer  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.translate"]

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


class TranslateFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.out = os.path.join(self.home, "output")
        self.models = os.path.join(self.home, "models")
        os.makedirs(self.out, exist_ok=True)
        os.makedirs(self.models, exist_ok=True)
        self._real = (video_clean.OUT_DIR, video_clean.MODELS_DIR, video_clean.APP_DATA,
                      list(engine._TM_HANDLE))
        video_clean.OUT_DIR = self.out
        video_clean.MODELS_DIR = self.models
        video_clean.APP_DATA = os.path.join(self.home, "app")
        os.makedirs(video_clean.APP_DATA, exist_ok=True)
        engine._TM_HANDLE[:] = []
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.OUT_DIR, video_clean.MODELS_DIR, video_clean.APP_DATA,
         handles) = self._real
        for handle in list(engine._TM_HANDLE):
            if handle is not None:
                try:
                    handle.conn.close()
                except Exception:
                    pass
        engine._TM_HANDLE[:] = handles

    def source(self, name="episode.srt"):
        path = os.path.join(self.home, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(srt_text([(1.0, 2.0, ARABIC), (2.0, 3.0, "سطر تاني")]))
        return path

    # ---- الأعضاء ----

    def translate_file(self):
        path = self.source()
        seen = {}

        def fake_rows(models_dir, src, dst, rows, engine=None, progress=None, cancel=None, log=None):
            seen["engine"] = engine
            seen["pair"] = (src, dst)
            return [[row[0], row[1], "translated %d" % index]
                    for index, row in enumerate(rows)]

        with mock.patch.object(translate_layer, "translate_rows", fake_rows):
            target, count, blocked = engine.translate_file(path, "ar", "en", "google",
                                                          lambda *a: None, None)
        self.assertEqual(seen["engine"], "google", "a different engine ran than the one chosen")
        self.assertEqual(seen["pair"], ("ar", "en"))
        self.assertEqual(count, 2)
        self.assertEqual(blocked, 0)
        self.assertTrue(os.path.exists(target))
        self.assertTrue(target.endswith("_en.srt"))
        with open(target, encoding="utf-8") as handle:
            self.assertIn("translated", handle.read())

        # مفيش طريق: رسالة، ومفيش ملف نص-نص في الخرج
        before = sorted(os.listdir(self.out))
        other = self.source("second.srt")

        def no_route(*args, **kwargs):
            raise translate_layer.EngineError("no route from ar to fr")

        with mock.patch.object(translate_layer, "translate_rows", no_route):
            with self.assertRaises(Exception) as caught:
                engine.translate_file(other, "ar", "fr", "deepl", lambda *a: None, None)
        self.assertIn("no route", str(caught.exception))
        self.assertEqual(sorted(os.listdir(self.out)), before,
                         "a failed translation still left a file in the output folder")

    def translate_engines(self):
        choices = engine.translate_engines({})
        self.assertTrue(choices)
        keys = [key for _label, key in choices]
        self.assertEqual(len(keys), len(set(keys)), "the same engine is listed twice")
        self.assertIn("auto", keys)
        self.assertIn(engine.default_engine(), keys)

    def translate_has_route(self):
        self.assertTrue(engine.translate_has_route("ar", "en"))
        self.assertFalse(engine.translate_has_route("en", "fr"))
        self.assertFalse(engine.translate_has_route("ar", "ar"))

    def translate_languages(self):
        languages = engine.translate_languages()
        self.assertIn(("Arabic", "ar"), languages)
        codes = [code for _label, code in languages]
        self.assertEqual(len(codes), len(set(codes)))

    def translate_missing(self):
        missing = engine.translate_missing("ar", "en")
        self.assertEqual(missing, ["ar_en"])
        installed = os.path.join(self.models, "translate-ar_en")
        os.makedirs(os.path.join(installed, "model"), exist_ok=True)
        for name in ("model.bin",):
            with open(os.path.join(installed, "model", name), "wb") as handle:
                handle.write(b"x")
        with open(os.path.join(installed, "sentencepiece.model"), "wb") as handle:
            handle.write(b"x")
        self.assertEqual(engine.translate_missing("ar", "en"), [],
                         "a model that is on disk was still reported as missing")

    def translate_model_mb(self):
        self.assertEqual(engine.translate_model_mb([]), 0)
        one = engine.translate_model_mb(["ar_en"])
        two = engine.translate_model_mb(["en_ar"])
        self.assertGreater(one, 0)
        self.assertGreater(two, 0)
        self.assertEqual(engine.translate_model_mb(["ar_en", "en_ar"]), one + two)
        self.assertEqual(engine.translate_model_mb(["nonsense"]), 0)

    def online_engine(self):
        self.assertTrue(engine.online_engine("google"))
        self.assertTrue(engine.online_engine("deepl"))
        self.assertFalse(engine.online_engine("argos"))
        self.assertFalse(engine.online_engine(""))

    def default_engine(self):
        default = engine.default_engine()
        self.assertTrue(default)
        keys = [key for _label, key in engine.translate_engines({})]
        self.assertIn(default, keys)

    def new_job(self):
        job = engine.new_job()
        self.assertIn("cancel", job)
        self.assertIn("proc", job)
        self.assertFalse(job["cancel"].is_set())
        job["cancel"].set()
        self.assertTrue(job["cancel"].is_set())
        self.assertIsNone(job["proc"])

    def audio_peaks(self):
        path = os.path.join(self.home, "tone.wav")
        rate = 8000
        frames = b"".join(struct.pack("<h", int(12000 * __import__("math").sin(
            2 * 3.14159 * 440 * index / rate))) for index in range(rate // 2))
        with wave.open(path, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(frames)
        peaks = engine.audio_peaks(path, buckets=40)
        self.assertEqual(len(peaks), 40)
        self.assertTrue(all(0.0 <= value <= 1.0 for value in peaks))
        self.assertGreater(max(peaks), 0.5)
        self.assertEqual(engine.audio_peaks(os.path.join(self.home, "gone.wav")), [])

    # ---- الفحص ----

    def test_engine_translate_file(self):
        check_member('family.translate', 'engine:translate_file', self.translate_file)

    def test_engine_translate_engines(self):
        check_member('family.translate', 'engine:translate_engines', self.translate_engines)

    def test_engine_translate_has_route(self):
        check_member('family.translate', 'engine:translate_has_route', self.translate_has_route)

    def test_engine_translate_languages(self):
        check_member('family.translate', 'engine:translate_languages', self.translate_languages)

    def test_engine_translate_missing(self):
        check_member('family.translate', 'engine:translate_missing', self.translate_missing)

    def test_engine_translate_model_mb(self):
        check_member('family.translate', 'engine:translate_model_mb', self.translate_model_mb)

    def test_engine_online_engine(self):
        check_member('family.translate', 'engine:online_engine', self.online_engine)

    def test_engine_default_engine(self):
        check_member('family.translate', 'engine:default_engine', self.default_engine)

    def test_engine_new_job(self):
        check_member('family.translate', 'engine:new_job', self.new_job)

    def test_engine_audio_peaks(self):
        check_member('family.translate', 'engine:audio_peaks', self.audio_peaks)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        # أعضاء جت للعائلة من مراجعة التجميع وفحصها في ملف تاني بيتكتبوا هنا
        # بفحصهم، عشان الحارس يفضل بيسأل «كل عضو له فحص؟» مش «كل عضو في الملف ده؟»
        ELSEWHERE = {
            "ui-control:online_cb":
                "tests/test_capability_window_preflight.py::PreflightSwitchesTest::test_ui_control_online_cb",
        }

        def test_the_cases_cover_the_whole_family(self):
            import os
            for runner in self.ELSEWHERE.values():
                path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), runner.split('::')[0])
                self.assertTrue(os.path.isfile(path), 'the cited check file is missing: %s' % runner)
            self.assertEqual(sorted(['engine:audio_peaks', 'engine:default_engine', 'engine:new_job', 'engine:online_engine', 'engine:translate_engines', 'engine:translate_file', 'engine:translate_has_route', 'engine:translate_languages', 'engine:translate_missing', 'engine:translate_model_mb'] + sorted(self.ELSEWHERE)), sorted(members('family.translate')))

if __name__ == "__main__":
    unittest.main()
