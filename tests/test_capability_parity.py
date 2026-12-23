# -*- coding: utf-8 -*-
"""اختبارات بوّابة تكافؤ القدرات نفسها (tools/capability_parity.py).

البوّابة بتقارن سطح القدرات اللي main بيوصّلها بسطح الفرع. الاختبارات دي
بتبني مستودع صغير مؤقت فيه main وفرع، وبتتأكد إن البوّابة بتفشل لما قدرة
تضيع، وبتعدّي لما القدرة اتبنت باسم تاني بنفس النص، وبتفشل تاني لو الـ
allowlist اتاخد كطريقة لتغميض البناء.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "capability_parity.py")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import capability_parity  # noqa: E402  (the one "delete this tree" implementation)

MAIN_FILES = {
    "subflow_qt_main.py": (
        "from subflow_qt.window import MainWindow\n"
        "\n"
        "\n"
        "def main():\n"
        "    return MainWindow()\n"
    ),
    "subflow_qt/__init__.py": "",
    "subflow_qt/widgets.py": (
        "from PySide6 import QtWidgets\n"
        "\n"
        "\n"
        "def button(text, name='Ghost'):\n"
        "    return QtWidgets.QPushButton(text)\n"
    ),
    "subflow_qt/window.py": (
        "from PySide6 import QtWidgets\n"
        "\n"
        "from .pages import Page\n"
        "\n"
        "\n"
        "class MainWindow(QtWidgets.QMainWindow):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        "        self.page = Page()\n"
        "        row = QtWidgets.QVBoxLayout()\n"
        "        row.addWidget(self.page)\n"
    ),
    "subflow_qt/pages.py": (
        "from PySide6 import QtWidgets\n"
        "\n"
        "from .widgets import button\n"
        "\n"
        "\n"
        "class Page(QtWidgets.QWidget):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        "        row = QtWidgets.QHBoxLayout()\n"
        "        self.save_btn = button('')\n"
        "        self.sync_btn = button('')\n"
        "        row.addWidget(self.save_btn)\n"
        "        row.addWidget(self.sync_btn)\n"
        "        self.save_btn.clicked.connect(self.save)\n"
        "        self.sync_btn.clicked.connect(self.sync_with_video)\n"
        "\n"
        "    def retranslate(self):\n"
        "        self.save_btn.setText('Save')\n"
        "        self.sync_btn.setText('Sync')\n"
        "\n"
        "    def save(self):\n"
        "        return self.engine.save_things()\n"
        "\n"
        "    def sync_with_video(self):\n"
        "        return self.engine.sync_with_video()\n"
    ),
    "engine.py": (
        "def save_things():\n"
        "    return 1\n"
        "\n"
        "\n"
        "def sync_with_video():\n"
        "    return 2\n"
    ),
    "tests/test_ui.py": (
        "from subflow_qt.window import MainWindow\n"
        "\n"
        "\n"
        "def test_the_page_drives_the_engine():\n"
        "    engine = FakeEngine()\n"
        "    window = MainWindow(engine)\n"
        "    window.page.save_btn.click()\n"
        "    window.page.sync_btn.click()\n"
        "    engine.save_things()\n"
        "    engine.sync_with_video()\n"
    ),
}

# الفرع: زر المزامنة اتشال، وزر الحفظ اتبنى باسم تاني بنفس النص،
# والحفظ مابقاش بينادي المحرك.
BRANCH_FILES = {
    "subflow_qt/pages.py": (
        "from PySide6 import QtWidgets\n"
        "\n"
        "from .widgets import button\n"
        "\n"
        "\n"
        "class Page(QtWidgets.QWidget):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        "        row = QtWidgets.QHBoxLayout()\n"
        "        self.store_btn = button('')\n"
        "        row.addWidget(self.store_btn)\n"
        "        self.store_btn.clicked.connect(self.save)\n"
        "\n"
        "    def retranslate(self):\n"
        "        self.store_btn.setText('Save')\n"
        "\n"
        "    def save(self):\n"
        "        return True\n"
        "\n"
        "    def sync_with_video(self):\n"
        "        return self.engine.sync_with_video()\n"
    ),
}


def git(repo, *args):
    out = subprocess.run(["git", "-C", repo,
                          "-c", "user.email=tests@example.invalid",
                          "-c", "user.name=parity tests"] + list(args),
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), out.stderr))
    return out.stdout


def write_tree(repo, files):
    for relative, text in files.items():
        path = os.path.join(repo, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


def make_repo(tmp):
    """main, then a branch off it that loses one control and one engine call."""
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    write_tree(repo, MAIN_FILES)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "main")
    git(repo, "checkout", "-q", "-b", "feature")
    write_tree(repo, BRANCH_FILES)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feature")
    return repo


def run_tool(repo, *args):
    out = subprocess.run([sys.executable, TOOL, "--repo", repo] + list(args),
                         capture_output=True, text=True)
    return out


QUEUE_MODULE = (
    "from PySide6 import QtWidgets, QtCore\n"
    "\n"
    "\n"
    "class QueueRow(QtWidgets.QWidget):\n"
    "    def __init__(self, entry):\n"
    "        super().__init__()\n"
    "        self.name = QtWidgets.QLabel(entry)\n"
    "\n"
    "\n"
    "class QueuePanel(QtWidgets.QWidget):\n"
    "    def __init__(self, batch):\n"
    "        super().__init__()\n"
    "        self.title = QtWidgets.QLabel('Queue')\n"
    "        self.area = QtWidgets.QScrollArea()\n"
    "        self.holder = QtWidgets.QWidget()\n"
    "        self.rows_layout = QtWidgets.QVBoxLayout(self.holder)\n"
    "        self.area.setWidget(self.holder)\n"
    "        self.rows = []\n"
    "        self.fill(batch)\n"
    "\n"
    "    def fill(self, batch):\n"
    "        for entry in batch.files:\n"
    "            row = QueueRow(entry.path)\n"
    "            self.rows.append(row)\n"
    "            self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)\n"
)


class RowListTest(unittest.TestCase):
    """صندوق بيتكرر جواه صف = قايمة، مش حاوية مخفية."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="parity-rows-")
        self.addCleanup(capability_parity.remove_tree, self.tmp)

    def analyse(self, source):
        path = os.path.join(self.tmp, "queue.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        factories, widget_classes = {"button": "button", "label": "text"}, {"QueueRow", "QueuePanel"}
        return capability_parity.analyse_module(path, "subflow_qt.queue", factories, widget_classes)

    def test_a_scroll_area_of_repeated_rows_is_a_list(self):
        module = self.analyse(QUEUE_MODULE)
        panel = [item for item in module.classes if item.name == "QueuePanel"][0]
        self.assertEqual(panel.controls["area"]["kind"], "list",
                         "a scroll area filled with a row widget per item is a list control")

    def test_a_scroll_area_with_no_repeated_row_stays_a_container(self):
        module = self.analyse(QUEUE_MODULE.replace(
            "        for entry in batch.files:\n"
            "            row = QueueRow(entry.path)\n"
            "            self.rows.append(row)\n"
            "            self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)\n",
            "        self.rows_layout.addWidget(QtWidgets.QLabel('empty'))\n"))
        panel = [item for item in module.classes if item.name == "QueuePanel"][0]
        self.assertNotEqual(panel.controls["area"]["kind"], "list",
                            "one label is not a list; the area stays a container")


class CapabilityParityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="parity-test-")
        self.repo = make_repo(self.tmp)
        self.allowlist = os.path.join(self.tmp, "allowlist.txt")

    def tearDown(self):
        # One implementation of "delete this tree": the tool's. Git objects are
        # read-only and Windows will not delete a read-only file, which is
        # exactly what that helper exists for.
        capability_parity.remove_tree(self.tmp)

    def report(self, *args):
        out = run_tool(self.repo, "--main-ref", "main", "--target-ref", "feature",
                       "--allowlist", self.allowlist, "--json", *args)
        return out, (json.loads(out.stdout) if out.stdout.strip() else None)

    def write_allowlist(self, text):
        with open(self.allowlist, "w", encoding="utf-8") as handle:
            handle.write(text)

    # ---- a loss is a red build
    def test_a_control_the_branch_drops_fails_the_build(self):
        out, report = self.report()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("ui-control:sync_btn", report["open_losses"])
        self.assertIn("ui-control:sync_btn", [item["id"] for item in report["lost"]])

    def test_an_engine_entry_nothing_calls_any_more_fails_the_build(self):
        out, report = self.report()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("engine:save_things", report["open_losses"])
        detail = [item for item in report["lost"] if item["id"] == "engine:save_things"][0]
        self.assertIn("nothing the app builds calls it", detail["detail"])

    # ---- the same control rebuilt under another name is not a loss
    def test_a_control_rebuilt_under_a_new_name_with_the_same_label_is_reached(self):
        out, report = self.report()
        lost = [item["id"] for item in report["lost"]]
        self.assertNotIn("ui-control:save_btn", lost)
        self.assertGreaterEqual(report["capabilities"]["reached_by_label"], 1)

    # ---- the report says what it compared
    def test_the_report_shows_the_refs_and_the_counts_it_compared(self):
        out, report = self.report()
        self.assertEqual(len(report["main_sha"]), 40)
        self.assertEqual(len(report["target_sha"]), 40)
        self.assertGreaterEqual(report["main"]["test_files"], 1)
        self.assertGreaterEqual(report["main"]["counts"]["controls"], 2)
        self.assertGreaterEqual(report["target_counts"]["controls"], 1)
        self.assertEqual(report["allowlist"]["entries"], 0)
        self.assertIn("what it cannot see", report["limits"])
        text = run_tool(self.repo, "--main-ref", "main", "--target-ref", "feature",
                        "--allowlist", self.allowlist).stdout
        self.assertIn(report["main_sha"], text)
        self.assertIn("capabilities", text)

    # ---- the allowlist is a written decision, and only that
    def test_an_allowlisted_loss_with_a_written_decision_passes_and_is_counted(self):
        # قرار واحد بيغطي القدرات التلاتة اللي الفرع ضيّعها
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "capability: engine:save_things\n"
            "capability: engine:sync_with_video\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: the sync button and its engine call come back on the shell\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(report["allowlist"]["entries"], 3)
        self.assertEqual(report["allowlist"]["by_decision"], {"restore": 3})
        self.assertTrue([item for item in report["lost"]
                         if item["id"] == "ui-control:sync_btn"][0]["allowlisted"])
        self.assertEqual(report["open_losses"], [])

    def test_an_entry_without_a_decision_or_an_expiry_fails_the_build(self):
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "reason: just leave it out for now\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 1)
        self.assertTrue(report["allowlist"]["problems"])

    def test_an_expired_entry_fails_the_build_again(self):
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "decision: hold\n"
            "decided-by: the person who owns the app\n"
            "expires: 2000-01-01\n"
            "reason: waiting on a decision that never came back\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 1)
        self.assertEqual([item["capability"] for item in report["allowlist"]["expired"]],
                         ["ui-control:sync_btn"])

    def test_an_entry_for_a_capability_that_is_reached_again_fails_the_build(self):
        self.write_allowlist(
            "capability: ui-control:save_btn\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: this one was rebuilt, so the entry should have been deleted\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 1)
        self.assertEqual(report["allowlist"]["stale"], ["ui-control:save_btn"])

    def test_a_missing_blank_line_between_two_entries_fails_the_build(self):
        # A block ends at a blank line. Without it the second entry's
        # `decision:` and `reason:` are read as part of the first, so one written
        # decision is judged under another capability's reason.
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: the sync button comes back on the shell\n"
            "capability: engine:save_things\n"
            "capability: engine:sync_with_video\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: the engine calls come back with it\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        problems = "\n".join(report["allowlist"]["problems"])
        self.assertIn("already set at line", problems)
        self.assertIn("missing blank line", problems)
        self.assertIn("decision:", problems)

    def test_the_same_two_entries_with_their_blank_line_pass(self):
        # The control for the test above: same text, one blank line, green.
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: the sync button comes back on the shell\n"
            "\n"
            "capability: engine:save_things\n"
            "capability: engine:sync_with_video\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: the engine calls come back with it\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(report["allowlist"]["entries"], 3)
        self.assertEqual(report["allowlist"]["problems"], [])

    # ---- replaced: a decision, but only while the replacement is real and reached
    def test_a_replaced_entry_holds_while_its_replacement_is_reached(self):
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "replaced-by: ui-control:save_btn\n"
            "decision: replaced\n"
            "decided-by: the person who owns the app\n"
            "reason: saving replaced syncing, and the save control is on screen\n"
            "\n"
            "capability: engine:save_things\n"
            "capability: engine:sync_with_video\n"
            "decision: restore\n"
            "decided-by: the person who owns the app\n"
            "expires: 2099-01-01\n"
            "reason: both engine calls come back with the buttons above\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(report["allowlist"]["replaced"],
                         [{"capability": "ui-control:sync_btn",
                           "replaced_by": ["ui-control:save_btn"]}])
        self.assertEqual(report["allowlist"]["lapsed"], [])
        self.assertEqual(report["open_losses"], [])

    def test_a_replaced_entry_whose_replacement_is_not_reached_leaves_the_loss_open(self):
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "replaced-by: ui-control:nowhere_btn\n"
            "decision: replaced\n"
            "decided-by: the person who owns the app\n"
            "reason: this names a control the branch does not build at all\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 1)
        self.assertIn("ui-control:sync_btn", report["open_losses"])
        self.assertEqual(report["allowlist"]["lapsed"],
                         [{"capability": "ui-control:sync_btn",
                           "missing": ["ui-control:nowhere_btn"],
                           "where": report["allowlist"]["lapsed"][0]["where"]}])

    def test_a_replaced_entry_without_a_named_replacement_fails_the_build(self):
        self.write_allowlist(
            "capability: ui-control:sync_btn\n"
            "decision: replaced\n"
            "decided-by: the person who owns the app\n"
            "reason: the button is gone and something else does the job somewhere\n")
        out, report = self.report()
        self.assertEqual(out.returncode, 1)
        self.assertTrue(any("replaced-by" in problem
                            for problem in report["allowlist"]["problems"]))

    # ---- an allowlist entry may record a surface main lost, but not point at nothing
    def _notes_branch(self):
        """فرع بيغيّر ملف مش من ملفات الـdigest: الشجرتين متطابقتين بايتيًا."""
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-q", "-b", "notes")
        with open(os.path.join(self.repo, "NOTES.md"), "w", encoding="utf-8") as handle:
            handle.write("a commit that changes nothing the gate reads\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "notes only")

    def test_an_allowlist_entry_for_a_surface_main_lost_does_not_fail(self):
        # القدرة نفسها مش في main (السطح اتغيّر)، لكن الحاجة اللي بتعمل الشغل
        # موجودة: ده سجل قرار، وما بيفشلش. الشجرتين متطابقتين، فمفيش سبب فشل
        # تاني، والنتيجة بتقيس المدخل وحده.
        self._notes_branch()
        self.write_allowlist(
            "capability: ui-registry:nav[gone]\n"
            "replaced-by: ui-control:save_btn\n"
            "decision: replaced\n"
            "decided-by: someone, 2026-12-17\n"
            "reason: the shell replaced the page; save_btn does the job now\n")
        out = run_tool(self.repo, "--main-ref", "main", "--target-ref", "notes",
                       "--allowlist", self.allowlist, "--json")
        report = json.loads(out.stdout) if out.stdout.strip() else None
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(report["outcome"], "unchanged-validated")
        self.assertFalse(any("points at nothing" in problem
                             for problem in report["allowlist"]["problems"]),
                         report["allowlist"]["problems"])

    def test_an_allowlist_entry_whose_replacement_does_not_exist_fails(self):
        # نفس الشكل، بس الحاجة البديلة مش موجودة في main ولا بيوصّلها الفرع:
        # المدخل بيشاور على ولا حاجة، وده بيفشل - حتى والشجرتين متطابقتين.
        self._notes_branch()
        self.write_allowlist(
            "capability: ui-registry:nav[gone]\n"
            "replaced-by: ui-control:a_control_that_never_existed\n"
            "decision: replaced\n"
            "decided-by: someone, 2026-12-17\n"
            "reason: a record that points at nothing\n")
        out = run_tool(self.repo, "--main-ref", "main", "--target-ref", "notes",
                       "--allowlist", self.allowlist, "--json")
        report = json.loads(out.stdout) if out.stdout.strip() else None
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual(report["outcome"], "invalid")
        self.assertTrue(any("points at nothing" in problem
                            for problem in report["allowlist"]["problems"]),
                        report["allowlist"]["problems"])

    # ---- an empty derivation fails on its own, allowlist or not
    def test_an_empty_derivation_fails_even_with_an_empty_allowlist(self):
        repo = os.path.join(self.tmp, "empty")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        write_tree(repo, {
            "subflow_qt_main.py": (
                "from subflow_qt.window import MainWindow\n"
                "\n"
                "\n"
                "def main():\n"
                "    return MainWindow()\n"
            ),
            "subflow_qt/__init__.py": "",
            "subflow_qt/widgets.py": (
                "from PySide6 import QtWidgets\n"
                "\n"
                "\n"
                "def label(text='', name=None):\n"
                "    return QtWidgets.QLabel(text)\n"
            ),
            "subflow_qt/window.py": (
                "from PySide6 import QtWidgets\n"
                "from .pages import Page\n"
                "\n"
                "\n"
                "class MainWindow(QtWidgets.QMainWindow):\n"
                "    def __init__(self):\n"
                "        super().__init__()\n"
                "        self.page = Page()\n"
                "        QtWidgets.QVBoxLayout().addWidget(self.page)\n"
            ),
            "subflow_qt/pages.py": (
                "from PySide6 import QtWidgets\n"
                "from .widgets import label\n"
                "\n"
                "\n"
                "class Page(QtWidgets.QWidget):\n"
                "    def __init__(self):\n"
                "        super().__init__()\n"
                "        self.title = label('nothing to operate here')\n"
                "        QtWidgets.QVBoxLayout(self).addWidget(self.title)\n"
                "        self.engine.save_things()\n"
            ),
            "engine.py": "def save_things():\n    return 1\n",
            "tests/test_ui.py": (
                "from subflow_qt.window import MainWindow\n"
                "\n"
                "\n"
                "def test_nothing():\n"
                "    engine = FakeEngine()\n"
                "    MainWindow(engine)\n"
                "    engine.save_things()\n"
            ),
        })
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "main")
        out = run_tool(repo, "--main-ref", "main", "--target-ref", "main",
                       "--allowlist", self.allowlist)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertIn("no operable controls", out.stderr)

    # ---- two commits, same inputs: validated, not "nothing to compare"
    def test_two_commits_with_identical_inputs_are_validated_not_skipped(self):
        # a second branch off main that changes only a file the gate never reads
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-q", "-b", "notes")
        with open(os.path.join(self.repo, "NOTES.md"), "w", encoding="utf-8") as handle:
            handle.write("a commit that changes nothing the gate reads\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "notes only")
        out = run_tool(self.repo, "--main-ref", "main", "--target-ref", "notes",
                       "--allowlist", self.allowlist, "--json")
        report = json.loads(out.stdout) if out.stdout.strip() else None
        # المدخلات المتطابقة بقت حالة مسمّاة: التحقق من الجدول والاستثناءات
        # والانتهاء بيحصل في كل الأحوال، والنتيجة بتقول إن ده تحقق من السجلات
        # مش مقارنة تغيير.
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(report["outcome"], "unchanged-validated")
        self.assertTrue(report["ok"], "a validated unchanged tree is a pass")
        self.assertTrue(report["inputs"]["identical"])
        text = run_tool(self.repo, "--main-ref", "main", "--target-ref", "notes",
                        "--allowlist", self.allowlist)
        self.assertEqual(text.returncode, 0, text.stdout + text.stderr)
        self.assertIn("UNCHANGED AND VALIDATED", text.stdout)
        self.assertIn("no code difference was compared", text.stdout)
        self.assertIn(report["inputs"]["main_digest"], text.stdout)
        self.assertIn(report["inputs"]["target_digest"], text.stdout)
        self.assertNotIn("NOTHING WAS COMPARED", text.stdout)

    # ---- identical inputs do not exempt the records from validation
    def test_identical_inputs_still_fail_when_a_mapping_row_is_wrong(self):
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-q", "-b", "notes")
        with open(os.path.join(self.repo, "NOTES.md"), "w", encoding="utf-8") as handle:
            handle.write("a commit that changes nothing the gate reads\n")
        # صف في الجدول بيدّعي إنه وصّل القدرة باختبار مش موجود: التحقق لازم
        # يمسكه حتى والتطابق البايتي بين الشجرتين قايم. الجدول مش من ملفات
        # الـdigest، فكتابته مش بتغيّر التطابق.
        os.makedirs(os.path.join(self.repo, "docs"), exist_ok=True)
        mapping = os.path.join(self.repo, "docs", "parity-mapping.md")
        with open(mapping, "w", encoding="utf-8") as handle:
            handle.write(
                "## The mapping the gate reads\n"
                "\n"
                "| capability | status | where | test |\n"
                "|---|---|---|---|\n"
                "| `ui-control:save_btn` | reached | subflow_qt/widgets.py:button | "
                "tests/test_ui.py::test_a_test_that_was_never_written |\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "notes only, and a broken mapping row")
        out = run_tool(self.repo, "--main-ref", "main", "--target-ref", "notes",
                       "--allowlist", self.allowlist, "--json")
        report = json.loads(out.stdout) if out.stdout.strip() else None
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual(report["outcome"], "invalid")
        self.assertFalse(report["ok"])
        self.assertTrue(any("test_a_test_that_was_never_written" in problem
                            for problem in report["mapping"]["problems"]),
                        report["mapping"]["problems"])

    # ---- an empty surface on the target side is a broken extraction
    def test_an_empty_target_surface_is_rejected_rather_than_compared(self):
        # سطح فاضي على ناحية الهدف: استخراج مكسور، مش فرع مالوش حاجة تتقارن.
        # شجرة فيها الحزمة بس من غير أي عنصر يشتغل عليه.
        empty = os.path.join(self.tmp, "empty-target")
        write_tree(empty, {
            "subflow_qt_main.py": (
                "from subflow_qt.window import MainWindow\n"
                "\n"
                "\n"
                "def main():\n"
                "    return MainWindow()\n"
            ),
            "subflow_qt/__init__.py": "",
            "subflow_qt/widgets.py": (
                "from PySide6 import QtWidgets\n"
                "\n"
                "\n"
                "def label(text='', name=None):\n"
                "    return QtWidgets.QLabel(text)\n"
            ),
            "subflow_qt/window.py": (
                "from PySide6 import QtWidgets\n"
                "from .pages import Page\n"
                "\n"
                "\n"
                "class MainWindow(QtWidgets.QMainWindow):\n"
                "    def __init__(self):\n"
                "        super().__init__()\n"
                "        self.page = Page()\n"
                "        QtWidgets.QVBoxLayout().addWidget(self.page)\n"
            ),
            "subflow_qt/pages.py": (
                "from PySide6 import QtWidgets\n"
                "from .widgets import label\n"
                "\n"
                "\n"
                "class Page(QtWidgets.QWidget):\n"
                "    def __init__(self):\n"
                "        super().__init__()\n"
                "        self.title = label('nothing to operate here')\n"
                "        QtWidgets.QVBoxLayout(self).addWidget(self.title)\n"
            ),
            "engine.py": "def save_things():\n    return 1\n",
            "tests/test_ui.py": (
                "from subflow_qt.window import MainWindow\n"
                "\n"
                "\n"
                "def test_nothing():\n"
                "    MainWindow(FakeEngine())\n"
            ),
        })
        out = run_tool(self.repo, "--main-ref", "main", "--target", empty,
                       "--allowlist", self.allowlist)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertIn("no operable controls in the target", out.stderr)

    # ---- a check that cannot compare says so instead of passing
    def test_an_unknown_ref_is_an_error_not_a_pass(self):
        out = run_tool(self.repo, "--main-ref", "no-such-branch", "--target-ref", "feature")
        self.assertEqual(out.returncode, 2)
        self.assertIn("could not run", out.stderr)


if __name__ == "__main__":
    unittest.main()
