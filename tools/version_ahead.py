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


def check(tree_version, published, allow_equal=False):
    """بترمي لو الشجرة مش قدام المنشور، وبترجّع الشجرة لو قدامه.

    `allow_equal` للـpush على main بعد إصدار: الشجرة ساعتها بتحمل رقم الإصدار
    نفسه عن قصد، ولازم ترجع تسبقه عند أول تغيير. المساواة مسموحة هناك، والأقدم
    لأ - والفرق بين الحالتين هو اللي بيمنع البوّابة من إنها تبقى حمرا كل يوم
    بعد إصدار، وده اللي بيعلّم الناس يتجاهلوا الأحمر.
    """
    if not published:
        return tree_version          # مفيش إصدار منشور: كل حاجة قدامه
    tree_key = version_stamp.version_tuple(tree_version)
    published_key = version_stamp.version_tuple(published)
    if allow_equal and tree_key == published_key:
        return tree_version
    if tree_key <= published_key:
        raise VersionNotAhead(
            "the tree says %s and the published release is %s: an update is only "
            "offered when the tree's number is greater, so this build would reach "
            "nobody" % (tree_version, published))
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
    """البوّابة على الحالات اللي بتفرق: مساوية، أقدم، أحدث."""
    check("4.1.0", "4.0.0")
    check("4.1.0", "")
    for tree, published in (("4.0.0", "4.0.0"), ("4.0.0", "4.1.0")):
        try:
            check(tree, published)
        except VersionNotAhead:
            continue
        raise SystemExit("the gate passed %s against %s, so it cannot fail" % (tree, published))
    print("version gate self-test: it fails on equal and older, and passes on newer")


def main(argv):
    if "--self-test" in argv:
        self_test()
        return 0
    allow_equal = "--allow-equal" in argv
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tree_version = version_stamp.app_version(root)
    repo = os.environ.get("GITHUB_REPOSITORY") or "aasememam7800/subflow"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    try:
        releases = latest_release(repo, token)
    except Exception as error:
        print("could not read the published releases (%s); the check cannot judge "
              "this tree, and a check that cannot judge is not a pass" % (error,))
        return 1
    published = published_version(releases)
    check(tree_version, published, allow_equal=allow_equal)
    if allow_equal and published and tree_version == published:
        print("main carries the released number %s: allowed on a push to main, and the "
              "next change must be ahead of it" % (tree_version,))
    print("the tree says %s and the latest published release is %s"
          % (tree_version, published or "(none)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
