# -*- coding: utf-8 -*-
"""فحص جودة Argos على زوج en->ar قبل ما يبقى الافتراضي.

في بلاغ مفتوح على Argos إن en->ar بيرجّع الجملة الإنجليزية زي ما هي في حوالي 25%
من الجمل على بعض الأجهزة. الاختبار ده بيمشي على مسار Argos الحقيقي
(`translate.translate_rows`) بأسطر ترجمة واقعية، ويفشل لو سطر رجع زي ما هو أو
خرج عن الحروف العربية.

من غير الموديل أو ctranslate2 الاختبار بيتخطى (skip) وبس، عشان مايفشّلش أي جهاز
مش مجهّز. مسار الموديلات من `SUBFLOW_ARGOS_MODELS` (لازم يكون فيه translate-en_ar).
"""

import os
import re
import unittest

ARABIC = re.compile(r"[\u0600-\u06FF]")

# أسطر من نوع اللي بيتترجم فعلاً: حوار، أسطر قصيرة، أسماء، أرقام، وسوم، تعبيرات
REAL_LINES = [
    "Where were you last night?",
    "I told you not to come back here.",
    "Get out of my house.",
    "The train leaves at seven, so don't be late.",
    "She said she would call you tomorrow morning.",
    "I don't have time for this right now.",
    "Do you know what happened to him?",
    "We need to talk about what you did.",
    "Take the money and leave the city tonight.",
    "Nobody has seen her since Tuesday.",
    "He was standing by the window when the lights went out.",
    "You are not the person I thought you were.",
    "I can't believe you lied to me again.",
    "Please close the door when you leave.",
    "They are waiting for us downstairs.",
    "This is the last time I ask you nicely.",
    "My phone is dead, can I borrow yours?",
    "The doctor will see you in a few minutes.",
    "We have to finish this before sunrise.",
    "Everything is going according to plan.",
    "You should eat something before you go.",
    "I have been looking for you all day.",
    "Don't touch anything until the police arrive.",
    "He never came home that night.",
    "It doesn't matter anymore.",
    "Are you sure this is the right address?",
    "I'll be there in ten minutes.",
    "She is the only one who knows the truth.",
    "The door was locked from the inside.",
    "Turn off the lights and get some sleep.",
    "What do you want from me?",
    "I was wrong about you.",
    "Wait for me at the corner, I'll bring the car.",
    "That was not part of the deal.",
    "Call me when you get there.",
    "He is not answering his phone.",
    "Let's go before someone sees us.",
    "I need you to trust me one more time.",
    "Nobody knows about this except us.",
    "You have been quiet all evening.",
    "Yes.",
    "No.",
    "Okay.",
    "Thanks.",
    "Wait!",
    "What?",
    "I'm sorry.",
    "Good morning.",
    "Come with me.",
    "Leave him alone.",
    "<i>Where are you?</i>",
    "<i>I can't hear you.</i>",
    "Don't move!",
    "Hold on.",
    "Mr. Kim is waiting outside.",
    "Dr. Park will see you now.",
    "Ji-woo, open the door.",
    "Call 119 right now.",
    "I'm on my way.",
    "Just a second.",
    "Do you speak English?",
    "How much is this?",
    "I don't understand.",
    "He didn't say anything.",
    "She left this morning.",
    "The car won't start.",
    "Keep your voice down.",
    "I warned you.",
    "This isn't over.",
    "We're out of time.",
]

# نسبة السطور اللي مسموح ترجع زي ما هي (أسماء وأرقام زي "Scene 12")
MAX_UNCHANGED = 0.05
MAX_WRONG_SCRIPT = 0.02


def arabic_share(text):
    """نسبة الحروف العربية من كل الحروف في النص."""
    letters = [char for char in str(text or "") if char.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for char in letters if ARABIC.match(char)) / len(letters)


def summarise(sources, outputs):
    """(عدد السطور, اللي رجعت زي ما هي, اللي بخط تاني, الفاضية, أمثلة)."""
    unchanged, foreign, empty = [], [], []
    for source, output in zip(sources, outputs):
        value = str(output or "").strip()
        if not value:
            empty.append(source)
        elif value == str(source).strip():
            unchanged.append(source)
        elif arabic_share(value) < 0.3:
            foreign.append((source, value))
    return {"total": len(sources), "unchanged": unchanged,
            "foreign": foreign, "empty": empty}


class ShareMath(unittest.TestCase):
    """الجزء اللي بيشتغل على أي جهاز: حساب النسب نفسه."""

    def test_arabic_share_counts_letters_only(self):
        self.assertEqual(arabic_share("مرحبا"), 1.0)
        self.assertEqual(arabic_share("hello"), 0.0)
        self.assertAlmostEqual(arabic_share("مرحبا 123!"), 1.0)
        self.assertAlmostEqual(arabic_share("مرحبا hello"), 0.5)

    def test_empty_and_symbols_are_zero(self):
        self.assertEqual(arabic_share(""), 0.0)
        self.assertEqual(arabic_share("123 ---"), 0.0)

    def test_summary_separates_the_three_failures(self):
        result = summarise(["Hello", "Scene 12", "Bye", "Wait"], ["مرحبا", "Scene 12", "Bye", ""])
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["unchanged"], ["Scene 12", "Bye"])
        self.assertEqual(result["empty"], ["Wait"])
        self.assertEqual(result["foreign"], [])

    def test_thresholds_are_documented_numbers(self):
        self.assertLess(MAX_UNCHANGED, 0.25)   # البلاغ بيتكلم عن 25%
        self.assertLess(MAX_WRONG_SCRIPT, 0.05)


def _models_dir():
    folder = os.environ.get("SUBFLOW_ARGOS_MODELS", "").strip()
    if not folder:
        return ""
    pair = os.path.join(folder, "translate-en_ar")
    if os.path.exists(os.path.join(pair, "model", "model.bin")):
        return folder
    return ""


def _engine_available():
    try:
        import ctranslate2  # noqa: F401
        import sentencepiece  # noqa: F401
    except Exception:
        return False
    return True


@unittest.skipUnless(_engine_available(), "ctranslate2/sentencepiece are not installed here")
class RealArgos(unittest.TestCase):
    """المسار الحقيقي. بيتخطى لو مفيش موديل منزّل على الجهاز."""

    def setUp(self):
        folder = _models_dir()
        if not folder:
            self.skipTest("no Argos en_ar model: set SUBFLOW_ARGOS_MODELS to the models folder")
        self.models = folder

    def test_en_ar_returns_arabic_for_real_subtitle_lines(self):
        import translate
        rows = [[index * 1000, index * 1000 + 900, line]
                for index, line in enumerate(REAL_LINES)]
        result = translate.translate_rows(self.models, "en", "ar", rows, engine="argos")
        self.assertEqual(len(result), len(REAL_LINES), "the engine changed the line count")
        summary = summarise(REAL_LINES, [row[2] for row in result])
        total = max(1, summary["total"])
        unchanged_share = len(summary["unchanged"]) / total
        foreign_share = len(summary["foreign"]) / total
        detail = ("unchanged %d/%d (%.0f%%), wrong script %d/%d, empty %d/%d; "
                  "examples: %r %r" % (
                      len(summary["unchanged"]), summary["total"], 100 * unchanged_share,
                      len(summary["foreign"]), summary["total"],
                      len(summary["empty"]), summary["total"],
                      summary["unchanged"][:5], summary["foreign"][:3]))
        self.assertLessEqual(unchanged_share, MAX_UNCHANGED,
                             "Argos en->ar returned English lines unchanged: " + detail)
        self.assertLessEqual(foreign_share, MAX_WRONG_SCRIPT,
                             "Argos en->ar returned the wrong script: " + detail)
        self.assertEqual(summary["empty"], [], "Argos en->ar returned empty lines: " + detail)


if __name__ == "__main__":
    unittest.main()
