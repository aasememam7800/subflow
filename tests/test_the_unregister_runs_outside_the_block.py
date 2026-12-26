# -*- coding: utf-8 -*-
"""الاستدعاء والفحص بره أي بلوك: cmd.exe بيوسّع المتغيرات قبل ما البلوك يتنفّذ.

`uninstall.bat` كان بيحط `call :find_python` و`if defined PYEXE` واستخدام
`%PYEXE%` جوّه بلوك واحد بين قوسين. cmd.exe بيقرا البلوك كله مرة واحدة وبيوسّع
`%PYEXE%` و`%PYARGS%` و`%errorlevel%` وقت القراية - يعني قبل ما الاستدعاء
يشتغل. النتيجة: الشرط بيبقى صح عند التنفيذ، والأمر نفسه اتبنى بمتغير فاضي،
والرسالة بعد كده بتقول إن الاختيار اتشال برمز خروج قديم.

الاختبار هنا بيقيس الخاصية اللي بتخلي الكلام ده يشتغل: سطر الاستدعاء، وسطر
الفحص، وسطر الاستخدام، كلهم بره أي بلوك. cmd.exe مش موجود هنا، فده مش تشغيل -
ده الشكل اللي التنفيذ بيعتمد عليه، ومكتوب هنا بالاسم بدل ما يبقى افتراضًا.
"""
import glob
import io
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _lines(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return [line.rstrip("\r\n") for line in handle]


def _depths(lines):
    """(depth before the line, line) for every line, ignoring comments and echoes.

    echo lines carry parentheses as text, so counting them would report a block
    that is not there. REM and :: lines are not executed at all.
    """
    depth = 0
    result = []
    for line in lines:
        stripped = line.strip()
        result.append((depth, line))
        if not stripped or stripped.upper().startswith("REM") or stripped.startswith("::"):
            continue
        if stripped.lower().startswith("echo"):
            continue
        inside_quotes = False
        opened = closed = 0
        for character in line:
            if character == '"':
                inside_quotes = not inside_quotes
            elif not inside_quotes:
                if character == "(":
                    opened += 1
                elif character == ")":
                    closed += 1
        depth = max(0, depth + opened - closed)
    return result


class TheUnregisterIsOutsideAnyBlock(unittest.TestCase):

    def test_the_call_and_the_unregister_are_on_their_own_lines(self):
        depths = _depths(_lines("uninstall.bat"))
        wanted = {"call :find_python": "the interpreter lookup",
                  "--unregister-shell": "the unregister itself"}
        for needle, what in wanted.items():
            found = [(depth, line) for depth, line in depths
                     if needle in line and not line.strip().upper().startswith("REM")]
            self.assertTrue(found, "%s is not in uninstall.bat" % what)
            for depth, line in found:
                self.assertEqual(0, depth,
                                 "%s runs inside a parenthesised block, so cmd.exe "
                                 "expands it before the lookup: %s" % (what, line.strip()))

    def test_no_batch_file_calls_a_label_inside_a_block(self):
        """نفس الشكل في أي سكربت تاني: الاستدعاء جوّه بلوك = نفس العيب."""
        offenders = []
        for path in sorted(glob.glob(os.path.join(ROOT, "*.bat"))):
            for depth, line in _depths(_lines(os.path.basename(path))):
                if depth > 0 and line.strip().lower().startswith("call :"):
                    offenders.append("%s: %s" % (os.path.basename(path), line.strip()))
        self.assertEqual([], offenders,
                         "a label is called inside a block, where the variables it "
                         "sets are expanded too early")


    def test_the_windows_job_measures_the_registry_not_the_message(self):
        """ويندوز هو اللي بيقيس: المفتاح اختفى، مش إن السطر طبع كلمة.

        الشكل بيتقاس هنا، والتأثير بيتقاس في جوب Qt على ويندوز - لأنه الجهاز
        الوحيد في المستودع اللي عنده cmd.exe وريجستري حقيقي. الرسالة بتتسجل
        وبتتقرا، بس ما بيتحكمش عليها: رسالة "اتشال" فوق مفتاح لسه موجود هي
        بالظبط العيب اللي الجوب موجود عشانه.
        """
        path = os.path.join(ROOT, ".github", "workflows", "windows-qt-tests.yml")
        with io.open(path, encoding="utf-8") as handle:
            body = handle.read()
        start = body.index("The source uninstall removes the right-click entry")
        step = body[start:]
        self.assertIn("--register-shell", step, "the step does not register the entry first")
        self.assertIn("uninstall.bat < nul", step, "the step does not run the uninstall")
        self.assertIn("Test-Path -LiteralPath $key", step)
        self.assertIn("is still there", step,
                      "the step does not fail when the key survives")
        self.assertIn('ForEach-Object { "uninstall: $_" }', step,
                      "the printed message is not merely logged")


if __name__ == "__main__":
    unittest.main(verbosity=2)
