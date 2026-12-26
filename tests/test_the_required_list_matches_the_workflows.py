# -*- coding: utf-8 -*-
"""قايمة السياقات المطلوبة في التوثيق مطابقة للوظايف اللي في الـworkflows.

السبب: `windows-qt-tests.yml` كان فيه تعليق بيقول «It is not a required
context» عن وظيفة `Qt tests on the real Windows display`، وهي واحدة من
العشرين سياق مطلوب على main. التعليق ده بيقول للي بيقرا إن نتيجة الشاشة
الحقيقية مش بتحكم الدمج، وهي بتحكم. و`OPERATING-NOTES` كان بيوصف نفس الوظيفة
على فرع قديم وإنها مش مطلوبة.

الحارس بيسأل سؤالين من الاتنين اللي ينفعوا من جوّه المستودع:

١. كل اسم سياق في قايمة التوثيق لازم يكون موجود كـ`name:` لوظيفة في workflow.
   يعني التوثيق ما يقدرش يسمّي سياق مفيش حاجة بتنتجه.
٢. أي ملف workflow فيه تعليق بيقول «not a required context» ووظيفة من وظايفه
   موجودة في القايمة = أحمر. التعليق اللي بيوصف الحماية غلط أخطر من سطر قديم.

اللي الحارس ما يقدرش يقوله: هل السياق **مطلوب فعلًا** في الـruleset. ده في
إعدادات المستودع، وقراءته محتاجة صلاحية إدارة، والقايمة في التوثيق مكتوب
جنبها التاريخ اللي اتقرأت فيه. الحارس بيمنع التناقض جوّه المستودع، مش بيصدّق
على الإعدادات.

الطفرة اللي بتحوّله أحمر: رجّع التعليق «It is not a required context» في
`windows-qt-tests.yml`.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
NOTES = os.path.join(ROOT, "docs", "OPERATING-NOTES.md")


def required_contexts():
    """الأسماء اللي التوثيق بيقول إنها مطلوبة على main."""
    text = open(NOTES, encoding="utf-8").read()
    start = text.index("## Required contexts on main")
    end = text.index("\n## ", start + 1)
    section = text[start:end]
    head = section.split("contexts:", 1)[1].split("Read from", 1)[0]
    return set(re.findall(r"`([^`]+)`", head))


def job_names():
    """كل اسم وظيفة في كل الـworkflows، مع اسم الملف اللي فيه.

    الوظيفة اللي ملهاش `name:` صريح بتتعرض باسم مفتاحها، وده اللي GitHub
    بيعرضه فعلًا. والأسماء اللي فيها `${{ matrix... }}` بتتطبّع لـ`#`، عشان
    «tests (shard ${{ matrix.shard }} of 4)» تطابق «tests (shard 1 of 4)».
    """
    found = {}
    for name in sorted(os.listdir(WORKFLOWS)):
        if not name.endswith(".yml"):
            continue
        path = os.path.join(WORKFLOWS, name)
        lines = open(path, encoding="utf-8").read().splitlines()
        keys = [index for index, line in enumerate(lines)
                if re.match(r"^  [A-Za-z0-9_-]+:\s*$", line)]
        for position, index in enumerate(keys):
            key = lines[index].strip().rstrip(":").strip()
            stop = keys[position + 1] if position + 1 < len(keys) else len(lines)
            shown = key
            for follow in lines[index + 1:stop]:
                match = re.match(r"^    name:\s*(.+?)\s*$", follow)
                if match:
                    shown = match.group(1)
                    break
            found.setdefault(shown, set()).add(name)
    return found


def same_context(document_name, job_name):
    """المقارنة بعد تطبيع أرقام الشظايا ومتغيّرات المصفوفة."""
    def norm(text):
        text = re.sub(r"\$\{\{[^}]*\}\}", "#", text)
        return re.sub(r"\d+", "#", text)
    return norm(document_name) == norm(job_name)


class TheRequiredListIsChecked(unittest.TestCase):

    def test_every_named_context_is_a_job_somewhere(self):
        jobs = job_names()
        missing = sorted(name for name in required_contexts()
                         if not any(same_context(name, job) for job in jobs))
        self.assertEqual(missing, [],
                         "the document names contexts no workflow produces: %r"
                         % (missing,))

    def test_no_workflow_calls_a_required_job_optional(self):
        """التعليق اللي بيقول «مش مطلوب» عن وظيفة مطلوبة هو العيب اللي اتصلح."""
        jobs = job_names()
        required = required_contexts()
        offenders = []
        for name in sorted(os.listdir(WORKFLOWS)):
            if not name.endswith(".yml"):
                continue
            text = open(os.path.join(WORKFLOWS, name), encoding="utf-8").read()
            # التعليق ممكن يكون مكسور على سطرين: «It is not a required» ثم
            # «context». فبنقرا التعليقات لوحدها ونوصلهم قبل البحث.
            comments = " ".join(line.strip().lstrip("#").strip()
                                for line in text.splitlines()
                                if line.strip().startswith("#"))
            if "not a required context" not in comments.lower():
                continue
            required_here = sorted(job for job, files in jobs.items()
                                   if name in files
                                   and any(same_context(wanted, job) for wanted in required))
            if required_here:
                offenders.append((name, required_here))
        self.assertEqual(offenders, [],
                         "a workflow says a job is not required while the document "
                         "lists it as required: %r" % (offenders,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
