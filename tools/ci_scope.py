#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""هل التغيير ده ممكن يأثر على البرنامج؟ الإجابة بتحدد الـCI بيشتغل كله ولا لأ.

المشكلة: build-windows.yml بيشتغل على أي pull request، ومفيش فيه path filter
ولا concurrency. تعديل في ملف markdown كان بيشغّل static وأربع شظايا وbuild
وparity — ١١ إلى ١٢ دقيقة لتغيير مش بيوصل للمستخدم.

ليه القرار هنا مش `on.pull_request.paths`: الـworkflow ده بيبلّغ ستة من
السبعة المطلوبة في الـruleset. لو الـworkflow ما اشتغلش أصلًا بسبب path
filter، الـchecks بتفضل "Expected / waiting" وتمنع الدمج للأبد (ده نص
توثيق GitHub نفسه). فالقرار جوه الـworkflow: كل وظيفة بتشتغل، وبتسأل السؤال
ده الأول، وبتتخطى خطواتها الثقيلة بس. الوظيفة نفسها بتخلص بنجاح، والـcheck
بيتبلّغ فعلًا.

القاعدة محافظة بالتصميم: أي مسار مش توثيق صريح = شغّل كل حاجة. القايمة
القصيرة دي هي كل اللي بيتخطى: docs/**/*.md، وREADME.md، وCHANGES-*.md،
وCONFLICTS.md، وDECISIONS.md، وREADME_BUILD.md. أي ملف تاني — بما فيهم أي
.md جديد في الجذر — بيتعامل كأنه كود، لأن حارس ممكن يقراه.

الاستخدام:
    python tools/ci_scope.py --base <sha>            # يطبع docs_only=true/false
    python tools/ci_scope.py --base <sha> --github-output "$GITHUB_OUTPUT"
    python tools/ci_scope.py --base ""               # مفيش base = شغّل كل حاجة
"""
import argparse
import os
import re
import subprocess
import sys

# مسارات التوثيق: قايمة بيضاء ضيقة. كل اللي مش مذكور هنا بيتعامل كأنه كود
# ويشغّل كل حاجة — حتى لو اسمه .md وفي الجذر.
#
# كانت قايمة سوداء (`licenses/` + أي `.md` في الجذر)، وده فشل مفتوح تلات
# مرات: `licenses/*.txt` و`licenses/README.md` و`THIRD_PARTY_LICENSES.md`
# و`UNIFIED.md` كلهم مدخلات `check_release.py` اللي بيشتغل في static، وكانوا
# بيتصنّفوا توثيق — يعني تعديل في نص ترخيص أو في جرد الطرف التالت كان بيعدّي
# أخضر من غير ما بوابة الترخيص تشتغل.
DOC_PATHS = (
    re.compile(r"^docs/(?:[^/]+/)*[^/]+\.md$"),   # docs/**/*.md
    re.compile(r"^README\.md$"),
    re.compile(r"^CHANGES-[^/]*\.md$"),           # CHANGES-M1.md
    re.compile(r"^CONFLICTS\.md$"),
    re.compile(r"^DECISIONS\.md$"),
    re.compile(r"^README_BUILD\.md$"),
)
# شبكة أمان تانية: مجلدات فيها .md بيتقرا كبيانات أو بيوثّق اختبارًا. القايمة
# البيضاء فوق مش بتوصلها أصلًا، ووجودها بيمنع أي توسيع جاي إنه يفتحها بالغلط.
NOT_DOCUMENTATION = ("tests/", "e2e/", "subflow_qt/", "tools/")


def is_documentation(path):
    """مسار واحد: هل هو توثيق بحت؟"""
    value = str(path or "").strip().lstrip("./")
    if not value:
        return False
    if value.startswith(NOT_DOCUMENTATION):
        return False
    return any(pattern.search(value) for pattern in DOC_PATHS)


def classify(paths):
    """docs_only للتغيير كله.

    القايمة الفاضية مش «توثيق»: diff فاضي معناه إننا مش عارفين إيه اللي اتغيّر،
    والجاهل بيتعامل كأنه كود (شغّل كل حاجة) مش كأنه آمن.
    """
    changed = [str(path).strip() for path in paths if str(path).strip()]
    if not changed:
        return False
    return all(is_documentation(path) for path in changed)


def _git(args, cwd=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, timeout=180)


def changed_paths(base, cwd=None):
    """المسارات اللي اتغيّرت بين `base` وHEAD.

    الـcheckout في الـCI سطحي، فبنجيب الـcommit الأساسي لوحده (depth 1) بدل
    ما نجيب التاريخ كله في كل وظيفة. diff بين شجرتين مش محتاج تاريخ.
    """
    if not base:
        return None
    fetched = _git(["fetch", "--no-tags", "--depth", "1", "origin", base], cwd=cwd)
    if fetched.returncode == 0:
        target = "FETCH_HEAD"
    else:
        target = base  # already in the object store (a local run)
    diff = _git(["diff", "--name-only", target, "HEAD"], cwd=cwd)
    if diff.returncode != 0:
        raise RuntimeError((diff.stderr or "git diff failed").strip())
    return [line for line in diff.stdout.splitlines() if line.strip()]


def decide(base, cwd=None):
    """(docs_only، السبب) — والسبب بيتطبع في اللوج دايمًا."""
    if not base:
        return False, "no base commit for this event, so everything runs"
    try:
        paths = changed_paths(base, cwd=cwd)
    except Exception as error:
        # مش عارفين إيه اللي اتغيّر: بنشغّل كل حاجة. ده مش «أخضر من غير
        # تشغيل»، ده تشغيل كامل بسبب مش واضح.
        return False, "could not read the change (%s), so everything runs" % error
    if classify(paths):
        return True, "docs-only change (%d file(s)): the build and test steps are skipped" % len(paths)
    return False, "code change (%d file(s)): everything runs" % len(paths or [])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ci_scope.py")
    parser.add_argument("--base", default="", help="commit to diff against; empty means run everything")
    parser.add_argument("--github-output", default="",
                        help="write docs_only=... to this file (the CI step output file)")
    parser.add_argument("--cwd", default="", help="repository root (default: this directory's parent)")
    args = parser.parse_args(argv)

    root = args.cwd or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs_only, reason = decide(args.base, cwd=root)
    value = "true" if docs_only else "false"
    print("docs_only=%s: %s" % (value, reason))
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            handle.write("docs_only=%s\n" % value)
    return 0


if __name__ == "__main__":
    sys.exit(main())
