# -*- coding: utf-8 -*-
"""تحديث البرنامج نفسه من إصدارات GitHub.

المنطق كله هنا دوال صافية + طبقة HTTP بتتبدّل، عشان الاختبارات تشتغل بلا شبكة
(بنمرّر دالة بترد ببيانات جاهزة بدل ما تفتح اتصال).

مفيش تحديث صامت: كل خطوة (فحص، تنزيل، تشغيل المثبّت) بتحصل بطلب من المستخدم،
والفحص التلقائي لوحده بيعرض رسالة بس — مش بينزّل حاجة.
"""

import hashlib
import json
import os
import re
import urllib.error
import urllib.request

REPO = "aasememam7800/subflow"
RELEASES_URL = "https://api.github.com/repos/%s/releases?per_page=10" % REPO
# اسم ملف المثبّت اللي التحديث بيدوّر عليه، وبيتفق مع README_BUILD.md
ASSET_RE = re.compile(r"^SubFlow-(\d+(?:\.\d+)*)-setup\.exe$", re.I)
SHA_SUFFIX = ".sha256"
USER_AGENT = "SubFlow-Updater"

# الحالات اللي بترجع للواجهة
OK = "ok"                    # فيه إصدار أحدث
CURRENT = "current"          # إنت على آخر إصدار
NO_RELEASES = "no_releases"  # مفيش إصدارات منشورة (أو المستودع مش ظاهر للعامة)
RATE_LIMITED = "rate_limited"
NO_NETWORK = "no_network"
NO_ASSET = "no_asset"        # فيه إصدار بس من غير ملف مثبّت مطابق
BAD_REPLY = "bad_reply"
BAD_HASH = "bad_hash"

# نص إنجليزي قصير لكل حالة، والواجهة بتترجمه من lang.json
MESSAGE_KEYS = {
    OK: "Version %s is available (%.1f MB).",
    CURRENT: "You are on the latest version.",
    NO_RELEASES: "No releases yet.",
    RATE_LIMITED: "GitHub is limiting checks right now. Try later.",
    NO_NETWORK: "No internet connection.",
    NO_ASSET: "This release has no installer file.",
    BAD_REPLY: "The update server answered with something unexpected.",
    BAD_HASH: "The file did not match its checksum and was deleted.",
}


class UpdateError(RuntimeError):
    """خطأ معروف في التحديث، بيحمل الحالة اللي الواجهة بتفهمها."""

    def __init__(self, state, detail=""):
        RuntimeError.__init__(self, detail or state)
        self.state = state
        self.detail = str(detail or "")


# ---------- دوال صافية ----------

def parse_version(text):
    """'v3.4.36' أو '3.4.36' -> (3, 4, 36). بيرجع () لو مفيش رقم."""
    match = re.search(r"(\d+(?:\.\d+)*)", str(text or ""))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(candidate, current):
    """هل النسخة دي أحدث من الشغالة؟ (3.4.10 أحدث من 3.4.9)"""
    first, second = parse_version(candidate), parse_version(current)
    if not first or not second:
        return False
    width = max(len(first), len(second))
    first = first + (0,) * (width - len(first))
    second = second + (0,) * (width - len(second))
    return first > second


def sha_from_asset(asset, assets=()):
    """(البصمة, رابط ملف البصمة) لملف في إصدار.

    بنفضّل حقل digest اللي GitHub بيحسبه، وبعده ملف `<name>.sha256` جنبه.
    """
    digest = str((asset or {}).get("digest") or "")
    if digest.lower().startswith("sha256:"):
        value = digest.split(":", 1)[1].strip().lower()
        if re.fullmatch(r"[0-9a-f]{64}", value):
            return value, ""
    name = str((asset or {}).get("name") or "")
    for other in assets or ():
        if str(other.get("name") or "") == name + SHA_SUFFIX:
            return "", str(other.get("browser_download_url") or "")
    return "", ""


def installer_asset(release):
    """(ملف المثبّت, البصمة, رابط البصمة) لأول ملف مطابق، أو (None, '', '')."""
    assets = list((release or {}).get("assets") or [])
    for asset in assets:
        name = str(asset.get("name") or "")
        if ASSET_RE.match(name):
            value, url = sha_from_asset(asset, assets)
            return asset, value, url
    return None, "", ""


def evaluate(releases, current):
    """من رد GitHub لجواب واحد للواجهة. مفيش شبكة هنا خالص."""
    if not isinstance(releases, list):
        return {"state": BAD_REPLY}
    if not releases:
        return {"state": NO_RELEASES}
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = str(release.get("tag_name") or release.get("name") or "")
        if not is_newer(tag, current):
            continue
        asset, sha256, sha_url = installer_asset(release)
        if asset is None:
            return {"state": NO_ASSET, "version": tag.strip(),
                    "notes_url": str(release.get("html_url") or "")}
        return {"state": OK,
                "version": tag.strip(),
                "size": int(asset.get("size") or 0),
                "url": str(asset.get("browser_download_url") or ""),
                "sha256": sha256,
                "sha_url": sha_url,
                "notes_url": str(release.get("html_url") or "")}
    return {"state": CURRENT}


def message(result):
    """نص إنجليزي قصير للحالة، جاهز للترجمة."""
    state = (result or {}).get("state", BAD_REPLY)
    template = MESSAGE_KEYS.get(state, MESSAGE_KEYS[BAD_REPLY])
    if state == OK:
        size_mb = int(result.get("size") or 0) / (1024.0 * 1024.0)
        return template % (result.get("version") or "", size_mb)
    return template


# ---------- طبقة الشبكة (بتتبدّل في الاختبارات) ----------

def http_json(url, timeout=20):
    """GET بيرجع JSON. بيحوّل الفشل لحالة مفهومة بدل traceback."""
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        if error.code in (403, 429):
            raise UpdateError(RATE_LIMITED, "HTTP %s" % error.code)
        if error.code == 404:
            raise UpdateError(NO_RELEASES, "HTTP 404")
        raise UpdateError(BAD_REPLY, "HTTP %s" % error.code)
    except urllib.error.URLError as error:
        raise UpdateError(NO_NETWORK, str(getattr(error, "reason", error))[:200])
    except Exception as error:
        raise UpdateError(BAD_REPLY, str(error)[:200])


def http_stream(url, timeout=60):
    """اتصال مفتوح للتنزيل (بيتقفل بـwith)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def check_for_update(current, get_json=http_json, url=RELEASES_URL):
    """بيفحص آخر الإصدارات ويرجّع جواب الواجهة. مش بيرمي استثناء."""
    try:
        releases = get_json(url)
    except UpdateError as error:
        return {"state": error.state, "detail": error.detail}
    except Exception as error:
        return {"state": BAD_REPLY, "detail": str(error)[:200]}
    return evaluate(releases, current)


def read_sha_file(url, get_json=http_json, get_stream=http_stream):
    """بينزّل ملف `<name>.sha256` ويقرا أول بصمة فيه."""
    try:
        with get_stream(url) as response:
            text = response.read(4096).decode("utf-8", "replace")
    except Exception:
        return ""
    match = re.search(r"[0-9a-fA-F]{64}", text)
    return match.group(0).lower() if match else ""


def download_installer(url, target, sha256="", open_stream=http_stream,
                       progress=None, cancel=None, size=0, get_sha=None):
    """بينزّل المثبّت ويتأكد من البصمة قبل ما يخلّيه في مكانه.

    بيرجع المسار. لو البصمة مش مطابقة، الملف بيتشال وبيترمي UpdateError —
    مش بنشغّل ملف مش متأكدين منه.
    """
    if not sha256 and get_sha is not None:
        sha256 = str(get_sha() or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", str(sha256 or "").lower()):
        raise UpdateError(BAD_HASH, "no published checksum")
    folder = os.path.dirname(target)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    temp = target + ".part"
    digest = hashlib.sha256()
    read = 0
    with open_stream(url) as response:
        try:
            total = int(response.headers.get("Content-Length") or size or 0)
        except Exception:
            total = int(size or 0)
        with open(temp, "wb") as handle:
            while True:
                if cancel is not None and cancel.is_set():
                    handle.close()
                    _remove(temp)
                    raise UpdateError(BAD_REPLY, "cancelled")
                chunk = response.read(65536)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                read += len(chunk)
                if progress:
                    progress(read, total)
    if digest.hexdigest() != str(sha256).lower():
        _remove(temp)
        raise UpdateError(BAD_HASH, "checksum mismatch")
    if size and read != int(size):
        _remove(temp)
        raise UpdateError(BAD_HASH, "size mismatch")
    os.replace(temp, target)
    return target


def _remove(path):
    try:
        os.remove(path)
    except Exception:
        pass


def launch_installer(path):
    """بيشغّل المثبّت اللي نزّلناه. بيرجع (تمام؟, رسالة)."""
    if os.name != "nt":
        return False, "not_windows"
    if not os.path.isfile(path):
        return False, "missing"
    try:
        os.startfile(path)  # noqa: S606 - مقصود: تشغيل مثبّت نزّله المستخدم
        return True, ""
    except Exception as error:
        return False, str(error)[:200]

