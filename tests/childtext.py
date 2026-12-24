# -*- coding: utf-8 -*-
"""قارئ واحد لمخرجات العمليات الطفل في اختبارات المشغّل.

السبب: `text=True` لوحده بيقرا بترميز اللغة المحلية. على runner الـcode page
بتاعه مش UTF-8، البايت اللي الترميز ما يقدرش يفكّه بيقتل خيط القراءة،
و`stdout` بترجع None، والـassertion اللي بعدها بترمي TypeError على None بدل
ما تفشل بالرسالة اللي اتكتبت عشانها - الحارس بيخفي نتيجته.

كان في نسختين: واحدة متصلّحة في tests/test_run_tests_accounting.py (بترميز
صريح وشاهد على None) وواحدة مكسورة في tests/test_run_tests_guards.py. الاتنين
بقوا بيستخدموا الدالة دي، فما فيش قارئ تاني يتفرّع عن التاني في صمت.
"""
import subprocess


def run_captured(command, cwd=None, timeout=180, env=None, **kwargs):
    """Run a child and read its output as UTF-8, whatever the locale says."""
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          env=env, **kwargs)


def read_text(value, name="stdout"):
    """نص للرسالة، أو جملة تقول إن التيار ما اتقراش.

    With the reader above a failed decode cannot hand back None, but a caller
    that passes a stream it did not read through `run_captured` still can, and a
    message that raises TypeError hides the failure it was written to report.
    """
    if value is None:
        return "<%s unreadable: the child's reader thread failed>" % name
    return value


def output(result):
    """stdout + stderr للرسالة، الاتنين بأمان."""
    return read_text(result.stdout) + read_text(result.stderr, "stderr")
