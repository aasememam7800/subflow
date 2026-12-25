# -*- coding: utf-8 -*-
"""الـexe بيتبني من القفل، مش من اللي PyPI بيقدمه النهارده.

القفل (`requirements-win-py311.txt`) بيتفحص في job اسمه pinned-install، لكن
الـexe نفسه كان بيتعمل في job تاني من `requirements-qt.txt` و
`requirements-build.txt` من غير أي تثبيت - يعني الفحص كان بيحرس حاجة غير اللي
بتتشحن. التست ده بيربط الفحص بالـjob اللي بيبني، مش بأي خطوة تثبيت في الملف:
لو اتربط بأي خطوة، سطر الـpinned-install اللي فوق هيخليه يعدي وهو مش شايف الـexe.
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(os.path.dirname(HERE), ".github", "workflows", "build-windows.yml")
LOCK = "requirements-win-py311.txt"


def workflow():
    import yaml
    with open(WORKFLOW, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def install_runs(job):
    """(اسم الخطوة، نص الأمر) لكل خطوة فيها pip install جوّه الـjob ده."""
    runs = []
    for step in job.get("steps", []) or []:
        body = step.get("run") or ""
        if "pip install" in body:
            runs.append((step.get("name") or "", body))
    return runs


class TheExeIsBuiltFromTheLock(unittest.TestCase):
    def test_the_job_that_builds_the_exe_installs_from_the_lock(self):
        jobs = workflow()["jobs"]
        self.assertIn("build", jobs, "the job that builds the exe is gone from the workflow")
        runs = install_runs(jobs["build"])
        self.assertTrue(runs, "the build job installs nothing, which cannot be true")
        text = "\n".join(body for _name, body in runs)
        self.assertIn(LOCK, text, "the job that builds the exe never reads the lock")
        self.assertIn("--require-hashes", text,
                      "the lock is read without --require-hashes, so it pins nothing")

    def test_the_pinned_install_job_still_installs_from_the_lock(self):
        # الحارس التاني مش بديل عن الأول: لو ده بس اللي اتشال، الـexe يفضل
        # بيتعمل من غير قفل والملف يبان سليم.
        jobs = workflow()["jobs"]
        self.assertIn("pinned-install", jobs, "the job that checks the lock is gone")
        text = "\n".join(body for _name, body in install_runs(jobs["pinned-install"]))
        self.assertIn(LOCK, text)
        self.assertIn("--require-hashes", text)

    def test_the_two_gaps_are_named_in_the_workflow_itself(self):
        # الثغرة المعروفة لازم تتقال في المكان اللي بيقراه اللي بيعدّل:
        # PySide6 وpyinstaller مش في القفل.
        jobs = workflow()["jobs"]
        text = "\n".join(body for _name, body in install_runs(jobs["build"]))
        self.assertIn("PySide6", text, "the workflow does not say PySide6 is outside the lock")
        self.assertIn("pyinstaller", text, "the workflow does not say pyinstaller is outside the lock")
