# -*- coding: utf-8 -*-
"""الاسم الكامل للغة والقالب الرسمي: اللي كان ناقص لما الهدف العربي رجع فارسي.

كارت الموديل (tencent/Hy-MT3-1.8B-GGUF) بيقول:
«both source_lang and target_lang should use the full language names»
وقالبه: «Translate the following text into `{target_lang}`. Note that you
should only output the translated result without any additional explanation».

الاختبارات دي بتشتغل بلا موديل وبلا شبكة: بتقرا الطلب اللي بيتحول للمحرك
وبتتأكد إن الاسم الكامل هو اللي وصل، لكل لغة بيقدمها التطبيق. الفحص اللي
بيتأكد إن الناتج فعلًا باللغة المطلوبة محتاج الموديل شغال، ومكانه
tests/test_hymt3_language_live.py (بيتخطى لو الموديل مش موجود).
"""
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hymt3  # noqa: E402
import subtitles  # noqa: E402
import translate  # noqa: E402

TEMPLATE = ("Translate the following text into %s. Note that you should only "
            "output the translated result without any additional explanation: ")


class FakeResponse(io.BytesIO):
    def __init__(self, body):
        io.BytesIO.__init__(self, body)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeServer:
    base_url = "http://127.0.0.1:9"
    api_key = "k"


class Capture(object):
    """بيلتقط جسم الطلب اللي راح للمحرك ويرد بترجمة ثابتة."""

    def __init__(self, reply="ترجمة"):
        self.reply = reply
        self.body = None

    def __call__(self, request, timeout=0):
        self.body = json.loads(request.data.decode("utf-8"))
        body = {"choices": [{"message": {"content": self.reply}}]}
        return FakeResponse(json.dumps(body).encode("utf-8"))

    @property
    def prompt(self):
        return self.body["messages"][0]["content"]


class LanguageTableTests(unittest.TestCase):
    def test_every_offered_language_has_a_full_name(self):
        """أي لغة في الواجهة لازم يكون لها اسم كامل، وإلا المحرك بياخد كود."""
        offered = set(subtitles.FAMILY_OF_LANG)
        missing = sorted(code for code in offered if code not in translate.LANG_NAMES)
        self.assertEqual(missing, [], "languages offered but not named: %s" % missing)

    def test_names_are_names_not_codes(self):
        for code, name in translate.LANG_NAMES.items():
            self.assertNotEqual(name, code)
            self.assertTrue(name[:1].isupper(), name)

    def test_unknown_code_is_passed_through_not_guessed(self):
        self.assertEqual(translate.language_name("xx"), "xx")
        self.assertEqual(translate.language_name(""), "")
        self.assertEqual(translate.language_name("AR"), "Arabic")


class PromptTests(unittest.TestCase):
    def test_target_language_is_sent_as_full_name_for_every_pair(self):
        for code, name in translate.LANG_NAMES.items():
            if code == "en":
                continue
            capture = Capture()
            client = hymt3.HyMT3Client(FakeServer(), opener=capture)
            client.translate_one("Hello there.", "en", code)
            self.assertIn(TEMPLATE % name, capture.prompt,
                          "en->%s did not send the full name" % code)
            # الكود الخام لوحده ممنوع: ده اللي بيرجع لغة تانية
            self.assertNotIn(" to %s" % code, capture.prompt,
                             "en->%s still sends the bare code" % code)

    def test_english_target_uses_the_same_template(self):
        capture = Capture(reply="Hello there.")
        client = hymt3.HyMT3Client(FakeServer(), opener=capture)
        client.translate_one("مرحبا بكم.", "ar", "en")
        self.assertIn(TEMPLATE % "English", capture.prompt)

    def test_context_mode_also_names_the_language(self):
        capture = Capture()
        client = hymt3.HyMT3Client(FakeServer(), opener=capture)
        client.translate_one("next line", "en", "ar",
                             prev_text="a line before this one",
                             next_text="a line after this one")
        self.assertIn("into Arabic", capture.prompt)
        self.assertNotIn("from en to ar", capture.prompt)
        self.assertIn('"target"', capture.prompt)

    def test_prompt_carries_no_source_code_either(self):
        capture = Capture()
        client = hymt3.HyMT3Client(FakeServer(), opener=capture)
        client.translate_one("x", "ja", "ko")
        self.assertIn("Korean", capture.prompt)
        for raw in (" ja", " ko", "ja_", "ko_"):
            self.assertNotIn(raw, capture.prompt)


if __name__ == "__main__":
    unittest.main()
