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
import langs  # noqa: E402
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
        offered = set(langs.KNOWN_LANGUAGES)
        self.assertTrue(offered, "the UI offers no languages at all")
        missing = sorted(code for code in offered if code not in translate.LANG_NAMES)
        self.assertEqual(missing, [], "languages offered but not named: %s" % missing)

    def test_the_ui_list_and_the_name_table_are_walked_together(self):
        """الربط بالقايمة اللي الواجهة بتقراها، مش بقايمة تانية جنبها."""
        for code in langs.KNOWN_LANGUAGES:
            self.assertTrue(translate.language_name(code))

    def test_names_are_names_not_codes(self):
        for code, name in translate.LANG_NAMES.items():
            self.assertNotEqual(name, code)
            self.assertTrue(name[:1].isupper(), name)

    def test_unknown_code_fails_loudly_instead_of_being_sent(self):
        """الكود المش معروف مايتحولش لكود خام: ده نفس العيب الأصلي."""
        for code in ("xx", "zh", "", None):
            with self.assertRaises(translate.UnknownLanguage):
                translate.language_name(code)
        self.assertEqual(translate.language_name("AR"), "Arabic")


class LoudFailureTests(unittest.TestCase):
    def test_unknown_target_raises_config_error_and_sends_nothing(self):
        capture = Capture()
        client = hymt3.HyMT3Client(FakeServer(), opener=capture)
        with self.assertRaises(hymt3.HyMT3Error) as ctx:
            client.translate_one("hello", "en", "zh")
        self.assertEqual(ctx.exception.kind, "config")
        self.assertIsNone(capture.body, "a request went out for an unknown target")

    def test_missing_name_table_is_loud_not_a_silent_code(self):
        """لو translate مش موجود، مفيش رجوع للكود الخام."""
        import sys
        saved = sys.modules.get("translate")
        sys.modules["translate"] = None      # import translate -> ImportError
        try:
            with self.assertRaises(Exception):
                hymt3._language_name("ar")
        finally:
            if saved is None:
                sys.modules.pop("translate", None)
            else:
                sys.modules["translate"] = saved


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

class RemovedHelpersTests(unittest.TestCase):
    """الأدوات الميتة اتشالت، والقايمة اللي بتتقرا فضلت.

    `langs.plan` و`langs.reflow` مكنش لهم أي نداء في الشجرة كلها، لا في
    التطبيق ولا في الاختبارات، فاتشالوا. الاختبار ده بيثبت إنهم مش موجودين
    خلاص، مش إنهم بقوا من غير نداء - الفرق إن حد يضيفهم تاني يبان فورًا.
    """

    def test_the_two_dead_helpers_are_gone_and_the_live_table_stays(self):
        import langs
        self.assertFalse(hasattr(langs, "plan"), "langs.plan came back")
        self.assertFalse(hasattr(langs, "reflow"), "langs.reflow came back")
        self.assertTrue(hasattr(langs, "CONTENT_SHAPE"), "CONTENT_SHAPE is live and must stay")
        self.assertTrue(hasattr(langs, "tidy_plan"), "tidy_plan is called by the editor and must stay")


if __name__ == "__main__":
    unittest.main()
