"""Each line is translated from the language it was spoken in.

A file that changes language is transcribed per window now, and each cue carries
its language in the report beside the subtitle. Translation used to take one
source for the whole run, so the English half of an Arabic file was translated
as if it were Arabic. These tests drive the translation paths with cues that
carry two languages, and check the case that must not change: a file whose cues
are all one language still takes the old single call.
"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import translate  # noqa: E402
import video_clean as vc  # noqa: E402
import qc  # noqa: E402


class PerLanguageRowsTests(unittest.TestCase):
    """المحرك نفسه متبدّل، والتفريع والتجميع الحقيقي هو اللي بيشتغل."""

    def setUp(self):
        self.calls = []

        def fake_engine(models_dir, src, dst, texts, **options):
            self.calls.append((src, list(texts)))
            return ["T(%s):%s" % (src, text) for text in texts]

        patcher = mock.patch.object(translate, "translate_texts", fake_engine)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_line_is_translated_from_its_own_language(self):
        rows = [[0.0, 1.0, "hello"], [1.0, 2.0, "مرحبا"], [2.0, 3.0, "again"]]
        report = {}

        # الباب اللي المستدعي بيستخدمه: translate_rows بمصادر لكل سطر
        result = translate.translate_rows(
            "/models", "en", "ar", rows, engine="argos",
            sources=["en", "ar", "en"], report=report)

        self.assertEqual(result[0][2], "T(en):hello")
        self.assertEqual(result[2][2], "T(en):again")
        # السطر العربي هو لغة الهدف: بيتساب زي ما هو، مش بيترجم لعربي
        self.assertEqual(result[1][2], "مرحبا")
        self.assertEqual(self.calls, [("en", ["hello", "again"])])
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report["languages"], ["en"])

    def test_an_unknown_language_falls_back_to_the_run_source(self):
        # ملف مختلط فعلًا، وسطر واحد لغته مش معروفة: بياخد مصدر التشغيل
        rows = [[0.0, 1.0, "hello"], [1.0, 2.0, "hola"], [2.0, 3.0, "مرحبا"]]

        translate.translate_rows("/models", "es", "ar", rows, engine="argos",
                                 sources=["en", "", "ar"])

        self.assertEqual(sorted(call[0] for call in self.calls), ["en", "es"])

    def test_one_language_for_every_line_takes_the_old_single_call(self):
        rows = [[0.0, 1.0, "hello"], [1.0, 2.0, "again"]]
        report = {}

        result = translate.translate_rows("/models", "en", "ar", rows,
                                          engine="argos",
                                          sources=["en", "en"], report=report)

        self.assertEqual(len(self.calls), 1, "a single-language file was split into calls")
        self.assertEqual(self.calls[0], ("en", ["hello", "again"]))
        self.assertEqual(report, {}, "a single-language file reported itself as mixed")
        self.assertEqual(result[0][2], "T(en):hello")

    def test_no_sources_at_all_takes_the_old_single_call(self):
        rows = [[0.0, 1.0, "hello"]]

        translate.translate_rows("/models", "en", "ar", rows, engine="argos")

        self.assertEqual(self.calls, [("en", ["hello"])])


class _Detail(object):
    def __init__(self, sink):
        self.sink = sink

    def configure(self, text=None):
        self.sink.append(str(text))


class _TkApp(object):
    """اللي after_transcribe بيقراه من التطبيق، من غير نافذة Tk."""

    after_transcribe = vc.App.after_transcribe
    current_family = vc.App.current_family

    def __init__(self, settings):
        self.settings = settings
        self.job = {"cancel": threading.Event()}
        self.root = None
        self.statuses = []
        self.details = []
        self.detail = _Detail(self.details)
        self.burned_any = False
        self.burn_failed = False
        self.burn_skipped_audio = False
        self.translation_skipped_language = False
        self.tail_skipped = False

    def ui(self, function):
        function()

    def set_status(self, text, color=None):
        try:
            text = vc.render(text)
        except Exception:
            text = str(text)
        self.statuses.append(str(text))

    def sync_translate_pair(self, language):
        pass

    def auto_style(self, srt_path):
        return ""

    def start_auto_burn(self):
        pass

    def stop_auto_burn(self):
        pass

    def on_burned_file(self, path):
        pass


class TkTranslationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.out.mkdir()
        self.srt = self.root / "clip.srt"
        self.srt.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n"
            "2\n00:00:01,000 --> 00:00:02,000\nمرحبا\n\n", encoding="utf-8")
        self.logs = []
        patcher = mock.patch.multiple(
            vc, LAST_DETECTED="en", OUT_DIR=str(self.out),
            log=lambda text: self.logs.append(str(text)),
            ui_call=lambda widget, function: function(),
            has_video_stream=lambda path: False,
            beep=lambda *args: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = []

        def fake(models_dir, src, dst, rows, **options):
            self.calls.append((src, dst, list(options.get("sources") or [])))
            return [[row[0], row[1], "T:%s" % row[2]] for row in rows]

        patcher = mock.patch.object(vc.translate, "translate_rows", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.multiple(vc.translate, route=lambda s, d: ["direct"],
                                      missing=lambda *args: [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_report(self, languages):
        import json
        report = {"version": 1, "total": len(languages), "needs_review": 0,
                  "segments": [{"index": index, "start": index, "end": index + 1,
                                "language": language}
                               for index, language in enumerate(languages)]}
        (self.root / "clip.confidence.json").write_text(json.dumps(report), encoding="utf-8")

    def app(self, **overrides):
        settings = {"auto_flow": True, "auto_burn": False, "language": "auto",
                    "auto_translate_to": "ar", "translate_engine": "google"}
        settings.update(overrides)
        return _TkApp(settings)

    def test_the_cues_of_a_mixed_file_are_translated_from_their_own_languages(self):
        self.write_report(["en", "ar"])

        self.app().after_transcribe(str(self.root / "clip.mp4"), str(self.srt))

        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][2], ["en", "ar"],
                         "the cue languages did not reach the translation step")

    def test_the_count_of_lines_left_in_the_target_language_is_told_to_the_person(self):
        self.write_report(["en", "ar"])
        app = self.app()
        real = vc.translate.translate_rows

        def with_skip(models_dir, src, dst, rows, **options):
            result = real(models_dir, src, dst, rows, **options)
            if options.get("report") is not None:
                options["report"]["skipped"] = 1
            return result

        with mock.patch.object(vc.translate, "translate_rows", with_skip):
            app.after_transcribe(str(self.root / "clip.mp4"), str(self.srt))

        sentence = vc.render(vc.msg(
            '%d line(s) were already in the target language and were left as they are.', 1))
        self.assertIn(sentence, app.statuses,
                      "the person was not told that a line was left untranslated: %r"
                      % (app.statuses,))

    def test_a_single_language_file_passes_no_cue_languages(self):
        self.write_report(["en", "en"])

        self.app().after_transcribe(str(self.root / "clip.mp4"), str(self.srt))

        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][2], ["en", "en"])

    def test_a_report_with_no_languages_keeps_the_old_behaviour(self):
        # ملف قديم أو تقرير ناقص: مفيش لغات سطور، والترجمة بمصدر التشغيل
        (self.root / "clip.confidence.json").write_text("{}", encoding="utf-8")

        self.app().after_transcribe(str(self.root / "clip.mp4"), str(self.srt))

        self.assertEqual(self.calls, [("en", "ar", [])])
        self.assertEqual(qc.cue_languages(str(self.srt)), [])




class QtTranslateFileTests(unittest.TestCase):
    """مسار Qt: engine.translate_file، اللي الـworker بينادي عليه.

    ده المسار اللي الترجمة التلقائية في واجهة Qt بتمشي فيه، ومحاكاة المحرك
    فيه هي اللي بتورّي إن لغات السطور وصلت للترجمة وللذاكرة.
    """

    def setUp(self):
        import json
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.srt = self.root / "clip.srt"
        self.srt.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n"
            "2\n00:00:01,000 --> 00:00:02,000\nمرحبا\n\n", encoding="utf-8")
        report = {"version": 1, "total": 2, "needs_review": 0,
                  "segments": [{"index": 0, "start": 0.0, "end": 1.0, "language": "en"},
                               {"index": 1, "start": 1.0, "end": 2.0, "language": "ar"}]}
        (self.root / "clip.confidence.json").write_text(json.dumps(report), encoding="utf-8")

        self.calls = []
        self.memory_calls = []

        def fake_engine(models_dir, src, dst, texts, **options):
            self.calls.append((src, list(texts)))
            return ["T(%s):%s" % (src, text) for text in texts]

        class Memory(object):
            def get(inner, text, engine_id, source_lang="", target_lang=""):
                self.memory_calls.append(("get", text, source_lang, target_lang))
                return ""

            def put(inner, text, translated, engine_id, source_lang="", target_lang=""):
                self.memory_calls.append(("put", text, source_lang, target_lang))
                return True

        patcher = mock.patch.multiple(
            translate, translate_texts=fake_engine,
            route=lambda source, target: ["direct"], missing=lambda *args: [])
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.multiple(
            vc, OUT_DIR=str(self.root / "out"), log=lambda text: None,
            MODELS_DIR="/models")
        patcher.start()
        self.addCleanup(patcher.stop)
        (self.root / "out").mkdir()
        patcher = mock.patch.object(engine, "tm_memory", lambda: Memory())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_qt_translation_uses_each_cue_language_for_translation_and_memory(self):
        target, count, _blocked = engine.translate_file(
            str(self.srt), "en", "ar", "argos", lambda *args: None,
            threading.Event())

        self.assertTrue(target)
        # الإنجليزي اتترجم من en، والعربي اللي لغته هي الهدف ما اتبعتش للمحرك
        self.assertEqual(self.calls, [("en", ["hello"])])
        # والذاكرة اتقرت واتكتبت بزوج اللغة بتاع السطر نفسه
        reads = [call for call in self.memory_calls if call[0] == "get"]
        writes = [call for call in self.memory_calls if call[0] == "put"]
        self.assertIn(("get", "hello", "en", "ar"), reads)
        self.assertIn(("put", "hello", "en", "ar"), writes)
        self.assertFalse([call for call in self.memory_calls if call[2] == "ar"],
                         "a line was stored or read under the wrong language: %r"
                         % (self.memory_calls,))


if __name__ == "__main__":
    unittest.main()
