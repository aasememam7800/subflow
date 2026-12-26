# -*- coding: utf-8 -*-
"""النسخة في الشجرة لازم تكون قدام آخر إصدار منشور، مش مساوية له.

`subflow_update.py` بيرفض الترقية لما `key <= installed`: بناء برقم مساوي
للنسخة المنشورة مش بيوصل لأي حد، ومفيش حاجة بتحمر لما ده يحصل - والنسخة فضلت
4.0.0 والبناء الجديد مش باين لمستخدم 4.0.0. الفحص ده هو الإصلاح؛ رفع الرقم
لـ4.1.0 هو حالتها النهاردة.

`--self-test` بيوري إن البوّابة بتفشل على المساواة وعلى الأقدم، وإنها بتنجح على
الأحدث - بوّابة ما بتعرفش تفشل مش بوّابة.
"""
import json
import os
import subprocess
import sys
import urllib.request

import version_stamp


class VersionNotAhead(ValueError):
    """النسخة مش قدام المنشور، فالبناء ده مش هيوصل لحاجته."""


def published_version(releases):
    """آخر إصدار مستقر منشور من قائمة releases، أو "" لو مفيش."""
    best = ""
    for release in releases or []:
        if not isinstance(release, dict):
            continue
        if release.get("draft") or release.get("prerelease"):
            continue
        tag = str(release.get("tag_name") or "")
        if not tag.startswith("v"):
            continue
        number = tag[1:]
        try:
            version_stamp.version_tuple(number)
        except SystemExit:
            continue
        if not best or version_stamp.version_tuple(number) > version_stamp.version_tuple(best):
            best = number
    return best


def base_version(root, base):
    """APP_VERSION عند الـbase، أو None لو مقدرناش نقراه.

    القاعدة كلها بتقوم على سؤال واحد: هل الرقم اتغيّر في الـPR؟ فمحتاجين رقم
    الأساس، مش بس رقم الشجرة.
    """
    if not base:
        return None
    result = subprocess.run(["git", "-C", root, "show", "%s:video_clean.py" % base],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if result.returncode != 0:
        return None
    found = version_stamp.APP_VERSION_LINE.search(result.stdout or "")
    return found.group(1) if found else None


def check(tree_version, published, base=None):
    """الرقم مينفعش يتغيّر إلا لحاجة قدام المنشور.

    - الـPR اللي مش بيلمس الرقم بيعدّي على أي حدث: main بيحمل رقم الإصدار نفسه
      عن قصد بين الإصدار والتغيير اللي بعده، ومفيش حاجة اتغيّرت في الإصدار.
    - الـPR اللي بيغيّر الرقم لازم يحطه قدام المنشور. المساواة أو الأقدم أحمر،
      على أي حدث - ودي الحالة اللي كانت بتعدّي لما المساواة كانت مسموحة بالحدث:
      PR بيرجّع الرقم لرقم منشور.
    """
    if base is not None and str(tree_version) == str(base):
        return tree_version          # الرقم ما اتغيّرش
    if not published:
        return tree_version          # مفيش إصدار منشور: كل حاجة قدامه
    if version_stamp.version_tuple(tree_version) <= version_stamp.version_tuple(published):
        raise VersionNotAhead(
            "the tree changes the version to %s and the published release is %s: a "
            "number may only change to something ahead of the published one, or the "
            "build it names would reach nobody" % (tree_version, published))
    return tree_version


def latest_release(repo, token):
    """آخر الإصدارات من GitHub، أو [] لو النداء فشل (الشبكة مش حكم على الكود)."""
    request = urllib.request.Request(
        "https://api.github.com/repos/%s/releases?per_page=30" % repo,
        headers={"Authorization": "token " + token,
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def self_test():
    """البوّابة على الحالات اللي بتفرق، على القاعدة كما هي مكتوبة."""
    check("4.1.0", "4.0.0", base="4.0.0")          # اتغيّر لقدام: يعدّي
    check("4.0.0", "4.0.0", base="4.0.0")          # ما اتغيّرش: يعدّي
    for tree, published, base in (("4.0.0", "4.0.0", "4.1.0"),   # رجع لرقم منشور
                                  ("4.0.0", "4.1.0", "4.2.0"),   # أقدم من المنشور
                                  ("4.1.0", "4.1.0", "4.0.0"),  # ساوي المنشور
                                  ("4.0.0", "4.0.0", None)):     # ما فيش أساس: بيتعامل كتغيير
        try:
            check(tree, published, base=base)
        except VersionNotAhead:
            continue
        raise SystemExit("the gate passed %s against %s from %s, so it cannot fail"
                         % (tree, published, base))
    print("version gate self-test: a changed number must be ahead; an unchanged one passes")


def main(argv):
    if "--self-test" in argv:
        self_test()
        return 0
    base = ""
    if "--base" in argv:
        index = argv.index("--base")
        if index + 1 < len(argv):
            base = argv[index + 1]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tree_version = version_stamp.app_version(root)
    base_number = base_version(root, base)
    if base_number is not None and base_number == tree_version:
        print("the version did not change (%s), so there is nothing to judge" % tree_version)
        return 0
    repo = os.environ.get("GITHUB_REPOSITORY") or "aasememam7800/sardoon"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    try:
        releases = latest_release(repo, token)
    except Exception as error:
        print("could not read the published releases (%s); the check cannot judge "
              "this tree, and a check that cannot judge is not a pass" % (error,))
        return 1
    published = published_version(releases)
    check(tree_version, published, base=base_number)
    print("the tree changes the version to %s; the latest published release is %s"
          % (tree_version, published or "(none)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
