# -*- coding: utf-8 -*-
"""الإزالة من المصدر بتمسح قايمة الكليك يمين، وبتحاول فعلًا.

`uninstall.bat` بينادي على `%PYEXE%`، و`setup.bat` بيحط المتغير ده في العملية
بتاعته بس - الإزالة بتشتغل لوحدها، فالمتغير بيوصلها فاضي. السطر وقتها بيتحوّل
لـ`"" "explorer_menu.py" --unregister-shell` وبيموت في صمت، والمفتاح بيفضل في
الريجستري وهو بيشاور على برنامج اتشال. الاختبارات هنا بتسأل عن الترتيب: البايثون
بيتدوّر عليه قبل الاستخدام، والاسم مش مستعمل من غير ما يتحدد، وفشل التدوير
بيتقال بدل ما يعدّي.
"""
import io
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "uninstall.bat")


def _body():
    with io.open(SCRIPT, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _lines():
    return [line.rstrip() for line in _body().splitlines()]


def _index(lines, needle):
    for position, line in enumerate(lines):
        if needle in line:
            return position
    raise AssertionError("%r is not in uninstall.bat" % needle)


class TheSourceUninstallerTest(unittest.TestCase):

    def test_the_interpreter_is_found_before_it_is_used(self):
        """المتغير بيتحدد هنا، مش مستني عملية تانية تحطه."""
        lines = _lines()
        call = _index(lines, "call :find_python")
        use = _index(lines, 'explorer_menu.py" --unregister-shell')
        self.assertLess(call, use,
                        "uninstall.bat uses PYEXE before it looks for the interpreter")
        self.assertIn(":find_python", lines, "uninstall.bat has no find_python subroutine")

    def test_the_search_is_the_same_one_setup_does(self):
        """نفس الترتيب اللي في setup.bat: py -3.11 الأول، وبعدها مسارات التسطيب."""
        body = _body()
        start = body.index(":find_python")
        subroutine = body[start:]
        self.assertIn('set "PYEXE=py"', subroutine)
        self.assertIn('set "PYARGS=-3.11"', subroutine)
        self.assertIn("Programs\\Python\\Python311\\python.exe", subroutine)
        self.assertIn('set "PYEXE="', subroutine,
                      "the subroutine does not clear a stale value before it searches")

    def test_an_interpreter_that_is_not_there_is_said_out_loud(self):
        """ما ينفعش يعدّي في صمت: المفتاح بيفضل، والقارئ لازم يعرف."""
        body = _body()
        self.assertIn("could not be removed", body,
                      "the uninstaller does not say when it could not unregister")
        self.assertIn("if not defined PYEXE goto :menu_no_python", body,
                      "the unregister runs without checking that an interpreter was found")

    def test_the_old_form_with_the_variable_unset_is_gone(self):
        """الحارس على الصيغة القديمة: PYEXE على طول في نفس السطر = مفيش تدوير."""
        for line in _lines():
            if line.strip().startswith("REM"):
                continue
            if "--unregister-shell" in line:
                self.assertNotIn('"%PYEXE%" "%DEST%', line,
                                 "the unregister still uses PYEXE without resolving it")


if __name__ == "__main__":
    unittest.main(verbosity=2)
