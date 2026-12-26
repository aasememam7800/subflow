# -*- coding: utf-8 -*-
"""الرقم اللي جوّه الـexe بيتقرا من الملف المبني، ومقارنته بتفصل إصدار عن إصدار.

tools/version_stamp.py بيكتب المورد، وده بيثبت إن المورد مكتوب. إن ويندوز يقراه
من الـexe اللي بنشحنه ده ادعاء تاني، والخطوة اللي في CI هي اللي بتفحصه.

والمقارنة نفسها لازم تكون بالأرقام مش بالبادئة: 4.0.10 بتبدأ بـ4.0.1 وهي بناء
تاني. والمرجع جوّه الأداة نفسها: مفيش طريقة تقول لها رقم تاني، لأن فحص بيقبل
يتقال له رقم غير اللي اتبنى مش فحص.

الاختبارات دي بتفشل على الكود القديم: مفيش خطوة في الوركفلو، ومفيش
version_stamp.readback_problems ولا stamp_mismatch.
"""
import os
import re
import shutil
import subprocess
import tempfile
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import version_stamp

WORKFLOW = os.path.join(".github", "workflows", "build-windows.yml")
MODULE = os.path.join("tools", "version_stamp.py")


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def _verifier(file_version, product_version, raw_file_version):
    """بنفس المسار اللي CI بيمشيه: مفيش --expected، الرقم من APP_VERSION."""
    return version_stamp.main(["--verify-stamp",
                               "--file-version", file_version,
                               "--product-version", product_version,
                               "--raw-file-version", raw_file_version])


def _run(*args):
    return subprocess.run([sys.executable, MODULE, "--verify-stamp"] + list(args),
                          cwd=ROOT, capture_output=True, text=True)


class TheReadBack(unittest.TestCase):
    def test_the_workflow_reads_the_version_back(self):
        self.assertEqual(version_stamp.readback_problems(_read(WORKFLOW)), [])

    def test_the_step_opens_the_exe_it_is_shipping(self):
        block = version_stamp.step_block(_read(WORKFLOW), version_stamp.READBACK_STEP)
        self.assertTrue(block)
        # The exe the readback opens has to be the one the Qt spec builds. Typing the
        # name here instead is how this step kept reading dist\SubFlow4\SubFlow4.exe
        # after the exe became Mihbar4.exe: the check agreed with the stale path.
        # الـspec بياخد الاسم من brand، مش نص مكتوب بالإيد - فالقارئ بيحلّه
        # بنفس الطريقة اللي PyInstaller بيحلّه بيها.
        import brand
        match = re.search(r'^\s+name=(?:"([^"]+)"|brand\.PRODUCT_NAME)', _read("subflow_qt.spec"), re.M)
        self.assertTrue(match, "subflow_qt.spec has no EXE name= line")
        name = match.group(1) or brand.PRODUCT_NAME
        self.assertIn(r"dist\%s\%s.exe" % (name, name), block)
        self.assertIn("VersionInfo", block)

    def test_the_step_asks_the_tested_comparison(self):
        # الخطوة بتقرا الحقول وبتبعتهم للمقارنة المختبرة، مش بتطبعهم وخلاص
        block = version_stamp.step_block(_read(WORKFLOW), version_stamp.READBACK_STEP)
        self.assertIn("--verify-stamp", block)
        for field in ("FileVersion", "ProductVersion", "FileVersionRaw"):
            self.assertIn("$($info.%s)" % field, block, field)

    def test_the_step_ends_on_the_verifiers_exit_code(self):
        block = version_stamp.step_block(_read(WORKFLOW), version_stamp.READBACK_STEP)
        self.assertIn("exit $LASTEXITCODE", block)

    def test_a_workflow_without_the_step_is_refused(self):
        problems = version_stamp.readback_problems("      - name: Build\n        run: x\n")
        self.assertTrue(problems)
        self.assertIn(version_stamp.READBACK_STEP, problems[0])

    def test_a_step_that_cannot_fail_is_refused(self):
        workflow = "\n".join([
            "      - name: %s" % version_stamp.READBACK_STEP,
            "        run: |",
            "          Get-Item 'dist\\SubFlow4\\SubFlow4.exe'",
            "      - name: Build the installer",
            "        run: x",
        ])
        problems = version_stamp.readback_problems(workflow)
        self.assertTrue(any("VersionInfo" in text for text in problems), problems)
        self.assertTrue(any("FileVersionRaw" in text for text in problems), problems)
        self.assertTrue(any("--verify-stamp" in text for text in problems), problems)

    def test_a_step_that_prints_without_comparing_is_refused(self):
        # الشكل القديم: بيطبع الحقول وبيتأكد إنها مش فاضية، وبس
        workflow = "\n".join([
            "      - name: %s" % version_stamp.READBACK_STEP,
            "        run: |",
            "          $info = (Get-Item $exe).VersionInfo",
            '          "file_version=$($info.FileVersion)"',
            '          if ([string]::IsNullOrWhiteSpace("$($info.FileVersion)")) { exit 1 }',
            "      - name: Build the installer",
            "        run: x",
        ])
        problems = version_stamp.readback_problems(workflow)
        self.assertTrue(any("--verify-stamp" in text for text in problems), problems)

    def test_a_step_that_reads_the_exit_code_and_ignores_it_is_refused(self):
        # بيقرا $LASTEXITCODE وبيطمّن بيه، ومش بيفشّل البناء: الفحص مش بيعدّي كده
        workflow = "\n".join([
            "      - name: %s" % version_stamp.READBACK_STEP,
            "        run: |",
            "          $info = (Get-Item $exe).VersionInfo",
            '          python tools/version_stamp.py --verify-stamp --file-version "$($info.FileVersion)" --product-version "$($info.ProductVersion)" --raw-file-version "$($info.FileVersionRaw)"',
            '          "verifier_exit=$LASTEXITCODE"',
            "      - name: Build the installer",
            "        run: x",
        ])
        problems = version_stamp.readback_problems(workflow)
        self.assertTrue(any("exit code" in text for text in problems), problems)

    def test_the_gate_passes_on_this_tree(self):
        import check_release
        before = len(check_release.FAILS)
        check_release.rule_version_readback()
        self.assertEqual(check_release.FAILS[before:], [])


class TheComparison(unittest.TestCase):
    def test_a_padded_version_is_the_same_version(self):
        # 4.0.1 و4.0.1.0 نفس البناء
        self.assertIsNone(version_stamp.stamp_mismatch("4.0.1", "4.0.1", "4.0.1", "4.0.1.0"))
        self.assertIsNone(version_stamp.stamp_mismatch("4.0.0", "4.0.0.0", "4.0.0", "4.0.0.0"))
        version = version_stamp.app_version(ROOT)
        self.assertEqual(_verifier(version, version, version + ".0"), 0)

    def test_a_longer_version_is_not_a_prefix_match(self):
        # ده الباج اللي اتقال: 4.0.10 بتبدأ بـ4.0.1
        problem = version_stamp.stamp_mismatch("4.0.1", "4.0.10", "4.0.1", "4.0.1.0")
        self.assertIsNotNone(problem)
        self.assertIn("4.0.10", problem)
        self.assertEqual(_verifier("9.9.9", "9.9.9", "9.9.9.0"), 1)

    def test_every_field_is_compared(self):
        self.assertIn("ProductVersion",
                      version_stamp.stamp_mismatch("4.0.1", "4.0.1", "3.9.0", "4.0.1.0"))
        self.assertIn("FileVersionRaw",
                      version_stamp.stamp_mismatch("4.0.1", "4.0.1", "4.0.1", "4.0.0.0"))

    def test_a_missing_field_fails_and_says_which(self):
        for field in version_stamp.STAMP_FIELDS:
            values = {"FileVersion": "4.0.1", "ProductVersion": "4.0.1",
                      "FileVersionRaw": "4.0.1.0"}
            values[field] = ""
            problem = version_stamp.stamp_mismatch("4.0.1", values["FileVersion"],
                                                   values["ProductVersion"],
                                                   values["FileVersionRaw"])
            self.assertIn(field, problem, field)
        version = version_stamp.app_version(ROOT)
        self.assertEqual(_verifier("", version, version + ".0"), 1)

    def test_the_verifier_uses_app_version(self):
        # المسار اللي CI بيمشيه فعلاً: العملية نفسها، من غير --expected
        version = version_stamp.app_version(ROOT)
        good = _run("--file-version", version, "--product-version", version,
                    "--raw-file-version", version + ".0")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn(version, good.stdout)
        bad = _run("--file-version", "9.9.9", "--product-version", "9.9.9",
                   "--raw-file-version", "9.9.9.0")
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("9.9.9", bad.stdout)

    def test_the_verifier_refuses_to_be_told_another_expectation(self):
        # فحص بيقبل يتقال له رقم غير اللي اتبنى مش فحص
        told = _run("--file-version", "4.0.1", "--product-version", "4.0.1",
                    "--raw-file-version", "4.0.1.0", "--expected", "4.0.1")
        self.assertEqual(told.returncode, 2)
        self.assertIn("unknown option: --expected", told.stdout)


if __name__ == "__main__":
    unittest.main()


def runs(workflow):
    """What the publish steps actually run, one after another.

    The bodies live in tools/publish_steps/, so a rule about what runs has to
    read the scripts. The YAML now holds a call, and the call's text is not the
    comparison.
    """
    return "\n".join(version_stamp.step_text(workflow, name)
                     for name in version_stamp.PUBLISH_STEPS)


def script_holding(workflow, needle):
    """The script of the first publish step whose code contains this text."""
    for name in version_stamp.PUBLISH_STEPS:
        script = version_stamp.step_call(workflow, name)
        if script and needle in version_stamp.step_text(workflow, name):
            return script
    return ""


def problems_after(workflow, script, change):
    """What the rules say about a throwaway copy of the tree with one script changed.

    A mutation has to land on the code that runs, and the code that runs is the
    script. It is copied rather than edited in place so a failing test cannot
    leave the repository holding a broken step.
    """
    root = tempfile.mkdtemp(prefix="publish-root-")
    try:
        shutil.copytree(os.path.join(ROOT, "tools", "publish_steps"),
                        os.path.join(root, "tools", "publish_steps"))
        # A bare name is a script under tools/publish_steps/; anything longer is the
        # path a step calls, which is already relative to the root the rules read.
        relative = script.replace("\\", "/")
        if not relative.startswith("tools/"):
            relative = "tools/publish_steps/" + relative
        path = os.path.join(root, relative)
        # Read with the newlines the checker sees. On Windows the checkout is CRLF
        # and the needles here are written with LF, so a byte-faithful read makes
        # every multi-line mutation miss and the case fails saying it proved
        # nothing - which is the right complaint about the wrong thing.
        with open(path, encoding="utf-8") as handle:
            before = handle.read()
        after = change(before)
        if after == before:
            raise AssertionError("%s does not hold what this case removes, so the "
                                 "mutation would have proved nothing" % (script,))
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(after)
        return version_stamp.publish_problems(workflow, root=root)
    finally:
        shutil.rmtree(root, True)


PUBLISH = os.path.join(".github", "workflows", "publish-installer.yml")
BUILD_ZERO_STEP = "Produce the pre-rename installer name as well"


class TheInstallerPremise(unittest.TestCase):
    """مورد النسخة اللي جوّا ملف التسطيب نفسه.

    Inno بيكتب 0.0.0.0 لما VersionInfoVersion مش متعرّف، فالرقم اللي بيتقرا من
    التسطيب بيبقى ثابت مش بيقول حاجة عن البناء - والفحص اللي بيسأل «فاضي؟» بس
    بيعدّيه، والنشر بيحسب 0.0.0 ويرفض كل إصدار للأبد.
    """

    def test_the_installer_script_sets_its_own_version_resource(self):
        self.assertEqual(version_stamp.iss_problems(_read("installer_qt.iss")), [])

    def test_a_script_without_the_resource_is_refused(self):
        text = re.sub(r"^VersionInfoVersion=.*\n", "", _read("installer_qt.iss"), flags=re.M)
        problems = version_stamp.iss_problems(text)
        self.assertTrue(any("VersionInfoVersion" in p for p in problems), problems)

    def test_a_resource_pinned_to_zeros_is_refused(self):
        text = _read("installer_qt.iss").replace(
            "VersionInfoVersion={#MyAppVersion}", "VersionInfoVersion=0.0.0.0")
        problems = version_stamp.iss_problems(text)
        self.assertTrue(problems)
        self.assertTrue(any("0.0.0.0" in p or "drifts" in p for p in problems), problems)

    def test_the_build_refuses_a_version_it_read_as_zeros(self):
        # نفس الشكل اللي في البناء: الصفر مش نسخة، مش بس الفاضي.
        block = version_stamp.step_block(_read(WORKFLOW), BUILD_ZERO_STEP)
        self.assertTrue(block)
        self.assertRegex(block, version_stamp.ZERO_REFUSAL)
        self.assertIn("$built", block)


class TheZeroVersion(unittest.TestCase):
    def test_zeros_are_not_a_version(self):
        for value in ("0.0.0", "0.0.0.0"):
            self.assertIsNotNone(version_stamp.built_version_problem(value), value)

    def test_an_empty_read_is_not_a_version(self):
        self.assertIsNotNone(version_stamp.built_version_problem(""))
        self.assertIsNotNone(version_stamp.built_version_problem("  "))

    def test_a_real_version_passes_with_and_without_padding(self):
        for value in ("4.0.0", "4.0.0.0"):
            self.assertIsNone(version_stamp.built_version_problem(value), value)

    def test_a_version_that_is_not_a_number_is_refused(self):
        self.assertIsNotNone(version_stamp.built_version_problem("four"))


class ThePublishLastMile(unittest.TestCase):
    """الرفع والفحص اللي بعده: الاسم القديم مايتسابش لخطوة بإيد حد."""

    def setUp(self):
        self.text = _read(PUBLISH)

    def test_the_publish_workflow_passes_on_this_tree(self):
        self.assertEqual(version_stamp.publish_problems(self.text), [])

    def test_a_missing_zero_refusal_is_refused(self):
        problems = problems_after(
            self.text, "check-pair.sh",
            lambda body: re.sub(r"\n *if printf '%s' \"\$built\" \| grep -Eq[^\n]*",
                                "", body))
        self.assertTrue(any("zeros" in p for p in problems), problems)

    def test_a_missing_version_export_is_refused(self):
        problems = problems_after(
            self.text, "check-pair.sh",
            lambda body: body.replace('echo "INSTALLER_VERSION=$version"\n', ""))
        self.assertTrue(any("INSTALLER_VERSION" in p for p in problems), problems)

    def test_a_missing_legacy_export_is_refused(self):
        problems = problems_after(
            self.text, "check-pair.sh",
            lambda body: body.replace('echo "INSTALLER_LEGACY_NAME=$old_name"\n', ""))
        self.assertTrue(any("INSTALLER_LEGACY_NAME" in p for p in problems), problems)

    def test_the_legacy_hash_dropped_from_the_checksum_is_refused(self):
        problems = problems_after(
            self.text, "push-parts.sh",
            lambda body: body.replace('sha256sum "$base" "$legacy"',
                                      'sha256sum "$base"'))
        self.assertTrue(any("checksum" in p or "both installer names" in p
                            for p in problems), problems)

    def test_an_unguarded_legacy_read_is_refused(self):
        # من غير الحماية الملف بيموت بـunbound variable في الـsplit، ومش بيقول
        # إن التصدير هو الناقص.
        problems = problems_after(
            self.text, "push-parts.sh",
            lambda body: body.replace('legacy="${INSTALLER_LEGACY_NAME:-}"',
                                      'legacy="$INSTALLER_LEGACY_NAME"'))
        self.assertTrue(any("unbound variable" in p for p in problems), problems)

    def test_a_workflow_without_the_upload_is_refused(self):
        mutated = self.text.replace(
            "      - name: Put both installers on the release for this version",
            "      - name: Renamed away")
        self.assertNotEqual(mutated, self.text)
        self.assertTrue(any("by hand" in p for p in version_stamp.publish_problems(mutated)))

    def test_a_workflow_without_the_release_readback_is_refused(self):
        mutated = self.text.replace(
            "      - name: Read the release back and refuse if it is not the pair this build made",
            "      - name: Renamed away")
        self.assertNotEqual(mutated, self.text)
        self.assertTrue(any("what the release actually carries" in p
                            for p in version_stamp.publish_problems(mutated)))

    def test_a_readback_that_does_not_compare_the_checksums_is_refused(self):
        problems = problems_after(
            self.text, "read-back.sh",
            lambda body: body.replace('"$artifact/setup.sha256"', '"$artifact/other.txt"'))
        self.assertTrue(any("checksums" in p for p in problems), problems)


class TheReleaseConditions(unittest.TestCase):
    """الإصدار اللي نسخة متسطّبة لازم تلاقيه، مش إصدار موجود وخلاص.

    التحديث بيقرا releases/latest، وGitHub مش بيرجّع منه draft ولا prerelease،
    والنسخة واسم الملف بيتبنوا من الـtag. v4.0.0 نفسها مرفوعة prerelease،
    فالشرط ده مش نظري.
    """

    NAMES = ["Mihbar4_Setup_v4.0.0.exe", "SubFlow4_Setup_v4.0.0.exe"]

    def asset(self, name):
        return {"name": name, "state": "uploaded", "size": 182104549,
                "digest": "sha256:" + "ab" * 32,
                "browser_download_url": ("https://github.com/aasememam7800/subflow/"
                                         "releases/download/v4.0.0/%s" % name)}

    def release(self, **overrides):
        base = {"tag_name": "v4.0.0", "draft": False, "prerelease": False,
                "assets": [self.asset(name) for name in self.NAMES]}
        base.update(overrides)
        return base

    def test_a_reachable_release_passes(self):
        self.assertEqual(version_stamp.release_problems(self.release(), "4.0.0", self.NAMES), [])

    def test_the_release_that_is_published_today_is_refused(self):
        # الشكل الحقيقي: v4.0.0، prerelease، وفيه اسم واحد بس.
        published = {"tag_name": "v4.0.0", "draft": False, "prerelease": True,
                     "assets": [{"name": "SubFlow4_Setup_v4.0.0.exe"}]}
        problems = version_stamp.release_problems(published, "4.0.0", self.NAMES)
        self.assertTrue(any("prerelease" in p for p in problems), problems)
        self.assertTrue(any("carries" in p for p in problems), problems)

    def test_a_draft_is_refused(self):
        problems = version_stamp.release_problems(self.release(draft=True), "4.0.0", self.NAMES)
        self.assertTrue(any("draft" in p for p in problems), problems)

    def test_a_tag_that_is_not_v_plus_the_version_is_refused(self):
        problems = version_stamp.release_problems(
            self.release(tag_name="v4.0.0-rc1"), "4.0.0", self.NAMES)
        self.assertTrue(any("tag" in p for p in problems), problems)

    def test_a_release_missing_an_installer_name_is_refused(self):
        problems = version_stamp.release_problems(
            self.release(assets=[{"name": self.NAMES[0]}]), "4.0.0", self.NAMES)
        self.assertTrue(any("carries" in p for p in problems), problems)

    def test_a_release_that_does_not_say_whether_it_is_a_prerelease_is_refused(self):
        problems = version_stamp.release_problems(
            self.release(prerelease="false"), "4.0.0", self.NAMES)
        self.assertTrue(any("does not say" in p for p in problems), problems)

    REAL_ASSET = {
        "name": "SubFlow4_Setup_v4.0.0.exe",
        "state": "uploaded",
        "size": 182104549,
        "digest": "sha256:6ce619dc9acd366c6acfe6c7873b0496152b0d32767b7c2bbb03301634316218",
        "browser_download_url": ("https://github.com/aasememam7800/subflow/releases/"
                                 "download/v4.0.0/SubFlow4_Setup_v4.0.0.exe"),
    }

    def real_release(self, **asset_overrides):
        asset = dict(self.REAL_ASSET)
        asset.update(asset_overrides)
        return {"tag_name": "v4.0.0", "draft": False, "prerelease": False,
                "assets": [asset]}

    def test_the_asset_metadata_the_client_requires_passes(self):
        problems = version_stamp.release_problems(
            self.real_release(), "4.0.0", [self.REAL_ASSET["name"]])
        self.assertEqual(problems, [])

    def test_an_asset_that_is_not_uploaded_is_refused(self):
        problems = version_stamp.release_problems(
            self.real_release(state="starter"), "4.0.0", [self.REAL_ASSET["name"]])
        self.assertTrue(any("state" in p for p in problems), problems)

    def test_an_asset_with_a_url_the_updater_does_not_build_is_refused(self):
        problems = version_stamp.release_problems(
            self.real_release(browser_download_url="https://example.invalid/x.exe"),
            "4.0.0", [self.REAL_ASSET["name"]])
        self.assertTrue(any("points at" in p for p in problems), problems)

    def test_an_asset_without_a_digest_is_refused(self):
        problems = version_stamp.release_problems(
            self.real_release(digest=None), "4.0.0", [self.REAL_ASSET["name"]])
        self.assertTrue(any("digest" in p for p in problems), problems)

    def test_a_digest_that_is_not_this_builds_checksum_is_refused(self):
        problems = version_stamp.release_problems(
            self.real_release(), "4.0.0", [self.REAL_ASSET["name"]],
            hashes={self.REAL_ASSET["name"]: "0" * 64})
        self.assertTrue(any("this build recorded" in p for p in problems), problems)

    def test_latest_must_be_this_release(self):
        release = self.real_release()
        self.assertEqual(version_stamp.release_problems(
            release, "4.0.0", [self.REAL_ASSET["name"]], latest_tag="v4.0.0"), [])
        problems = version_stamp.release_problems(
            release, "4.0.0", [self.REAL_ASSET["name"]], latest_tag="v4.0.1")
        self.assertTrue(any("releases/latest" in p for p in problems), problems)

    def test_a_readback_that_does_not_ask_latest_is_refused(self):
        problems = problems_after(
            _read(PUBLISH), "read-back.sh",
            lambda body: body.replace('gh api "repos/$REPO/releases/latest"',
                                      'gh api "repos/$REPO/releases"'))
        self.assertTrue(any("releases/latest" in p for p in problems), problems)

    def test_a_readback_that_stops_checking_the_asset_state_is_refused(self):
        needle = ('got_state=$(printf ' + "'%s'" + ' "$info" | jq -r ' + "'"
                  + '.state // ""' + "'" + ')')
        problems = problems_after(
            _read(PUBLISH), "read-back.sh",
            lambda body: body.replace(needle, 'got_state="uploaded"'))
        self.assertTrue(any(".state" in p for p in problems), problems)

    def test_every_release_comparison_is_still_made(self):
        # أربع مقارنات كانت ممكن تتشال والاختبارات تفضل خضرا، لأنها كانت بتدور
        # على اسم الحقل مش على المقارنة. والمقارنة بتتقرا من السكربت اللي بيتنفّذ،
        # مش من الـYAML اللي بيناديه - والخطوة اللي بتملك كل مقارنة مثبّتة في
        # tests/test_publish_steps.py.
        text = _read(PUBLISH)
        self.assertEqual(4, len(version_stamp.REQUIRED_COMPARISONS),
                         "the comparisons are %d, so the loop below checks that many"
                         % len(version_stamp.REQUIRED_COMPARISONS))
        code = runs(text)
        self.assertTrue(code.strip(), "the steps run nothing, so this test checks nothing")
        for label, needle in version_stamp.REQUIRED_COMPARISONS.items():
            self.assertIn(needle, code, label)

    def test_dropping_any_one_comparison_is_refused(self):
        text = _read(PUBLISH)
        self.assertEqual(4, len(version_stamp.REQUIRED_COMPARISONS),
                         "the comparisons are %d, so the loop below removes that many"
                         % len(version_stamp.REQUIRED_COMPARISONS))
        checked = 0
        for label, needle in version_stamp.REQUIRED_COMPARISONS.items():
            script = script_holding(text, needle)
            self.assertTrue(script, "%s is not in any script a step runs" % label)
            problems = problems_after(
                text, script, lambda body, n=needle: body.replace(n, "# removed"))
            self.assertTrue(problems, label)
            checked += 1
        self.assertEqual(4, checked, "the loop removed %d comparisons" % checked)

    def test_a_workflow_that_does_not_call_the_tested_rule_is_refused(self):
        problems = problems_after(
            _read(PUBLISH), "read-back.sh",
            lambda body: body.replace("--check-release", "--no-such-thing"))
        self.assertTrue(any("--check-release" in p for p in problems), problems)

    def test_the_tested_rule_runs_as_a_command(self):
        import json as _json
        import tempfile as _tempfile
        folder = _tempfile.mkdtemp()
        release = os.path.join(folder, "release.json")
        latest = os.path.join(folder, "latest.json")
        hashes = os.path.join(folder, "setup.sha256")
        name = "SubFlow4_Setup_v4.0.0.exe"
        digest = "ab" * 32
        with open(release, "w", encoding="utf-8") as handle:
            _json.dump({"tag_name": "v4.0.0", "draft": False, "prerelease": False,
                        "assets": [{"name": name, "state": "uploaded", "size": 10,
                                    "digest": "sha256:" + digest,
                                    "browser_download_url": (
                                        "https://github.com/aasememam7800/subflow/"
                                        "releases/download/v4.0.0/" + name)}]}, handle)
        with open(latest, "w", encoding="utf-8") as handle:
            _json.dump({"tag_name": "v4.0.0"}, handle)
        with open(hashes, "w", encoding="utf-8") as handle:
            handle.write("%s  %s\n" % (digest, name))
        args = ["--check-release", "--release", release, "--latest", latest,
                "--version", "4.0.0", "--name", name, "--hashes", hashes]
        self.assertEqual(version_stamp.main(args), 0, "a good release was refused")
        with open(release, "w", encoding="utf-8") as handle:
            _json.dump({"tag_name": "v4.0.0", "draft": False, "prerelease": True,
                        "assets": []}, handle)
        self.assertEqual(version_stamp.main(args), 1, "a prerelease was accepted")

    def test_the_workflow_checks_the_release_conditions(self):
        self.assertEqual(version_stamp.publish_problems(_read(PUBLISH)), [])

    def test_a_readback_that_stops_checking_prerelease_is_refused(self):
        problems = problems_after(
            _read(PUBLISH), "read-back.sh",
            lambda body: body.replace(
                """if [ "$(jq -r '.prerelease' /tmp/release.json)" = "true" ]; then
  echo "the release for $tag is a prerelease""",
                """if false; then
  echo "the release for $tag is a prerelease"""))
        self.assertTrue(any("prerelease" in p for p in problems), problems)

    def test_an_upload_that_stops_checking_the_tag_is_refused(self):
        problems = problems_after(
            _read(PUBLISH), "upload-assets.sh",
            lambda body: body.replace(
                """release_tag=$(jq -r '.tag_name // ""' /tmp/release.json)""",
                'release_tag="$tag"'))
        self.assertTrue(any(".tag_name" in p for p in problems), problems)
