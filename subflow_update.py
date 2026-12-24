"""Stable Windows update feed contract. No networking or UI in this module."""
import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

GH_REPO = "aasememam7800/subflow"
FEED_URL = f"https://api.github.com/repos/{GH_REPO}/releases/latest"
FEED_LIMIT = 1024 * 1024
ASSET_LIMIT = 2 * 1024**3  # GitHub's per-asset limit
INSTALL_MUTEX = "SubFlow4_Running_9C1B4A2E"
# كل تنزيل بيتعمل في فولدر جانب مؤقت اسمه بيبدأ بالبادئة دي، وجواه علامة
# بالإصدار اللي اتنزّل عشانها. الفولدر بيتشال لما التحديث يبقى متثبّت.
STAGING_PREFIX = "Mihbar-"
STAGING_MARKER = "version.txt"

# The installer's file name is the first thing a person sees, before any download,
# so it carries the product name: Mihbar4_Setup_vX.Y.Z.exe.
#
# A copy installed from the old build runs the old updater, and that code only
# knows the old name. Publishing a release under the new name alone would leave
# every existing installation unable to reach any later release: its check would
# find no asset it recognises and it would report nothing to install, forever.
# So the names below are both accepted, newest first. A release that carries the
# same bytes under both names is readable by old and new copies alike, and the
# old name can be dropped from the release once the installed base has moved.
ASSET_NAME = "Mihbar4_Setup_v%s.exe"
LEGACY_ASSET_NAMES = ("SubFlow4_Setup_v%s.exe",)
_VERSION = re.compile(r"v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", re.ASCII)
_SHA256 = re.compile(r"sha256:([0-9a-fA-F]{64})", re.ASCII)
_ASSET_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class UpdateError(ValueError):
    pass


# ---------- when the automatic check may run ----------
# The check is one unauthenticated request to GitHub's release API. Its answer
# cannot change more often than a release is published, so asking once a day is
# enough, and a person who does not want the app contacting GitHub at all can
# turn it off. Both rules live here, away from Qt, so they are testable without
# a window or a network.
CHECK_INTERVAL_SECONDS = 24 * 60 * 60
CHECK_ENABLED_SETTING = "update_check_enabled"
CHECKED_AT_SETTING = "update_checked_at"


def check_enabled(settings):
    """The user's switch. On unless they turned it off."""
    return bool((settings or {}).get(CHECK_ENABLED_SETTING, True))


def check_due(settings, now, interval=CHECK_INTERVAL_SECONDS):
    """True when an automatic check should run now.

    A missing, unreadable or future-dated stamp counts as due: a broken setting
    must not silence updates forever. A failed check is never stamped, so it is
    retried on the next launch rather than on a timer.
    """
    if not check_enabled(settings):
        return False
    try:
        last = float((settings or {}).get(CHECKED_AT_SETTING))
    except (TypeError, ValueError):
        return True
    if not math.isfinite(last) or last <= 0 or last > now:
        return True
    return (now - last) >= interval


def record_check(settings, now):
    """Stamp a completed check so the next one waits for the interval."""
    if isinstance(settings, dict):
        settings[CHECKED_AT_SETTING] = int(now)
    return settings


def version_key(text):
    """Only stable X.Y.Z (or a release tag vX.Y.Z); never coerce bad versions."""
    match = _VERSION.fullmatch(text) if isinstance(text, str) else None
    if not match:
        raise UpdateError("Invalid stable version")
    return tuple(int(component) for component in match.groups())


@dataclass(frozen=True)
class Update:
    version: str
    name: str
    url: str
    size: int
    sha256: str


def _unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise UpdateError("Duplicate field in release JSON")
    return data


def parse_release(raw, installed):
    """Parse the pinned GitHub Releases response; reject ambiguous asset metadata."""
    installed = version_key(installed)
    if len(raw) > FEED_LIMIT:
        raise UpdateError("Release JSON too large")
    try:
        release = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise UpdateError("Invalid release JSON") from exc
    if not isinstance(release, dict) or any(
            type(release.get(flag)) is not bool for flag in ("draft", "prerelease")):
        raise UpdateError("Missing release status")
    if release["draft"] or release["prerelease"]:
        return None
    tag = release.get("tag_name")
    key = version_key(tag)
    if key <= installed:
        return None
    # Keep the publication convention explicit; no portable ZIPs, split chunks,
    # or differently versioned installers can accidentally become updates.
    if not tag.startswith("v"):
        raise UpdateError("Release tag must start with v")
    version = tag[1:]
    assets = release.get("assets")
    if not isinstance(assets, list) or any(not isinstance(asset, dict) for asset in assets):
        raise UpdateError("Missing release assets")
    # The current name wins. The legacy name is the same installer under the name
    # an older copy looks for, and only matters when the current one is absent.
    # Two assets under one name is ambiguous and stays an error: a release that
    # ships two different installers must not be guessed at.
    chosen = None
    for template in (ASSET_NAME,) + LEGACY_ASSET_NAMES:
        candidate = template % version
        matches = [asset for asset in assets if asset.get("name") == candidate]
        if len(matches) > 1:
            raise UpdateError("Expected exactly one matching installer")
        if matches:
            chosen = (candidate, matches[0])
            break
    if chosen is None:
        raise UpdateError("Expected exactly one matching installer")
    name, asset = chosen
    url = f"https://github.com/{GH_REPO}/releases/download/{tag}/{name}"
    size, digest = asset.get("size"), asset.get("digest")
    match = _SHA256.fullmatch(digest) if isinstance(digest, str) else None
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != url
            or type(size) is not int or not 0 < size < ASSET_LIMIT or not match):
        raise UpdateError("Invalid installer metadata")
    return Update(version, name, url, size, match[1].lower())


def asset_redirect_allowed(url):
    """Only GitHub's HTTPS release-asset storage; no arbitrary redirects."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (parts.scheme == "https" and parts.netloc in _ASSET_HOSTS
            and bool(parts.path) and not parts.fragment)


class InstallerVerifier:
    def __init__(self, update):
        self.update = update
        self.received = 0
        self._digest = hashlib.sha256()

    def add(self, data):
        if len(data) > self.update.size - self.received:
            raise UpdateError("Installer exceeds its advertised size")
        self.received += len(data)
        self._digest.update(data)

    def finish(self):
        if self.received != self.update.size or self._digest.hexdigest() != self.update.sha256:
            raise UpdateError("Installer size or SHA-256 doesn't match the release")


def staging_version(folder):
    """الإصدار اللي الفولدر ده اتنزّل عشانه، أو "" لو مفيش علامة مفهومة."""
    try:
        with open(os.path.join(str(folder), STAGING_MARKER), encoding="utf-8") as handle:
            text = handle.read(64).strip()
    except OSError:
        return ""
    try:
        version_key(text)
    except UpdateError:
        return ""
    return text


def installed_staging_dirs(download_dir, installed):
    """فولدرات التحديث اللي التحديث بتاعها بقى متثبّت (أو أقدم من الشغال).

    اللي مالوش علامة مقروءة بيتساب: ممكن يكون النسخة الوحيدة من مثبّت اتقال
    للشخص يشغّله، والتخمين أسوأ من شوية ميجابايت على القرص.
    """
    wanted = version_key(installed)
    found = []
    try:
        names = os.listdir(str(download_dir))
    except OSError:
        return found
    for name in names:
        if not name.startswith(STAGING_PREFIX):
            continue
        folder = os.path.join(str(download_dir), name)
        if not os.path.isdir(folder):
            continue
        version = staging_version(folder)
        if not version:
            continue
        try:
            if version_key(version) <= wanted:
                found.append(folder)
        except UpdateError:
            continue
    return found
