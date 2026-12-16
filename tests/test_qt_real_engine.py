# -*- coding: utf-8 -*-
"""الواجهة الجديدة فوق المحرك الحقيقي (video_clean) من غير ffmpeg: لازم تفشل بشكل نضيف وتفضل شغالة."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

try:
    from PySide6 import QtWidgets
    import engine
    HAVE = True
    WHY = ""
except Exception as error:  # pragma: no cover
    HAVE, WHY = False, str(error)


MEDIA = [""]


def media():
    """فيديو اختبار صغير: بيتولّد هنا بدل ما الاختبارات تعتمد على ملف على جهاز واحد."""
    if MEDIA[0] and os.path.exists(MEDIA[0]):
        return MEDIA[0]
    import video_clean
    ffmpeg = video_clean.tool_path("ffmpeg")
    if not ffmpeg:
        return ""
    target = os.path.join(tempfile.mkdtemp(), "clip.mp4")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", target], check=True)
    MEDIA[0] = target
    return target


@unittest.skipUnless(HAVE, "needs PySide6 + the real engine: %s" % WHY)
class RealEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("ar")

    def setUp(self):
        # LAST_DETECTED عالمي في video_clean وبيفضل من اختبار لاختبار. من غير
        # التصفير ده، auto_after بيعتمد على ترتيب التشغيل: لو اللغة اللي فاضلة
        # "en" (نفس لغة الهدف) الترجمة بتتخطى والاختبار بيفشل من غير سبب واضح.
        import video_clean
        self._last_detected = getattr(video_clean, "LAST_DETECTED", "")
        video_clean.LAST_DETECTED = ""
        self.addCleanup(setattr, video_clean, "LAST_DETECTED", self._last_detected)

    def test_facade_exposes_what_the_ui_needs(self):
        for name in ("APP_VERSION", "Cancelled", "QUALITIES", "DEVICES", "LANGUAGES", "INPUT_EXTS",
                     "new_job", "process_one", "friendly_error", "log", "log_exception", "start_log",
                     "run_log_path", "logs_dir", "output_dir", "load_settings", "save_settings",
                     "claim_session", "open_folder", "reveal", "run_cli_mode",
                     "translate_languages", "translate_engines", "default_engine", "configure_keys",
                     "translate_missing", "translate_model_mb", "install_model", "translate_file",
                     "friendly_engine_error", "download_reason", "burn_colors", "burn_positions",
                     "burn_fonts", "burn_style", "burn", "font_for_srt"):
            self.assertTrue(hasattr(engine, name), name)
        job = engine.new_job()
        self.assertFalse(job["cancel"].is_set())
        self.assertFalse(engine.run_cli_mode(["SubFlow.exe"]))     # تشغيل عادي: مفيش وضع أداة

    def test_the_real_window_builds_and_every_page_is_ready(self):
        """النافذة الحقيقية على المحرك الحقيقي: بتبني من غير استثناء.

        ولا اختبار كان بيبني صفحة الإعدادات الحقيقية، فغلطة نطاق في سطر واحد
        (`for label, code in ...` جوّه SettingsPage) وصلت للـpush والنافذة ما كانتش
        بتفتح خالص. الاختبار ده بيمنع تكرارها.
        """
        import video_clean
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        home = tempfile.mkdtemp()
        old = (video_clean.APP_DATA, video_clean.OUT_DIR, video_clean.WORK_DIR,
               video_clean.LOGS_DIR, video_clean.SETTINGS_PATH)
        video_clean.APP_DATA = home
        video_clean.OUT_DIR = os.path.join(home, "output")
        video_clean.WORK_DIR = os.path.join(home, "work")
        video_clean.LOGS_DIR = os.path.join(home, "logs")
        video_clean.SETTINGS_PATH = os.path.join(home, "settings.json")
        self.addCleanup(lambda: (setattr(video_clean, "APP_DATA", old[0]),
                                 setattr(video_clean, "OUT_DIR", old[1]),
                                 setattr(video_clean, "WORK_DIR", old[2]),
                                 setattr(video_clean, "LOGS_DIR", old[3]),
                                 setattr(video_clean, "SETTINGS_PATH", old[4])))
        engine.start_log()
        settings = engine.load_settings()
        theme.apply(self.app, False)
        window = MainWindow(engine, settings)          # هنا كان الانهيار
        self.addCleanup(window.close)
        prefs = window.prefs
        self.assertGreater(prefs.lang_box.count(), 0)
        self.assertTrue(prefs.title.text())
        self.assertGreater(prefs.font_box.count(), 0)
        # قايمة المحركات في صفحة الترجمة لازم تطابق المحرك نفسه
        names = [window.translate.engine_box.itemData(index)
                 for index in range(window.translate.engine_box.count())]
        self.assertEqual(names[0], "auto")
        self.assertIn(engine.default_engine(), names)

    def test_missing_ffmpeg_fails_cleanly_and_ui_recovers(self):
        import video_clean
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        from test_qt import wait_until
        home = tempfile.mkdtemp()
        old = (video_clean.APP_DATA, video_clean.OUT_DIR, video_clean.WORK_DIR, video_clean.LOGS_DIR,
               video_clean.SETTINGS_PATH)
        video_clean.APP_DATA = home
        video_clean.OUT_DIR = os.path.join(home, "output")
        video_clean.WORK_DIR = os.path.join(home, "work")
        video_clean.LOGS_DIR = os.path.join(home, "logs")
        video_clean.SETTINGS_PATH = os.path.join(home, "settings.json")
        self.addCleanup(lambda: (setattr(video_clean, "APP_DATA", old[0]), setattr(video_clean, "OUT_DIR", old[1]),
                                 setattr(video_clean, "WORK_DIR", old[2]), setattr(video_clean, "LOGS_DIR", old[3]),
                                 setattr(video_clean, "SETTINGS_PATH", old[4])))
        original_tool = video_clean.tool_path
        video_clean.tool_path = lambda name: None          # ffmpeg مش موجود
        self.addCleanup(lambda: setattr(video_clean, "tool_path", original_tool))
        engine.start_log()
        settings = engine.load_settings()
        theme.apply(self.app, False)
        window = MainWindow(engine, settings)
        window.show()
        self.addCleanup(window.close)
        clip = os.path.join(home, "clip.mp4")
        with open(clip, "wb") as handle:
            handle.write(b"not really a video")
        window.transcribe.add_paths([clip])
        window.transcribe.start()
        self.assertTrue(wait_until(self.app, lambda: window.transcribe.thread is None
                                   and not window.transcribe.is_busy(), timeout=15))
        self.assertTrue(window.transcribe.start_btn.isEnabled())
        self.assertTrue(window.transcribe.result_card.isVisible())
        self.assertFalse(window.transcribe.open_file_btn.isVisible())
        with open(engine.run_log_path(), encoding="utf-8", errors="replace") as handle:
            log_text = handle.read()
        self.assertIn("Failed:", log_text)
        self.assertIn("ffmpeg", log_text)

    def test_phase2_facade_against_the_real_engine(self):
        import tempfile
        langs = dict((code, key) for key, code in engine.translate_languages())
        self.assertIn("ar", langs)
        import translate as _translate
        names = [name for _label, name in engine.translate_engines({}) if name != "auto"]
        # القايمة المتوقعة من مكان واحد: قايمة المحركات الجاهزة نفسها، مش نسخة
        # مكتوبة بإيد هنا. كده قاعدة «المجاني هو الافتراضي» والواجهة ميتخالفوش.
        self.assertEqual(sorted(names), sorted(list(_translate.ENGINES)))
        self.assertIn("argos", names)
        self.assertIn(engine.default_engine(), names)
        self.assertEqual(engine.default_engine(), _translate.DEFAULT_ENGINE)
        self.assertFalse(engine.translate_engine_paid(engine.default_engine()))
        # جوجل غير الرسمي مش في القايمة الجاهزة: بيتفعّل باختيار صريح بس
        self.assertNotIn("google", names)
        with_keys = [name for _l, name in engine.translate_engines({"deepl_key": "k", "google_cloud_key": "k"})]
        self.assertTrue({"deepl", "google_cloud"} <= set(with_keys))
        self.assertIsInstance(engine.translate_missing("en", "ar"), list)
        # المكان بيتعمل بـ{\an8} جوه كل سطر، والستايل دايمًا Alignment=2 (إصلاح 3.4.36)
        style = engine.burn_style(22, "Yellow", "Top", 2, "Arial")
        self.assertIn("FontSize=22", style)
        self.assertIn("Alignment=2", style)
        self.assertNotIn("Alignment=8", style)
        self.assertIn("Alignment=2", engine.burn_style(22, "White", "Bottom", 2, ""))
        # ملف ترجمة فاضي: المحرك الحقيقي لازم يرفضه برسالة مفهومة (من غير شبكة)
        empty = os.path.join(tempfile.mkdtemp(), "empty.srt")
        open(empty, "w", encoding="utf-8").close()
        with self.assertRaises(RuntimeError):
            engine.translate_file(empty, "en", "ar", "argos", lambda *a: None, __import__("threading").Event())
        self.assertIsInstance(engine.font_for_srt(empty), str)

    def _isolate(self):
        import video_clean
        home = tempfile.mkdtemp()
        names = ("APP_DATA", "OUT_DIR", "WORK_DIR", "LOGS_DIR", "SETTINGS_PATH")
        old = {name: getattr(video_clean, name) for name in names}
        video_clean.APP_DATA = home
        video_clean.OUT_DIR = os.path.join(home, "output")
        video_clean.WORK_DIR = os.path.join(home, "work")
        video_clean.LOGS_DIR = os.path.join(home, "logs")
        video_clean.SETTINGS_PATH = os.path.join(home, "settings.json")
        self.addCleanup(lambda: [setattr(video_clean, k, v) for k, v in old.items()])
        return home

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs real ffmpeg/ffprobe")
    def test_burn_end_to_end_through_the_ui_with_real_ffmpeg(self):
        """فيديو حقيقي + ترجمة عربية → الواجهة → المحرك الحقيقي → ffmpeg → فيديو فيه الترجمة محروقة."""
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        from test_qt import wait_until
        home = self._isolate()
        video = os.path.join(home, "lecture.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x203040:s=426x240:d=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", video], check=True)
        srt = os.path.join(home, "lecture.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nمرحبا بالعالم\n")
        engine.start_log()
        settings = engine.load_settings()
        theme.apply(self.app, False)
        window = MainWindow(engine, settings)
        window.show()
        self.addCleanup(window.close)
        page = window.burn
        page.set_inputs(video, srt)
        self.assertTrue(page.start_btn.isEnabled())
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy() and not page.runner.is_running(),
                                   timeout=90))
        self.assertFalse(page.result_card.isHidden())
        outputs = [n for n in os.listdir(engine.output_dir()) if n.endswith("_subtitled.mp4")]
        self.assertEqual(len(outputs), 1, page.result_text.text())
        burned = os.path.join(engine.output_dir(), outputs[0])
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", burned],
                               capture_output=True, text=True).stdout.split()
        self.assertIn("video", probe)
        self.assertIn("audio", probe)

        def frame(path, name):
            out = os.path.join(home, name)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", path, "-frames:v", "1", out], check=True)
            from PIL import Image
            return Image.open(out).convert("RGB")

        from PIL import ImageChops
        plain, with_subs = frame(video, "plain.png"), frame(burned, "burned.png")
        self.assertIsNotNone(ImageChops.difference(plain, with_subs).getbbox())   # الترجمة ظاهرة فعلاً في الصورة

    def test_check_status_covers_every_tool(self):
        rows = engine.check_status()
        keys = [row["key"] for row in rows]
        self.assertEqual(keys, list(engine.CHECK_ROWS))
        states = {row["state"] for row in rows}
        self.assertTrue(states <= {"ok", "missing", "optional", "warn"})
        ffmpeg = [row for row in rows if row["key"] == "ffmpeg"][0]
        self.assertIn(ffmpeg["state"], ("ok", "missing"))
        self.assertIsInstance(engine.missing_packages(), list)
        import video_clean
        if not video_clean.tool_path("ffmpeg"):
            # على بيئة مفيهاش ffmpeg الحالة «missing» هي الصح، مش «ok»
            self.assertEqual(ffmpeg["state"], "missing")
            self.skipTest("ffmpeg is not installed in this environment")

    def test_music_pack_state_is_answerable(self):
        state = engine.musicpack_state()
        self.assertIn(state, ("ready", "model-missing", "missing"))
        self.assertIsInstance(engine.musicpack_busy(), bool)
        self.assertIsInstance(engine.demucs_available(), bool)
        self.assertTrue(engine.musicpack_text("installing", 5).strip())

    def test_save_subs_keeps_a_bak_of_the_previous_file(self):
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "keep.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,000\noriginal text\n")
        rows = engine.read_subs(srt)
        self.assertEqual(rows[0][2], "original text")
        rows[0][2] = "edited text"
        engine.save_subs(srt, rows)
        with open(srt, encoding="utf-8") as handle:
            self.assertIn("edited text", handle.read())
        backup = srt + ".bak"
        self.assertTrue(os.path.isfile(backup))
        with open(backup, encoding="utf-8") as handle:
            self.assertIn("original text", handle.read())
        self.assertEqual(engine.read_subs(srt)[0][2], "edited text")

    def test_tidy_and_check_on_real_rows(self):
        rows = [[0.0, 3.0, "first card"], [2.0, 5.0, "second card"], [4.0, 6.0, "third card"]]
        self.assertGreaterEqual(engine.check_rows(rows).get("overlap", 0), 1)
        tidied = engine.tidy_rows(rows)
        self.assertEqual(len(tidied), 3)
        self.assertGreaterEqual(tidied[1][0], tidied[0][1] - 0.001)
        self.assertEqual(engine.check_rows(tidied).get("overlap", 0), 0)
        self.assertEqual([row[2] for row in tidied], [row[2] for row in rows])

    def test_exports_written_from_a_real_srt(self):
        """VTT وASS وWord وPDF من ملف ترجمة حقيقي، والملف الأصلي ما بيتغيّرش."""
        import zipfile
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "clip.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,500 --> 00:00:02,000\nالسلام عليكم\n\n"
                         "2\n00:00:02,200 --> 00:00:04,000\nsecond line\n")
        with open(srt, "rb") as handle:
            before = handle.read()
        made = {}
        for kind in ("vtt", "ass", "docx", "pdf"):
            target, count = engine.export_subs(srt, kind)
            self.assertTrue(os.path.isfile(target), target)
            self.assertEqual(count, 2)
            self.assertTrue(target.endswith("." + kind))
            made[kind] = target
        with open(made["vtt"], encoding="utf-8") as handle:
            vtt = handle.read()
        self.assertTrue(vtt.startswith("WEBVTT"))
        with open(made["ass"], encoding="utf-8-sig") as handle:
            ass = handle.read()
        self.assertIn("[Script Info]", ass)
        self.assertIn("Dialogue:", ass)
        self.assertIn("PlayResY: 288", ass)
        names = zipfile.ZipFile(made["docx"]).namelist()
        self.assertIn("word/document.xml", names)
        with open(made["pdf"], "rb") as handle:
            self.assertEqual(handle.read(5), b"%PDF-")
        self.assertGreater(os.path.getsize(made["pdf"]), 800)
        with open(srt, "rb") as handle:
            self.assertEqual(handle.read(), before)
        self.assertEqual(vtt.count("-->"), 2)

    def test_run_cmd_closes_its_pipe_on_every_exit_path(self):
        """كان بيسيب الـpipe مفتوحة (ResourceWarning) في الخروج العادي والإلغاء والمهلة."""
        import gc
        import threading
        import time
        import warnings
        import video_clean
        py = sys.executable
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            out = video_clean.run_cmd([py, "-c", "print('hello')"])
            self.assertIn("hello", out)
            with self.assertRaises(RuntimeError):
                video_clean.run_cmd([py, "-c", "import sys;sys.exit(3)"])
            with self.assertRaises(RuntimeError):
                video_clean.run_cmd([py, "-c", "import time;time.sleep(30)"], timeout=1)
            job = {"cancel": threading.Event(), "proc": None}
            threading.Timer(0.6, job["cancel"].set).start()
            started = time.time()
            with self.assertRaises(video_clean.Cancelled):
                video_clean.run_cmd([py, "-c", "import time;time.sleep(30)"], job)
            self.assertLess(time.time() - started, 10)
            gc.collect()
        leaks = [str(w.message) for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(leaks, [])


    # ---- الخطوات التلقائية بعد التفريغ (على المحرك الحقيقي) ----
    def _srt(self, text="مرحبا بالعالم ده سطر طويل قوي عشان الترتيب يقصه لنصين على الأقل"):
        path = os.path.join(tempfile.mkdtemp(), "auto.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:05,000\n%s\n\n2\n00:00:05,100 --> 00:00:06,000\nإزيك\n" % text)
        return path

    def test_auto_after_tidies_the_lines_even_when_auto_is_off(self):
        path = self._srt()
        out = engine.auto_after(media() or "/nonexistent.mp4", path, {"language": "ar", "auto_flow": False},
                                lambda text: None)
        self.assertEqual(out["srt"], path)
        self.assertGreaterEqual(out["lines"], 2)
        self.assertEqual(out["burned"], "")
        rows = engine.read_subs(path)
        self.assertGreaterEqual(len(rows), 2)
        self.assertTrue(all(len(row[2]) <= 90 for row in rows))

    def test_auto_after_skips_the_burn_for_an_audio_input(self):
        path = self._srt()
        real = engine.has_video_stream
        engine.has_video_stream = lambda video: False
        self.addCleanup(lambda: setattr(engine, "has_video_stream", real))
        out = engine.auto_after("/tmp/audio.wav", path,
                                {"language": "ar", "auto_flow": True, "auto_translate_to": "off",
                                 "auto_burn": True}, lambda text: None)
        self.assertEqual(out["burned"], "")
        self.assertIn("no_video", out["notes"])

    def test_auto_after_translates_first_then_burns_the_translated_file(self):
        path = self._srt()
        translated = os.path.join(tempfile.mkdtemp(), "auto_en.srt")
        with open(translated, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:05,000\nhello\n")
        seen = {}
        real_translate, real_burn, real_has = (engine.translate_file, engine.burn,
                                               engine.has_video_stream)

        def fake_translate(srt, src, dst, name, progress, cancel, **kwargs):
            seen["translate"] = (srt, src, dst, name)
            return translated, 1

        # اللغة المكتشفة لازم تكون معروفة: لو رجعت "en" (= لغة الهدف) الترجمة
        # بتتخطى والاختبار بيفشل من غير ما يبان السبب
        real_detected = engine.detected_language
        engine.detected_language = lambda: "ar"
        self.addCleanup(setattr, engine, "detected_language", real_detected)

        def fake_burn(video, srt, job, on_status, style, top=False):
            seen["burn"] = (video, srt, top)
            return "/tmp/out/burned.mp4"

        engine.translate_file, engine.burn = fake_translate, fake_burn
        engine.has_video_stream = lambda video: True
        self.addCleanup(lambda: (setattr(engine, "translate_file", real_translate),
                                 setattr(engine, "burn", real_burn),
                                 setattr(engine, "has_video_stream", real_has)))
        settings = {"language": "ar", "auto_flow": True, "auto_translate_to": "en",
                    "translate_engine": "google", "auto_burn": True, "position": "Top"}
        out = engine.auto_after(media() or "/nonexistent.mp4", path, settings, lambda text: None)
        self.assertEqual(seen["translate"][0], path)
        self.assertEqual(seen["translate"][2], "en")
        self.assertEqual(out["translated"], translated)
        self.assertEqual(seen["burn"][1], translated)      # الحرق على الملف المترجم مش الأصلي
        self.assertTrue(seen["burn"][2])                   # position=Top
        self.assertEqual(out["burned"], "/tmp/out/burned.mp4")

    def test_auto_after_reports_a_failed_translation_and_keeps_the_transcript(self):
        path = self._srt()
        real_translate, real_has = engine.translate_file, engine.has_video_stream
        real_detected = engine.detected_language
        def boom(*args, **kwargs):
            raise RuntimeError("engine down")
        engine.translate_file = boom
        engine.has_video_stream = lambda video: False
        # اللغة المكتشفة بتفضل من اختبار تاني في نفس العملية، فلازم تتثبت هنا:
        # لو طلعت "en" الاختبار بيفتكره «نفس لغة الهدف» ويتخطى الترجمة من غير ملاحظة
        engine.detected_language = lambda: "ar"
        self.addCleanup(lambda: (setattr(engine, "translate_file", real_translate),
                                 setattr(engine, "has_video_stream", real_has),
                                 setattr(engine, "detected_language", real_detected)))
        settings = {"language": "ar", "auto_flow": True, "auto_translate_to": "en",
                    "translate_engine": "google", "auto_burn": False}
        out = engine.auto_after(media() or "/nonexistent.mp4", path, settings, lambda text: None)
        self.assertIn("translate", out["notes"])
        self.assertEqual(out["translated"], "")
        self.assertEqual(out["srt"], path)
    # ---- الفحص المسبق على المحرك الحقيقي ----
    def test_preflight_answers_space_and_model_for_a_real_file(self):
        video = media()
        if not video:
            self.skipTest("needs ffmpeg to make a test clip")
        info = engine.preflight([video], {"quality": "small", "demucs": False})
        for key in ("free_gb", "needed_gb", "model_mb", "model_cached", "hours", "enough"):
            self.assertIn(key, info)
        self.assertGreater(info["free_gb"], 0.0)
        self.assertGreaterEqual(info["needed_gb"], 1.0)
        self.assertLess(info["hours"], 1.0)                 # الفيديو 11 ثانية
        self.assertIn(info["model_mb"], (0, engine.model_sizes().get("small")))
        # فصل الموسيقى بيضاعف الحساب
        heavier = engine.preflight([video], {"quality": "small", "demucs": True})
        self.assertGreaterEqual(heavier["needed_gb"], info["needed_gb"])

    def test_quality_note_matches_the_engine_wording(self):
        # الرقم هو اللي بيتأكد، مش كلمة إنجليزية: الواجهة الافتراضية عربي،
        # فالرسالة بتطلع «حوالي 464 ميجا» ومفيش فيها "about" خالص.
        note = engine.quality_note("large")
        self.assertIn("2.9", note)
        cached = engine.quality_note("small")
        if engine.model_cached("small"):
            self.assertEqual(cached, "")
        else:
            self.assertIn("464", cached)
            self.assertNotEqual(cached.strip(), "")

    def test_preflight_with_no_files_still_answers(self):
        info = engine.preflight([], {"quality": "small"})
        self.assertEqual(info["hours"], 0.0)
        self.assertGreaterEqual(info["needed_gb"], 1.0)
    # ---- المزامنة مع الصوت ----
    def test_sync_reason_explains_a_missing_ffsubsync(self):
        available = engine.sync_available()
        reason = engine.sync_reason()
        if available:
            self.assertEqual(reason, "")
        else:
            self.assertIn("ffsubsync", reason)

    def test_sync_without_ffsubsync_raises_instead_of_pretending(self):
        if engine.sync_available():
            self.skipTest("ffsubsync is installed here")
        with self.assertRaises(RuntimeError) as caught:
            engine.sync_with_video("/tmp/a.srt", media() or "/nonexistent.mp4")
        self.assertIn("ffsubsync", str(caught.exception))
    # ---- آخر تشغيل ----
    def test_last_run_round_trips_through_the_real_file(self):
        import video_clean
        home = tempfile.mkdtemp()
        old = video_clean.APP_DATA
        video_clean.APP_DATA = home
        self.addCleanup(lambda: setattr(video_clean, "APP_DATA", old))
        made = os.path.join(home, "out.mp4")
        with open(made, "wb") as handle:
            handle.write(b"x")
        self.assertTrue(engine.save_last_run([made, os.path.join(home, "gone.mp4")]))
        self.assertEqual(engine.last_run(), [made])        # المختفي بيتشال من القايمة
        self.assertEqual(engine.last_run_action([made]), ("open", made))
        self.assertEqual(engine.last_run_action([made, made]), ("folder", None))
        self.assertEqual(engine.last_run_action([]), ("none", None))
        self.assertEqual(engine.last_run_action(), ("open", made))
    # ---- قايمة التسطيب ما تختلفش بين firstrun وصفحة الفحص ----
    def test_the_repair_list_is_firstrun_list(self):
        import firstrun
        required = [(module, package) for module, package, _needed in firstrun.REQUIRED]
        self.assertEqual(engine.required_packages(), required)
        keys = {row["key"] for row in engine.check_status()}
        for module, _package in required:
            self.assertIn(engine.required_key(module), keys)
        from_importlib = [package for module, package in required if not engine._module_ok(module)]
        self.assertEqual(engine.missing_packages(), from_importlib)
        self.assertTrue(set(engine.CHECK_ROWS) <= keys)
if __name__ == "__main__":
    unittest.main()
