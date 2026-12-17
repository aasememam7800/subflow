"""Stable Windows update feed contract. No networking or UI in this module."""
import hashlib
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

GH_REPO = "aasememam7800/subflow"
FEED_URL = f"https://api.github.com/repos/{GH_REPO}/releases/latest"
FEED_LIMIT = 1024 * 1024
ASSET_LIMIT = 2 * 1024**3  # GitHub's per-asset limit
INSTALL_MUTEX = "SubFlow4_Running_9C1B4A2E"
_VERSION = re.compile(r"v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", re.ASCII)
_SHA256 = re.compile(r"sha256:([0-9a-fA-F]{64})", re.ASCII)
_ASSET_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class UpdateError(ValueError):
    pass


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
    name = f"SubFlow4_Setup_v{version}.exe"
    url = f"https://github.com/{GH_REPO}/releases/download/{tag}/{name}"
    assets = release.get("assets")
    if not isinstance(assets, list) or any(not isinstance(asset, dict) for asset in assets):
        raise UpdateError("Missing release assets")
    matches = [asset for asset in assets if asset.get("name") == name]
    if len(matches) != 1:
        raise UpdateError("Expected exactly one matching installer")
    asset = matches[0]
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
