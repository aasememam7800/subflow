import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from subflow_update import (ASSET_LIMIT, FEED_LIMIT, GH_REPO, STAGING_MARKER,
                            InstallerVerifier, UpdateError, asset_redirect_allowed,
                            installed_staging_dirs, parse_release, version_key)


INSTALLER = b"MZ fake installer data for testing only"


def release_fixture(version="3.4.37"):
    tag = "v" + version
    name = f"Mihbar4_Setup_{tag}.exe"
    return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [{
        "name": name, "state": "uploaded", "size": len(INSTALLER),
        "browser_download_url": f"https://github.com/{GH_REPO}/releases/download/{tag}/{name}",
        "digest": "sha256:" + hashlib.sha256(INSTALLER).hexdigest(),
    }]}


class UpdateContractTests(unittest.TestCase):
    def test_numeric_order_and_downgrade(self):
        self.assertGreater(version_key("3.4.10"), version_key("v3.4.9"))
        self.assertGreater(version_key("v4.0.0"), version_key("3.99.99"))
        self.assertEqual(version_key("v3.4.36"), version_key("3.4.36"))
        for current in ("3.4.37", "3.4.38", "4.0.0"):
            self.assertIsNone(parse_release(json.dumps(release_fixture()), current))

    def test_reject_noncanonical_versions(self):
        for bad in (None, 123, "", "3.4", "03.4.37", "3.4.37.0", "4.٠.0",
                    " v3.4.37", "v3.4.37\n", "release 3.4.37", "v3.4.37-rc.1", "v3.4.37+foo"):
            with self.subTest(bad=bad), self.assertRaises(UpdateError):
                version_key(bad)

    def test_accept_correct_version_asset_and_digest(self):
        data = release_fixture("4.0.0")
        data["assets"].insert(0, {"name": "SubFlow.zip"})
        update = parse_release(json.dumps(data), "3.4.36")
        self.assertEqual(update.version, "4.0.0")
        self.assertEqual(update.name, "Mihbar4_Setup_v4.0.0.exe")
        self.assertEqual(update.size, len(INSTALLER))
        self.assertEqual(update.sha256, hashlib.sha256(INSTALLER).hexdigest())

    def test_ignore_drafts_and_prereleases(self):
        for flag in ("draft", "prerelease"):
            data = release_fixture()
            data[flag] = True
            self.assertIsNone(parse_release(json.dumps(data), "3.4.36"))
            data[flag] = "false"
            with self.assertRaises(UpdateError):
                parse_release(json.dumps(data), "3.4.36")

    def test_reject_wrong_and_ambiguous_assets(self):
        for key, value in (("name", "Mihbar4_Setup_v3.4.36.exe"), ("state", "new"),
                           ("browser_download_url", "https://github.com/fake/subflow/anything.exe"),
                           ("digest", None), ("digest", "sha256:" + "z" * 64),
                           ("size", True), ("size", "12"), ("size", 0), ("size", ASSET_LIMIT)):
            data = release_fixture()
            data["assets"][0][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(UpdateError):
                parse_release(json.dumps(data), "3.4.36")
        data = release_fixture()
        data["assets"] *= 2
        with self.assertRaises(UpdateError):
            parse_release(json.dumps(data), "3.4.36")

    def test_a_release_that_carries_only_the_old_name_still_updates(self):
        """A copy installed before the rename only knows the old asset name.

        That copy runs the old updater, so nothing in this build can teach it a new
        name. A release published under the new name alone would leave it finding no
        asset it recognises, with nothing to report and no way forward.
        """
        data = release_fixture("4.0.0")
        legacy = "SubFlow4_Setup_v4.0.0.exe"
        data["assets"][0]["name"] = legacy
        data["assets"][0]["browser_download_url"] = (
            f"https://github.com/{GH_REPO}/releases/download/v4.0.0/{legacy}")
        update = parse_release(json.dumps(data), "3.4.36")
        self.assertEqual(update.name, legacy)
        self.assertTrue(update.url.endswith("/" + legacy))

    def test_the_transition_release_prefers_the_new_name(self):
        """Both names, same bytes: a new copy downloads the Mihbar file name."""
        data = release_fixture("4.0.0")
        legacy = dict(data["assets"][0])
        legacy["name"] = "SubFlow4_Setup_v4.0.0.exe"
        legacy["browser_download_url"] = (
            f"https://github.com/{GH_REPO}/releases/download/v4.0.0/SubFlow4_Setup_v4.0.0.exe")
        data["assets"].append(legacy)
        update = parse_release(json.dumps(data), "3.4.36")
        self.assertEqual(update.name, "Mihbar4_Setup_v4.0.0.exe")
        self.assertTrue(update.url.endswith("/Mihbar4_Setup_v4.0.0.exe"))

    def test_two_assets_under_one_name_are_still_ambiguous(self):
        """Two different installers under one name must not be guessed at."""
        for name in ("Mihbar4_Setup_v4.0.0.exe", "SubFlow4_Setup_v4.0.0.exe"):
            data = release_fixture("4.0.0")
            data["assets"][0]["name"] = name
            data["assets"][0]["browser_download_url"] = (
                f"https://github.com/{GH_REPO}/releases/download/v4.0.0/{name}")
            data["assets"].append(dict(data["assets"][0]))
            with self.subTest(name=name), self.assertRaises(UpdateError):
                parse_release(json.dumps(data), "3.4.36")

    def test_reject_invalid_feed(self):
        for raw in (b"{", b"null", b"[]", b"\xff", b" " * (FEED_LIMIT + 1),
                    b'{"draft": true, "draft":false, "prerelease":false}'):
            with self.assertRaises(UpdateError):
                parse_release(raw, "3.4.36")
        data = release_fixture()
        data["tag_name"] = "3.4.37"
        with self.assertRaises(UpdateError):
            parse_release(json.dumps(data), "3.4.36")

    def test_redirects_stay_on_expected_https_hosts(self):
        self.assertTrue(asset_redirect_allowed("https://release-assets.githubusercontent.com/file?sig=x"))
        for url in ("http://release-assets.githubusercontent.com/file", "//objects.githubusercontent.com/x",
                    "https://evil.test", "https://release-assets.githubusercontent.com@evil.test/file",
                    "https://evil.test@release-assets.githubusercontent.com/file",
                    "https://release-assets.githubusercontent.com.evil.test/file",
                    "https://objects.githubusercontent.com:444/file", "https://[broken/file"):
            with self.subTest(url=url):
                self.assertFalse(asset_redirect_allowed(url))

    def test_stream_verification_rejects_corruption_truncation_and_extra_bytes(self):
        update = parse_release(json.dumps(release_fixture()), "3.4.36")
        valid = InstallerVerifier(update)
        valid.add(INSTALLER[:8])
        valid.add(INSTALLER[8:])
        valid.finish()
        for data in (INSTALLER[:-1], INSTALLER[:-1] + b"!", INSTALLER + b"!"):
            with self.assertRaises(UpdateError):
                invalid = InstallerVerifier(update)
                invalid.add(data)
                invalid.finish()


class StagingSweepTests(unittest.TestCase):
    """فولدر التنزيل بيتشال لما تحديثه يبقى متثبّت، وما بيتشالش قبل كده."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def staged(self, name, version):
        folder = self.root / name
        folder.mkdir()
        if version is not None:
            (folder / STAGING_MARKER).write_text(version, encoding="utf-8")
        return folder

    def test_an_installed_update_is_swept_and_a_newer_one_is_kept(self):
        installed = self.staged("Mihbar-old", "3.4.36")
        newer = self.staged("Mihbar-new", "3.4.99")
        self.assertEqual([str(installed)],
                         installed_staging_dirs(self.root, "3.4.36"))
        self.assertTrue(newer.is_dir(), "an installer still waiting to be run was selected")

    def test_a_folder_with_no_marker_is_left_alone(self):
        """مفيش علامة = مش عارفين: ممكن يكون النسخة الوحيدة اللي الشخص معاه."""
        blind = self.staged("Mihbar-blind", None)
        self.assertEqual([], installed_staging_dirs(self.root, "3.4.36"))
        self.assertTrue(blind.is_dir())

    def test_a_folder_that_is_not_ours_is_ignored(self):
        other = self.root / "downloads"
        other.mkdir()
        (other / STAGING_MARKER).write_text("1.0.0", encoding="utf-8")
        self.assertEqual([], installed_staging_dirs(self.root, "3.4.36"))

    def test_a_missing_download_folder_is_not_an_error(self):
        self.assertEqual([], installed_staging_dirs(self.root / "nope", "3.4.36"))
