# -*- coding: utf-8 -*-
"""خطوات PowerShell في الـworkflows بتتفك، مش بتتنفّذ.

`"$built: the resource was written as zeros"` شكلها سليم في YAML وبتفشل في
PowerShell عند أول تحليل: `$name:` متغير باسم درايف، فالخطوة كلها ما بتتفكش،
وكل الخطوات اللي بعدها بتتشال معاها. اللي مسكها كان الـrunner، بعد ما البناء
بقى أحمر - والمفروض تمسكها اختبارات هنا.

الاختبار ده بيطلّع كل بلوك `shell: pwsh` أو `shell: powershell` من الـworkflows
وبيسأل PowerShell نفسه يفكهم من غير ما ينفّذهم. لو pwsh مش موجود على الجهاز
بيتخطّى بسبب مكتوب: الفحص ده بيشتغل على الـrunner، زي أي حاجة بتشغّل shell.

الاستخراج بالسطور مش بـYAML: مفيش اعتماد على PyYAML في بيئة الاختبار.
"""
import glob
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
SHELLS = ("pwsh", "powershell")

# GitHub بيستبدل `${{ ... }}` قبل ما PowerShell يشوف السكربت، فالسكربت اللي
# بيوصل للـrunner مش فيه أقواس مزدوجة. التحليل بيحاكي ده: أي تعبير بيتشال ويحل
# مكانه نص عادي، وإلا كل خطوة بتستخدم متغير مصفوفة تتحسب غلط.
EXPRESSION = re.compile(r"\$\{\{[^}]*\}\}")


def substituted(text):
    """The script as PowerShell sees it: GitHub expressions already replaced."""
    return EXPRESSION.sub("expression", str(text or ""))


PARSE = ("$tokens = $null; $errors = $null; "
         "[void][System.Management.Automation.Language.Parser]::ParseFile("
         "$env:INSTINCT_PS_FILE, [ref]$tokens, [ref]$errors); "
         "if ($errors.Count -gt 0) { "
         "$errors | ForEach-Object { Write-Output ('line ' + $_.Extent.StartLineNumber "
         "+ ': ' + $_.Message) }; exit 1 }")


def blocks(text):
    """Every PowerShell run block in one workflow file, dedented, in order."""
    lines = str(text or "").splitlines()
    found = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if stripped in ("shell: pwsh", "shell: powershell") or stripped in (
                "shell: pwsh\n", "shell: powershell\n"):
            # العلامة دي بتسبق الـrun في نفس الخطوة، و`run: |` هو اللي بعدها
            block_start = None
            for follow in range(index + 1, min(index + 6, len(lines))):
                if lines[follow].strip() in ("run: |", "run: >", "run: |-"):
                    block_start = follow + 1
                    break
            if block_start is None:
                index += 1
                continue
            indent = len(lines[block_start]) - len(lines[block_start].lstrip())
            body = []
            cursor = block_start
            while cursor < len(lines):
                current = lines[cursor]
                if current.strip() and (len(current) - len(current.lstrip())) < indent:
                    break
                body.append(current[indent:] if current.strip() else "")
                cursor += 1
            found.append("\n".join(body))
            index = cursor
            continue
        index += 1
    return found


def parse_problems(text):
    """What PowerShell says is wrong with one block, as lines. [] means it parses."""
    powershell = shutil.which("pwsh")
    if powershell is None:
        return None
    handle, path = tempfile.mkstemp(suffix=".ps1")
    os.close(handle)
    try:
        with open(path, "w", encoding="utf-8") as out:
            out.write(substituted(text))
        env = dict(os.environ)
        env["INSTINCT_PS_FILE"] = path
        finished = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", PARSE],
            capture_output=True, text=True, env=env, timeout=120)
        if finished.returncode == 0:
            return []
        output = (finished.stdout or "") + (finished.stderr or "")
        return [line for line in output.splitlines() if line.strip()]
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def workflow_files():
    return sorted(glob.glob(os.path.join(WORKFLOWS, "*.yml")))


class TheExtraction(unittest.TestCase):
    def test_a_pwsh_block_is_found_and_dedented(self):
        text = "\n".join([
            "      - name: Step",
            "        shell: pwsh",
            "        run: |",
            "          $a = 1",
            "          Write-Output $a",
            "      - name: Next",
            "        run: echo done",
        ])
        self.assertEqual(blocks(text), ["$a = 1\nWrite-Output $a"])

    def test_a_powershell_block_is_found_too(self):
        text = "\n".join([
            "      - name: Step",
            "        shell: powershell",
            "        run: |",
            "          Get-Date",
        ])
        self.assertEqual(blocks(text), ["Get-Date"])

    def test_a_bash_block_is_not_collected(self):
        text = "\n".join([
            "      - name: Step",
            "        shell: bash",
            "        run: |",
            "          echo hi",
        ])
        self.assertEqual(blocks(text), [])

    def test_the_workflows_have_powershell_blocks_to_check(self):
        total = sum(len(blocks(read(path))) for path in workflow_files())
        self.assertGreater(total, 0, "no PowerShell block found: the extraction is wrong")


@unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed: this check runs where PowerShell does")
class TheParse(unittest.TestCase):
    def test_every_powershell_step_parses(self):
        problems = []
        for path in workflow_files():
            for number, block in enumerate(blocks(read(path)), 1):
                found = parse_problems(block)
                if found:
                    problems.append("%s block %d: %s"
                                    % (os.path.basename(path), number, "; ".join(found[:3])))
        self.assertEqual(problems, [])

    def test_a_github_expression_is_substituted_before_parsing(self):
        # الخطوات الحقيقية فيها ${{ matrix.shard }}، وده مش PowerShell.
        block = "python tool.py --shard ${{ matrix.shard }} --of 4"
        self.assertEqual(parse_problems(block), [])

    def test_a_scoped_variable_name_is_refused(self):
        # الشكل اللي فشل على الـrunner: $built: بيتقري متغير باسم درايف.
        self.assertTrue(parse_problems('Write-Error "carries $built: zeros"'))

    def test_the_braced_form_parses(self):
        self.assertEqual(parse_problems('Write-Error "carries ${built}: zeros"'), [])


if __name__ == "__main__":
    unittest.main()
