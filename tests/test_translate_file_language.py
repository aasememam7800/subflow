# -*- coding: utf-8 -*-
"""translate_file: التعليمة بتوصل للمحرك، ونوع المحتوى بيحدد شكل السطور الناتجة."""
import os
import sys
import tempfile
import threading
import unittest
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine
import langs
import subtitles
import translate

LINES = [
    "This is a fairly long line of dialogue that will have to be broken somewhere.",
    "A second long line, so the reflow has more than one card to work with here.",
]


class Recorder:
    def __init__(self, name):
        self.name = name
        self.contexts = []

    def __call__(self, texts, ctx):
        self.contexts.append(dict(ctx))
        return ["ترجمة " + text for text in texts]


class TranslateFileLanguage(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        # اسم محرك فريد لكل اختبار: ذاكرة الترجمة بتتخزن بالمحرك، فاسم ثابت
        # بيخلي الاختبار التاني يقرا ترجمة الاختبار الأول وميشوفش المحرك خالص
        self.name = "lang-fake-" + uuid.uuid4().hex[:8]
        self.fake = Recorder(self.name)
        name = self.fake.name
        translate.ENGINE_SPECS[name] = {"label": name, "kind": "local_model", "batch": 8,
                                        "context": True, "glossary": True,
                                        "formality": True, "bar_passed": True}
        translate.CAPABILITIES[name] = {"context": True, "glossary": True,
                                        "formality": True, "batch": 8}
        translate.ENGINE_LABEL[name] = name
        translate.ENGINE_CALLS[name] = self.fake
        self.source = os.path.join(self.folder, "in.srt")
        rows = [[index * 3000, index * 3000 + 2500, text] for index, text in enumerate(LINES)]
        subtitles.write_srt(self.source, rows)

    def tearDown(self):
        for table in (translate.ENGINE_SPECS, translate.ENGINE_CALLS,
                      translate.CAPABILITIES, translate.ENGINE_LABEL):
            table.pop(self.name, None)

    def _run(self, **kwargs):
        return engine.translate_file(self.source, "en", "ar", self.name,
                                     progress=lambda *args: None,
                                     cancel=threading.Event(), **kwargs)

    def test_the_instruction_reaches_the_engine(self):
        self._run(instruction="Write it in Egyptian Arabic.")
        self.assertTrue(self.fake.contexts)
        self.assertEqual(self.fake.contexts[0]["instruction"],
                         "Write it in Egyptian Arabic.")

    def test_narration_ends_up_with_no_more_lines_than_dialogue(self):
        # السرد بياخد سطر أطول، فبيطلع كروت أقل أو زيها لنفس النص
        dialogue, _lines = self._run(content="subtitle")
        narration, _lines = self._run(content="narration")
        self.assertLessEqual(len(subtitles.read_subs(narration)),
                             len(subtitles.read_subs(dialogue)))

    def test_the_reflow_uses_the_narration_limit_not_the_family_default(self):
        target, _lines = self._run(content="narration")
        plan = langs.plan("en", "ar", "narration")
        rows = subtitles.read_subs(target)
        self.assertEqual(len(rows), len(langs.reflow(rows, plan)))
