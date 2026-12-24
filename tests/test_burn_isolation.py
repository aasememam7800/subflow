# -*- coding: utf-8 -*-
"""الحرق ما يمسحش شغل التفريغ: كل واحد ليه فولدره في work."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

# على صندوق لينكس tkinter مش مسطّب، وvideo_clean بيسحبه: البديل ده بيخلي
# الاستيراد يعدّي، وعلى ويندوز (tkinter موجود) مش بيعمل حاجة
import tkstub  # noqa: E402

tkstub.install()

import video_clean


class BurnIsolation(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)

    def _video(self):
        """فيديو صغير بيتولّد هنا: الاختبار ما يعتمدش على ملف على جهاز واحد بعينه."""
        ffmpeg = video_clean.tool_path("ffmpeg")
        if not ffmpeg:
            self.skipTest("needs ffmpeg")
        target = os.path.join(self.home, "clip.mp4")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", target], check=True)
        return target

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def test_a_burn_keeps_the_transcription_files(self):
        audio = os.path.join(video_clean.WORK_DIR, "audio.wav")
        speech = os.path.join(video_clean.WORK_DIR, "speech_clean.wav")
        sep = os.path.join(video_clean.WORK_DIR, "sep")
        os.makedirs(sep, exist_ok=True)
        for path in (audio, speech, os.path.join(sep, "vocals.wav")):
            with open(path, "wb") as handle:
                handle.write(b"transcription audio")
        srt = os.path.join(self.home, "a.srt")
        with io.open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n")
        job = {"cancel": threading.Event(), "proc": None}
        made = video_clean.burn_subs(self._video(), srt, job, lambda text: None)
        self.assertTrue(os.path.exists(made))
        self.assertTrue(os.path.exists(audio), "the burn deleted the transcription's audio.wav")
        self.assertTrue(os.path.exists(speech), "the burn deleted speech_clean.wav")
        self.assertTrue(os.path.exists(os.path.join(sep, "vocals.wav")),
                        "the burn deleted the music separation folder")
        self.assertFalse(os.path.exists(os.path.join(video_clean.WORK_DIR, "burn")),
                         "the burn did not clean up after itself")

    # ---------- الإلغاء ما يسيبش ملف ناقص بالاسم النهائي ----------
    def _srt(self):
        srt = os.path.join(self.home, "a.srt")
        with io.open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n")
        return srt

    def _fake_half_written_run(self, suffix):
        """بيسيب ملف ناقص زي ffmpeg ما بيسيب، وبعدين يرمي Cancelled."""
        real = video_clean.run_cmd

        def run(cmd, job=None, **kwargs):
            target = str(cmd[-1])
            if target.endswith(suffix):
                with open(target, "wb") as handle:
                    handle.write(b"\0" * 4096)
                raise video_clean.Cancelled()
            return real(cmd, job=job, **kwargs)

        video_clean.run_cmd = run
        self.addCleanup(lambda: setattr(video_clean, "run_cmd", real))

    def test_a_cancelled_burn_leaves_nothing_under_the_finished_name(self):
        """الإلغاء وسط الحرق كان بيسيب mp4 ناقص اسمه زي الناتج الجاهز بالظبط.

        المشكلة الأوسخ: الحرق الجاي كان بياخد اسم _subtitled_2.mp4 عشان unique_path
        شايف الاسم القديم، فالملف الناقص يفضل جنبه ويبان كأنه نتيجة.
        """
        job = {"cancel": threading.Event(), "proc": None}
        self._fake_half_written_run("_subtitled.mp4")
        with self.assertRaises(video_clean.Cancelled):
            video_clean.burn_subs(self._video(), self._srt(), job, lambda text: None)
        left = sorted(os.listdir(video_clean.OUT_DIR))
        self.assertEqual(left, [], "a cancelled burn left %r in the output folder" % left)

    def test_a_cancelled_clean_video_leaves_nothing_under_the_finished_name(self):
        """نفس القاعدة في خطوة «الفيديو المنضّف»: mp4 ناقص مش ناتج."""
        import types
        import json

        class FakeSegment:
            start = 0.0
            end = 1.0
            text = "hello"

        class FakeModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, path, **kwargs):
                info = types.SimpleNamespace(duration=2.0, language="en",
                                             language_probability=0.9)
                return [FakeSegment()], info

        fake = types.SimpleNamespace(WhisperModel=FakeModel)
        real_module = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real_module)
                        if real_module is not None else sys.modules.pop("faster_whisper", None))
        settings = {"quality": "small", "device": "cpu", "language": "auto",
                    "clean_video": True, "demucs": False, "word_times": False}
        self._fake_half_written_run("_clean.mp4")
        job = {"cancel": threading.Event(), "proc": None}
        with self.assertRaises(video_clean.Cancelled):
            video_clean.process_one(self._video(), settings, job,
                                    lambda text: None, lambda *args: None)
        left = sorted(os.listdir(video_clean.OUT_DIR))
        self.assertEqual(left, [], "a cancelled clean-video step left %r" % left)

    def test_clean_video_keeps_stereo_44100_with_denoise(self):
        ffprobe = video_clean.tool_path("ffprobe")
        if not ffprobe:
            self.skipTest("needs ffprobe")
        video = self._video()
        work = video_clean.WORK_DIR
        vocals = os.path.join(work, "sep", "htdemucs", "audio", "vocals.wav")

        def copy_stem(args):
            # Stand in for the optional model only. Extraction, filtering, and
            # MP4 export below use real ffmpeg; no model download needed in CI.
            script = ("import os,shutil,sys;"
                      "os.makedirs(os.path.dirname(sys.argv[2]),exist_ok=True);"
                      "shutil.copyfile(sys.argv[1],sys.argv[2])")
            return [sys.executable, "-c", script, args[-1], vocals]

        class BeforeWhisper(Exception):
            pass

        def stop_before_transcription(status):
            if status[0] == "Loading the transcription model (first time it downloads)":
                raise BeforeWhisper()

        for separate in (False, True):
            with self.subTest(demucs=separate):
                shutil.rmtree(work, ignore_errors=True)
                shutil.rmtree(video_clean.OUT_DIR, ignore_errors=True)
                settings = video_clean.load_settings()
                settings.update(denoise=True, demucs=separate, clean_video=True)
                job = {"cancel": threading.Event(), "proc": None}
                with mock.patch.object(video_clean, "demucs_available", return_value=True), \
                        mock.patch.object(video_clean, "demucs_command", side_effect=copy_stem):
                    with self.assertRaises(BeforeWhisper):
                        video_clean.process_one(video, settings, job,
                                                stop_before_transcription, lambda *args: None)
                # A fallback to unfiltered extraction also exports stereo, so
                # confirm that the filter produced a file.
                denoised = os.path.join(work, "speech_clean.wav")
                self.assertGreater(os.path.getsize(denoised), 1000)
                if separate:
                    self.assertTrue(os.path.isfile(vocals))
                clean = os.path.join(video_clean.OUT_DIR, "clip_clean.mp4")
                result = subprocess.run(
                    [ffprobe, "-v", "error", "-select_streams", "a:0",
                     "-show_entries", "stream=codec_name,sample_rate,channels",
                     "-of", "json", clean], check=True, capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout)["streams"],
                                 [{"codec_name": "aac", "sample_rate": "44100", "channels": 2}])

    def test_a_cancelled_separation_leaves_nothing_to_reuse(self):
        """الإلغاء وسط فصل الموسيقى كان بيسيب vocals ناقص، والكاش بيتاخده بعدها كامل.

        cache.json بيتكتب بعد استخراج الصوت وقبل الفصل، فالمحاولة الجاية لنفس الفيديو
        كانت بتشوف reused=True وvocals موجود، وتفرّغ نص الصوت وتطلع ترجمة ناقصة
        شكلها سليم. الحل: الفصل الملغي بيمسح فولدره قبل ما يرمي Cancelled.
        """
        real_available = video_clean.demucs_available
        real_command = video_clean.demucs_command
        # الفولدر اللي المحرك بيديه لـdemucs (-o)، مش مسار ثابت في الاختبار:
        # التشغيل بقى ليه فولدره، والاختبار بيسأل المحرك هو فين بدل ما يفترض.
        asked = {}
        writer = ("import os,sys,time;"
                  "p=os.path.join(sys.argv[1],'htdemucs','audio');"
                  "os.makedirs(p,exist_ok=True);"
                  "open(os.path.join(p,'vocals.wav'),'wb').write(b'x'*1000);"
                  "time.sleep(30)")

        def fake_demucs(args):
            asked["dir"] = args[args.index("-o") + 1]
            return [sys.executable, "-c", writer, asked["dir"]]

        video_clean.demucs_available = lambda: True
        video_clean.demucs_command = fake_demucs
        self.addCleanup(lambda: setattr(video_clean, "demucs_available", real_available))
        self.addCleanup(lambda: setattr(video_clean, "demucs_command", real_command))

        settings = {"quality": "small", "device": "cpu", "language": "auto", "demucs": True,
                    "clean_video": False, "audio_only": False, "denoise": False,
                    "word_times": False}
        job = {"cancel": threading.Event(), "proc": None}
        seen = {}

        def work():
            try:
                video_clean.process_one(self._video(), settings, job,
                                        lambda text: None, lambda *args: None)
            except video_clean.Cancelled:
                seen["cancelled"] = True
            except Exception as error:
                seen["error"] = repr(error)

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        # 45 ثانية: بعض بيئات الـCI بطيئة في استخراج الصوت قبل الفصل
        deadline = time.time() + 45

        def vocals_now():
            folder = asked.get("dir")
            return os.path.join(folder, "htdemucs", "audio", "vocals.wav") if folder else ""

        while (time.time() < deadline and not (vocals_now() and os.path.exists(vocals_now()))
               and not seen and thread.is_alive()):
            time.sleep(0.05)
        vocals = vocals_now()
        if not (vocals and os.path.exists(vocals)):
            # خطأ حقيقي في المحرك لازم يفشل، مش يتخطى
            if seen.get("error"):
                self.fail("the engine failed before the separation step: %s" % seen["error"])
            if seen.get("cancelled"):
                self.fail("the run was cancelled before the fake separation wrote anything")
            self.skipTest("this environment never reached the separation step "
                          "(no partial vocals file; thread alive=%s)" % thread.is_alive())
        job["cancel"].set()
        thread.join(30)
        self.assertTrue(seen.get("cancelled"), seen)
        self.assertFalse(os.path.exists(vocals),
                         "a cancelled separation left a partial vocals.wav to be reused")
        self.assertFalse(os.path.isdir(asked["dir"]),
                         "the cancelled separation left its folder")

    def test_source_demucs_child_seeds_the_shift_and_forwards_arguments(self):
        import random

        pkg = os.path.join(self.home, "demucs")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "__init__.py"), "w", encoding="utf-8"):
            pass
        with open(os.path.join(pkg, "__main__.py"), "w", encoding="utf-8") as handle:
            handle.write("import random,sys\nprint(random.randint(0,22050), *sys.argv[1:])\n")
        env = dict(os.environ, PYTHONPATH=self.home)
        args = ["--two-stems=vocals", "a clip.wav"]
        cmd = video_clean.demucs_command(args)
        expected = "%d %s" % (random.Random(video_clean.DEMUCS_SHIFT_SEED).randint(0, 22050),
                              " ".join(args))
        for _ in range(2):
            self.assertEqual(subprocess.check_output(cmd, text=True, env=env).strip(), expected)

    def test_the_cache_says_demucs_done_only_after_a_finished_separation(self):
        """العلم هو اللي بيمنع إعادة استخدام vocals ناقص من مسار مش إلغاء.

        الإلغاء بيمسح الفولدر بنفسه، لكن الفشل العادي (demucs بيرمي) وقتل العملية
        من بره (Task Manager / انقطاع كهربا) مالهمش handler، فالحكم لازم يبقى في
        الكاش: العلم بيتكتب بعد نجاح الفصل بس.
        """
        import types

        real_available = video_clean.demucs_available
        real_command = video_clean.demucs_command
        # الكاش بيرجع للمسار الثابت بعد المحاولة الفاشلة (عشان اللي بعدها تكمّل
        # منه)، فالسؤال هنا هو: الفصل الناجح بيكتب العلم فين؟
        cache_file = os.path.join(video_clean.WORK_DIR, "cache.json")

        def fake_demucs(fail):
            def command(args):
                script = ("import os,sys;"
                          "p=os.path.join(sys.argv[1],'htdemucs','audio');"
                          "os.makedirs(p,exist_ok=True);"
                          "open(os.path.join(p,'vocals.wav'),'wb').write(b'x'*1000);"
                          "sys.exit(%d)" % (1 if fail else 0))
                return [sys.executable, "-c", script, args[args.index("-o") + 1]]
            return command

        class FakeModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, path, **kwargs):
                # Simulate a real failure after extraction so the cache stays
                # available. An empty transcript is now a successful outcome.
                raise RuntimeError("test: transcription interrupted")

        real_module = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeModel)
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real_module)
                        if real_module is not None else sys.modules.pop("faster_whisper", None))
        video_clean.demucs_available = lambda: True
        self.addCleanup(lambda: setattr(video_clean, "demucs_available", real_available))
        self.addCleanup(lambda: setattr(video_clean, "demucs_command", real_command))

        settings = {"quality": "small", "device": "cpu", "language": "auto", "demucs": True,
                    "clean_video": False, "audio_only": False, "denoise": False,
                    "word_times": False}
        video = self._video()

        # فشل بعد ما كتب نص الملف: العلم ما يتكتبش
        video_clean.demucs_command = fake_demucs(True)
        with self.assertRaises(RuntimeError):
            video_clean.process_one(video, settings, {"cancel": threading.Event(), "proc": None},
                                    lambda text: None, lambda *args: None)
        with io.open(cache_file, encoding="utf-8") as handle:
            self.assertNotIn("demucs_done", json.load(handle),
                             "a failed separation marked itself as done")

        # نجاح: العلم بيتكتب
        video_clean.demucs_command = fake_demucs(False)
        with self.assertRaises(RuntimeError):
            video_clean.process_one(video, settings, {"cancel": threading.Event(), "proc": None},
                                    lambda text: None, lambda *args: None)
        with io.open(cache_file, encoding="utf-8") as handle:
            cache = json.load(handle)
            self.assertTrue(cache.get("demucs_done"),
                            "a finished separation did not mark the cache")
            self.assertEqual(cache.get("demucs_shift_seed"), video_clean.DEMUCS_SHIFT_SEED)

    def test_a_missing_demucs_does_not_rewrite_the_users_preference(self):
        """الأداة مش موجودة: الرن ده يمشي من غير فصل، واختيار المستخدم يفضل زي ما هو.

        process_one كان بيكتب settings["demucs"] = False في القاموس اللي جاله،
        فأول حفظ بعد كده كان بيمسح اختيار المستخدم من غير ما حد يطلب.
        """
        import types

        class FakeSegment:
            start = 0.0
            end = 1.0
            text = "hello"

        class FakeModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, path, **kwargs):
                info = types.SimpleNamespace(duration=2.0, language="en",
                                             language_probability=0.9)
                return [FakeSegment()], info

        real_module = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeModel)
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real_module)
                        if real_module is not None else sys.modules.pop("faster_whisper", None))
        real_available = video_clean.demucs_available
        video_clean.demucs_available = lambda: False
        self.addCleanup(lambda: setattr(video_clean, "demucs_available", real_available))

        settings = {"quality": "small", "device": "cpu", "language": "auto", "demucs": True,
                    "clean_video": False, "audio_only": False, "denoise": False,
                    "word_times": False}
        statuses = []
        try:
            video_clean.process_one(self._video(), settings,
                                    {"cancel": threading.Event(), "proc": None},
                                    statuses.append, lambda *args: None)
        except Exception:
            pass
        self.assertTrue(settings["demucs"],
                        "a run without the tool turned the user's preference off")
        said = " ".join(str(item) for item in statuses)
        self.assertTrue("without it" in said or "\u0645\u0634 \u0645\u062a\u0633\u0637\u0651\u0628" in said,
                        "the fallback was not visible to the user: %r" % statuses)


class PreviewBurnHasItsOwnFolder(BurnIsolation):
    """المعاينة كانت بتاخد `WORK_DIR/burn` الثابت، فمعاينتين في نفس الوقت
    واحدة بتشيل فولدر التانية. الاختبار بيسأل سؤال واحد: اتنين معاينات
    شغالين في نفس اللحظة، هل ليهم نفس المكان ولا لأ.
    """

    def test_two_previews_at_once_do_not_share_a_folder(self):
        import engine

        seen = {}
        barrier = threading.Barrier(2, timeout=30)

        def fake_run_cmd(command, job, cwd=None):
            # الاتنين واقفين هنا في نفس الوقت: ده اللي بيخلي السؤال عن
            # التشارك سؤال حقيقي مش تخمين.
            barrier.wait()
            seen[cwd] = os.path.isdir(cwd)
            return 0

        def fake_write_srt(srt, destination, top=False):
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with open(destination, "w", encoding="utf-8") as handle:
                handle.write("WEBVTT\n")

        video = self._video()
        srt = os.path.join(self.home, "subs.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n")

        results, errors = [], []

        def run():
            try:
                results.append(engine._preview_burn_source(video, srt, None, None, None, False, 2))
            except BaseException as error:  # noqa: BLE001 - the test reports it
                errors.append(error)

        with mock.patch.object(engine._vc, "tool_path", return_value="/bin/true"), \
                mock.patch.object(engine._vc, "has_video_stream", return_value=True), \
                mock.patch.object(engine._vc, "write_burnable_srt", side_effect=fake_write_srt), \
                mock.patch.object(engine._vc, "run_cmd", side_effect=fake_run_cmd), \
                mock.patch.object(engine._vc, "unique_path", side_effect=lambda path: path):
            threads = [threading.Thread(target=run) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)

        self.assertEqual([], errors)
        self.assertEqual(2, len(set(seen)),
                         "the two previews shared a folder: both ran in %r" % (list(seen),))
        self.assertEqual(2, len(seen), "both previews should have run ffmpeg once each")
        self.assertTrue(all(seen.values()), "a preview ran in a folder that was not there: %r" % (seen,))
        self.assertEqual(2, len(results))


if __name__ == "__main__":
    unittest.main()
