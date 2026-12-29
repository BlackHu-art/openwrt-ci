import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.sources import LOCK, pinned_feeds, revision


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


class SourceLockTest(unittest.TestCase):
    def test_reviewed_repositories_and_revisions(self):
        self.assertEqual({kind: len(pins) for kind, pins in LOCK.items()},
                         {"firmware": 3, "feeds": 8, "plugins": 17})
        for kind, pins in LOCK.items():
            for key, sha in pins.items():
                with self.subTest(kind=kind, key=key):
                    url, branch = key.rsplit("@", 1)
                    self.assertRegex(url, r"^https://github\.com/[^/@]+/[^/@]+$")
                    self.assertTrue(branch)
                    self.assertNotEqual(sha, "0" * 40)
                    self.assertRegex(sha, "^[0-9a-f]{40}$")
                    self.assertEqual(revision(kind, url + ".git", branch), sha)

    def test_workflows_use_locked_sources(self):
        sources = set()
        for path in WORKFLOWS.glob("*.yml"):
            if path.name.endswith(("-LibWrt.yml", "-ImmortalWrt.yml")):
                text = path.read_text()
                url = re.search(r"repo_url: (\S+)", text)[1].removesuffix(".git")
                branch = re.search(r"repo_branch: (\S+)", text)[1]
                sources.add(f"{url}@{branch}")
        self.assertEqual(sources, set(LOCK["firmware"]))
        for name in ("Build-OpenWrt", "Build-Packages"):
            workflow = (WORKFLOWS / f"{name}.yml").read_text()
            self.assertIn("OPENWRT_SOURCE_LOCK: ${{ github.workspace }}/scripts/sources.py", workflow)

    def test_feeds_keep_comments_and_distinguish_branches(self):
        nss = "https://github.com/laipeng668/nss-packages.git"
        lib = revision("feeds", nss, "NSS-LibWrt")
        jd = revision("feeds", nss, "HEAD")
        self.assertNotEqual(lib, jd)
        for suffix, sha in ((";NSS-LibWrt", lib), ("", jd)):
            text = f"  # disabled feed\n\nsrc-git nss_packages {nss}{suffix}"
            self.assertEqual(pinned_feeds(text), f"  # disabled feed\n\nsrc-git nss_packages {nss}^{sha}\n")
        for line in (f"src-git nss {nss};other", f"src-git nss {nss}^{jd}",
                     f"src-link nss {nss}", "src-git unknown https://example.invalid/feed"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                pinned_feeds(line)

    def test_pinned_feed_files_match_the_reviewed_upstream_layouts(self):
        # Each profile selects a different subset of the eight feed locks.
        common = [
            f"src-git {name} https://github.com/{owner}/{name}.git;openwrt-25.12"
            for owner, name in (("immortalwrt", "packages"), ("immortalwrt", "luci"),
                                ("openwrt", "routing"), ("openwrt", "telephony"), ("openwrt", "video"))
        ]
        nss = "src-git nss_packages https://github.com/laipeng668/nss-packages.git"
        sqm = "src-git sqm_scripts_nss https://github.com/qosmio/sqm-scripts-nss.git"
        for profile in (common, [nss, sqm, *common], [nss + ";NSS-LibWrt", sqm, *common]):
            with self.subTest(first_feed=profile[0]):
                actual = pinned_feeds("\n".join(profile)).splitlines()
                self.assertEqual(len(actual), len(profile))
                for original, locked in zip(profile, actual):
                    prefix, _, branch = original.partition(";")
                    sha = revision("feeds", prefix.split()[-1], branch or "HEAD")
                    self.assertEqual(locked, f"{prefix}^{sha}")

    def test_plugin_repositories_are_branch_specific(self):
        packages = "https://github.com/laipeng668/packages"
        refs = {revision("plugins", packages, b) for b in ("master", "nginx", "frp-binary")}
        self.assertEqual(len(refs), 3)
        with self.assertRaises(ValueError):
            revision("plugins", packages, "main")
        with self.assertRaises(ValueError):
            revision("feeds", packages, "master")

    def test_locked_plugins_cover_sdk_defaults_and_firmware_extras(self):
        script = (ROOT / "scripts/SDK-script.sh").read_text()
        defaults = dict(re.findall(r'^(\w+)="\$\{\1:-([^}]+)\}"$', script, re.M))
        expected = set()
        for key, branch in defaults.items():
            if key.endswith("_REF"):
                package = key.removesuffix("_REF")
                if package in ("GOLANG", "FRP", "NGINX"):
                    package = "PACKAGES"
                elif package == "FRP_LUCI":
                    package = "LUCI"
                expected.add(f"{defaults[package + '_REPO']}@{branch}")
        firmware_only = {
            "NONGFAH/luci-app-athena-led@main", "laipeng668/luci@master",
            "Openwrt-Passwall/openwrt-passwall@main", "Openwrt-Passwall/openwrt-passwall-packages@main",
            "immortalwrt/luci@master", "immortalwrt/packages@master",
        }
        expected.update("https://github.com/" + key for key in firmware_only)
        self.assertEqual(expected, set(LOCK["plugins"]))

    def test_mango_dvk_excludes_both_passwall_translations(self):
        # A translation depends on the app and can pull it back into a size-limited image.
        config = (ROOT / "configs/IPQ60XX.config").read_text()
        key = "CONFIG_TARGET_DEVICE_PACKAGES_qualcommax_ipq60xx_DEVICE_8devices_mango-dvk"
        packages = re.search(rf'^{key}="([^"]+)"$', config, re.M)[1].split()
        for name in ("luci-app-passwall", "luci-i18n-passwall-zh-cn",
                     "luci-i18n-passwall-zh-tw", "xray-core", "geoview"):
            self.assertIn("-" + name, packages)
            self.assertNotIn(name, packages)
        self.assertIn("CONFIG_PACKAGE_luci-app-passwall=y", (ROOT / "configs/General.config").read_text())


class LockedCheckoutTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.origin = self.root / "upstream"
        self.checkout = self.root / "checkout"
        self.lock = self.root / "sources.json"
        shutil.copyfile(ROOT / "scripts/sources.py", self.lock.with_suffix(".py"))
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file", GIT_CLONE_RETRY_COUNT="1",
                        OPENWRT_SOURCE_LOCK=str(self.lock.with_suffix(".py")))
        self.origin.mkdir()
        self.git(self.origin, "init", "-b", "main")
        self.git(self.origin, "config", "uploadpack.allowFilter", "true")
        for name in ("net/nginx", "net/other"):
            (self.origin / name).mkdir(parents=True)
        self.file = Path("net/nginx/Makefile")
        (self.origin / "net/other/Makefile").write_text("other")
        (self.origin / self.file).write_text("reviewed")
        self.commit("reviewed")
        self.sha = self.git(self.origin, "rev-parse", "HEAD")
        self.key = self.origin.as_uri() + "@main"
        (self.origin / self.file).write_text("new upstream")
        self.commit("advance main")

    def git(self, directory, *args):
        return subprocess.check_output(["git", "-C", directory, *args], env=self.env, text=True).strip()

    def commit(self, message):
        self.git(self.origin, "add", ".")
        self.git(self.origin, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-q", "-m", message)

    def clone(self, *paths, **extra):
        return subprocess.run(
            ["bash", "-c", 'source "$1"; shift; clone_with_retry "$@"', "test",
             ROOT / "scripts/source-retry.sh", self.checkout, self.origin.as_uri(), "main", *paths],
            env={**self.env, **extra}, text=True, capture_output=True, timeout=30)

    def test_firmware_and_sparse_plugin_follow_the_pin_after_branch_advances(self):
        # file:// exercises the depth-one fetch path instead of Git's local hard-link optimization.
        for kind, paths in (("firmware", ()), ("plugins", ("net/nginx",))):
            with self.subTest(kind=kind):
                self.lock.write_text(json.dumps({kind: {self.key: self.sha}}))
                result = self.clone(*paths, **({"SOURCE_KIND": kind} if not paths else {}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), self.sha)
                self.assertNotEqual(self.git(self.origin, "rev-parse", "HEAD"), self.sha)
                self.assertEqual((self.checkout / self.file).read_text(), "reviewed")
                self.assertEqual((self.checkout / "net/other/Makefile").exists(), not paths)

    def test_missing_invalid_and_unavailable_pins_never_fall_back_to_latest(self):
        for pins in (None, {}, {self.key: "abc123"}, {self.key: "f" * 40}):
            with self.subTest(pins=pins):
                if pins is not None:
                    self.lock.write_text(json.dumps({"plugins": pins}))
                result = self.clone("net/nginx")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.checkout.exists())
