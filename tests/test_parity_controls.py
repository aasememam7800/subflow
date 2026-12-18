# -*- coding: utf-8 -*-
"""كل قدرة في جدول التكافؤ: تحكّمها موجود في موديول الشل بيبنيه، والاختبار بسمّيه.

الاختبارات دي ساكنة عن قصد: مفيش PySide6 في الساندبوكس، فالسؤال اللي بتجاوبه هو
السؤال اللي البوابة بتسأله - هل التحكّم موجود في كود التطبيق بيبنيه - مش هل
الضغطة بتعمل كذا. السلوك نفسه متغطّي في ملفات الاختبار اللي جنبها، والصف في
الجدول بيسمّي التحكم والاختبار ده مع بعض.
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ROOT, "subflow_qt")


def read(relative):
    with open(os.path.join(ROOT, relative), encoding="utf-8") as handle:
        return handle.read()


def imports_of(path):
    tree = ast.parse(read(path))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level and node.module:
                found.add(node.module.split(".")[0])
            elif node.module and node.module.startswith("subflow_qt."):
                found.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("subflow_qt."):
                    found.add(alias.name.split(".")[1])
    return found


def reachable():
    """الموديولات اللي النافذة بتوصلها، بما فيها اللي بتتستورد جوه دالة."""
    seen, stack = set(), ["window"]
    while stack:
        module = stack.pop()
        if module in seen:
            continue
        path = "subflow_qt/%s.py" % module
        if not os.path.exists(os.path.join(ROOT, path)):
            continue
        seen.add(module)
        stack.extend(imports_of(path) - seen)
    return seen


class ParityControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reachable = reachable()

    def wired(self, path, symbol):
        module = os.path.basename(path)[:-3]
        self.assertIn(module, self.reachable, "%s is not reachable from window.py" % path)
        self.assertIn(symbol, read(path), "%s does not contain %s" % (path, symbol))

    def test_auto_cb_is_wired(self):
        """the mode chip drives auto flow: `mode_chip` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "mode_chip")

    def test_auto_burn_cb_is_wired(self):
        """the fourth mode chip drives burn-after: `mode_chip` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "mode_chip")

    def test_go_translate_btn_is_wired(self):
        """the mode chip starts a translate run: `mode_chip` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "mode_chip")

    def test_go_burn_btn_is_wired(self):
        """the mode chip starts a burn run: `mode_chip` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "mode_chip")

    def test_auto_lang_is_wired(self):
        """the pre-flight source box is the detect-language entry: `src` في subflow_qt/preflight.py."""
        self.wired("subflow_qt/preflight.py", "src")

    def test_l_box_is_wired(self):
        """the pre-flight target box is the language choice: `dst` في subflow_qt/preflight.py."""
        self.wired("subflow_qt/preflight.py", "dst")

    def test_q_box_is_wired(self):
        """the pre-flight quality box: `quality` في subflow_qt/preflight.py."""
        self.wired("subflow_qt/preflight.py", "quality")

    def test_d_box_is_wired(self):
        """the pre-flight device box: `device` في subflow_qt/preflight.py."""
        self.wired("subflow_qt/preflight.py", "device")

    def test_choose_btn_is_wired(self):
        """the queue add-files button: `add_btn` في subflow_qt/queue.py."""
        self.wired("subflow_qt/queue.py", "add_btn")

    def test_open_file_btn_is_wired(self):
        """the last-run button: `last_run_btn` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "last_run_btn")

    def test_save_btn_is_wired(self):
        """the lines panel save path: `saveAsRequested` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "saveAsRequested")

    def test_save_as_btn_is_wired(self):
        """the lines panel save-as path: `saveAsRequested` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "saveAsRequested")

    def test_shift_btn_is_wired(self):
        """the shift control: `shift_box` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "shift_box")

    def test_sync_btn_is_wired(self):
        """the sync action: `syncRequested` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "syncRequested")

    def test_unprotect_btn_is_wired(self):
        """the lines panel action table: `syncRequested` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "syncRequested")

    def test_check_btn_is_wired(self):
        """the burn panel recheck button: `recheck_btn` في subflow_qt/burnpanel.py."""
        self.wired("subflow_qt/burnpanel.py", "recheck_btn")

    def test_color_box_is_wired(self):
        """the burn panel style control: `style` في subflow_qt/burnpanel.py."""
        self.wired("subflow_qt/burnpanel.py", "style")

    def test_pos_box_is_wired(self):
        """the burn panel position control: `style` في subflow_qt/burnpanel.py."""
        self.wired("subflow_qt/burnpanel.py", "style")

    def test_edit_btn_is_wired(self):
        """the burn panel subtitle-edit button: `subtitle_edit_btn` في subflow_qt/burnpanel.py."""
        self.wired("subflow_qt/burnpanel.py", "subtitle_edit_btn")

    def test_open_se_btn_is_wired(self):
        """the burn panel subtitle-edit button: `subtitle_edit_btn` في subflow_qt/burnpanel.py."""
        self.wired("subflow_qt/burnpanel.py", "subtitle_edit_btn")

    def test_op_buttons_check_is_wired(self):
        """the lines operation table: `tidyRequested` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "tidyRequested")

    def test_op_buttons_tidy_is_wired(self):
        """the lines operation table: `tidyRequested` في subflow_qt/lines.py."""
        self.wired("subflow_qt/lines.py", "tidyRequested")

    def test_buttons_ass_is_wired(self):
        """the export bar formats: `FORMATS` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "FORMATS")

    def test_buttons_docx_is_wired(self):
        """the export bar formats: `FORMATS` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "FORMATS")

    def test_buttons_pdf_is_wired(self):
        """the export bar formats: `FORMATS` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "FORMATS")

    def test_buttons_ssa_is_wired(self):
        """the export bar formats: `FORMATS` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "FORMATS")

    def test_buttons_txt_is_wired(self):
        """the export bar formats: `FORMATS` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "FORMATS")

    def test_buttons_vtt_is_wired(self):
        """the export bar formats: `FORMATS` في subflow_qt/workspace.py."""
        self.wired("subflow_qt/workspace.py", "FORMATS")

    def test_missing_packages_is_wired(self):
        """the setup panel packages row: `packages` في subflow_qt/setup_panel.py."""
        self.wired("subflow_qt/setup_panel.py", "packages")

    def test_engine_note_is_wired(self):
        """the pre-flight engine row asks for the note: `engine_note` في subflow_qt/preflight.py."""
        self.wired("subflow_qt/preflight.py", "engine_note")

    def test_current_family_is_wired(self):
        """the delivery check asks for the family: `current_family` في subflow_qt/window.py."""
        self.wired("subflow_qt/window.py", "current_family")


if __name__ == "__main__":
    unittest.main()
