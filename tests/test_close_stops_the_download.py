# -*- coding: utf-8 -*-
"""الإغلاق بيوقف التنزيل، والتنزيل ملك حد.

العيب اللي الاختبار ده بيمنعه: `cancel()` كانت بترجع فورًا لو مفيش شغل في
الطابور (`busy`) ولا مزامنة، والتنزيل مش بيعلّم على الاتنين - فتنزيل موديل
شغّال كان بيفضل شغّال بعد ما المستخدم يقفل، ومفيش حاجة بتملكه عشان توقفه.
و`_download_runner` ما كانش في قايمة اللي `cancel()` بتلغيها أصلًا.

الفحص على الشجرة نفسها (AST) مش على سلوك الواجهة: النافذة محتاجة PySide6،
والقاعدة اللي بتتكسر هنا هي «الإغلاق بينده cancel، وcancel بتوصل للتنزيل» -
وده بيتشاف من الكود من غير ما نشغّل واجهة.
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOW = os.path.join(ROOT, "subflow_qt", "window.py")


def _tree():
    with open(WINDOW, encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename="subflow_qt/window.py")


def _method(name):
    for node in ast.walk(_tree()):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError("no %s in subflow_qt/window.py" % name)


def _calls(node):
    found = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
            found.add(child.func.attr)
    return found


def _guard_names(node):
    """أسماء أول شرط رجوع في الدالة: `if not (...): return`.

    الحارس اللي بيرجّع بدري هو المكان اللي التنزيل كان بيضيع فيه: `busy` و
    `_syncing` بس، والتنزيل مش بيعلّم على واحد منهم.
    """
    for child in ast.walk(node):
        if isinstance(child, ast.If) and isinstance(child.test, ast.UnaryOp) \
                and isinstance(child.test.op, ast.Not):
            return {name.id for name in ast.walk(child.test)
                    if isinstance(name, ast.Name)}
    return set()


class CloseStopsTheDownloadTest(unittest.TestCase):
    def test_cancel_stops_the_download(self):
        cancel = _method("cancel")
        self.assertIn("_download_stop", _calls(cancel),
                      "cancel() no longer stops the download runner: closing the "
                      "window during a model download leaves it running with "
                      "nothing owning it")

    def test_the_early_return_knows_about_the_download(self):
        cancel = _method("cancel")
        names = _guard_names(cancel)
        self.assertTrue(names, "cancel() has no early-return guard any more")
        self.assertTrue(any("download" in name for name in names),
                        "cancel() returns before it reaches the download when "
                        "nothing is busy or syncing, and a download sets neither: "
                        "guard names were %s" % sorted(names))

    def test_the_download_stop_cancels_the_runner_it_holds(self):
        stop = _method("_download_stop")
        self.assertIn("cancel", _calls(stop),
                      "_download_stop no longer cancels the runner it holds")

    def test_the_close_path_reaches_cancel(self):
        """الإغلاق بيمر على cancel، وإلا كل اللي فوق مش بيوصل للمستخدم.

        الطريق اللي في الكود: `_close_app` بينده `_begin_stopping_close`، وهي
        اللي بتنده `cancel()`. الاتنين بيتأكدوا، لأن كسر أي وصلة بيقطع الإغلاق
        عن التنزيل.
        """
        self.assertIn("_begin_stopping_close", _calls(_method("_close_app")),
                      "_close_app no longer starts the stopping sequence")
        self.assertIn("cancel", _calls(_method("_begin_stopping_close")),
                      "_begin_stopping_close no longer calls cancel(), so closing "
                      "the window does not stop the download")


if __name__ == "__main__":
    unittest.main()
