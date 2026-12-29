import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch

from scripts.firmware import (
    cache_keys,
    check_images,
    compose,
    create_index,
    inspect_config,
    verify_index,
)

SOURCE = "a" * 40
WORKFLOW = "b" * 40
ENV = {"GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": WORKFLOW,
       "GITHUB_REPOSITORY": "test/project", "SOURCE_SHA": SOURCE, "RUNNER_OS": "Linux",
       "RUNNER_ARCH": "X64", "ARTIFACT_PREFIX": "IPQ60XX", "FIRMWARE_GROUP": "IPQ60XX",
       "REPO_URL": "https://github.com/test/source.git", "REPO_BRANCH": "nss",
       "EXPECTED_KERNEL": "6.12.122", "KERNEL_FILE": "kernel-6.12", "CUSTOMIZATION_HASH": "abc"}
ROUTER = "CONFIG_TARGET_DEVICE_qualcommax_ipq60xx_DEVICE_test-router=y"
CONFIG = f'CONFIG_TARGET_BOARD="qualcommax"\nCONFIG_TARGET_SUBTARGET="ipq60xx"\n{ROUTER}\n'
IMAGE = "libwrt-qualcommax-ipq60xx-test-router-squashfs-sysupgrade.bin"


@patch.dict("os.environ", ENV)
class FirmwareTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.request = self.root / "requested"
        self.request.write_text(ROUTER + "\n")
        self.files = self.root / "release"
        self.files.mkdir()
        (self.files / IMAGE).write_bytes(b"actual image")
        (self.files / "IPQ60XX.config").write_text(CONFIG)
        (self.files / "IPQ60XX.manifest").write_text("kernel - 6.12.122~abc\nluci-app-test - 1.2\n")
        for name in ("config.buildinfo", "Packages.tar.gz", "third-party-sources.txt"):
            (self.files / f"IPQ60XX.{name}").write_text("nonempty\n")

    def test_index_integrity_and_provenance(self):
        for name in ("profiles.json", "feeds.buildinfo", "version.buildinfo"):
            (self.files / name).write_text("{}\n")
        create_index(self.files, "IPQ60XX", "libwrt-qualcommax-ipq60xx", self.request)
        info = verify_index(self.files, "IPQ60XX", "IPQ60XX")
        self.assertEqual(info["source"]["commit"], SOURCE)
        self.assertEqual(info["commit"], WORKFLOW)
        self.assertEqual(info["target"], "qualcommax/ipq60xx")
        self.assertEqual(info["kernel"], "6.12.122")
        self.assertEqual(info["luci"], ["luci-app-test"])
        self.assertEqual(len(info["files"]), 9)
        self.assertIn("IPQ60XX.profiles.json", info["files"])
        self.assertIn("IPQ60XX.index.json", (self.files / "IPQ60XX.sha256sums").read_text())
        self.assertFalse((self.files / "profiles.json").exists())
        with patch.dict("os.environ", GITHUB_RUN_ID="43"), self.assertRaises(ValueError):
            verify_index(self.files, "IPQ60XX", "IPQ60XX")
        with self.assertRaises(ValueError):
            verify_index(self.files, "IPQ60XX", "JDCloud")
        extra = self.files / "old.img"
        extra.touch()
        with self.assertRaises(ValueError):
            verify_index(self.files, "IPQ60XX", "IPQ60XX")
        extra.unlink()
        (self.files / IMAGE).write_bytes(b"broken image")
        with self.assertRaises(ValueError):
            verify_index(self.files, "IPQ60XX", "IPQ60XX")

    def test_missing_output_and_wrong_variant(self):
        with self.assertRaises(ValueError):
            create_index(self.files, "IPQ60XX", "libwrt-nowifi-ipq60xx", self.request)
        (self.files / "IPQ60XX.manifest").write_text("kernel - 6.12.1220\n")
        with self.assertRaises(ValueError):
            create_index(self.files, "IPQ60XX", "libwrt-qualcommax-ipq60xx", self.request)

    def test_early_profile_check(self):
        with self.assertRaisesRegex(ValueError, "test-router"):
            inspect_config(ROUTER, CONFIG.replace(ROUTER, ""), False)
        with self.assertRaisesRegex(ValueError, "No supported"):
            inspect_config("", CONFIG, False)

    def test_republish_binds_new_tag_only_after_verifying_source_and_inventory(self):
        from scripts.publish_release import publish_firmware
        from scripts.sources import revision
        url, branch = "https://github.com/laipeng668/LibWrt.git", "25.12-nss"
        plugin = "https://github.com/laipeng668/packages"
        self.files.joinpath("IPQ60XX.third-party-sources.txt").write_text(
            f"Repository\tBranch\tCommit\n{plugin}\tmaster\t{revision('plugins', plugin, 'master')}\n")
        with patch.dict("os.environ", REPO_URL=url, REPO_BRANCH=branch, CONFIG_FILE=str(self.request),
                        SOURCE_SHA=revision("firmware", url, branch)), patch("scripts.publish_release.publish") as post:
            original = create_index(self.files, "IPQ60XX", "libwrt-qualcommax-ipq60xx", self.request)
            with patch.dict("os.environ", REPO_BRANCH="unreviewed"), self.assertRaises(ValueError):
                publish_firmware(None, self.files)
            post.assert_not_called()
            with patch.dict("os.environ", GITHUB_RUN_ATTEMPT="2"):
                publish_firmware(None, self.files)
                public = verify_index(self.files, "IPQ60XX", "IPQ60XX")
            post.assert_called_once()
            self.assertEqual(original["files"], public["files"])
            self.assertEqual(public["run_attempt"], "1")
            self.assertEqual(public["publish_attempt"], "2")
            self.assertEqual(public["tag"], post.call_args.args[2])
            self.assertIn("-r42-a2-", public["tag"])
            self.assertIn("/download/" + public["tag"] + "/", post.call_args.args[3][1])
            self.assertEqual(json.loads((self.files / "IPQ60XX.index.json").read_text()), public)

    def test_cache_changes_for_incompatible_inputs(self):
        def keys(**env):
            with patch.dict("os.environ", env):
                return cache_keys(CONFIG, b"feed revisions")
        base = keys()
        source = keys(SOURCE_SHA="d" * 40)
        self.assertNotEqual(source["staging_key"], base["staging_key"])
        self.assertEqual(source["ccache_prefix"], base["ccache_prefix"])
        for other in [keys(EXPECTED_KERNEL="6.18.68"), keys(FIRMWARE_GROUP="other"),
                      keys(ARTIFACT_PREFIX="NoWiFi"), keys(REPO_URL="https://example.org/alt.git"),
                      keys(REPO_BRANCH="other"), keys(RUNNER_ARCH="ARM64")]:
            self.assertNotEqual(other["ccache_prefix"], base["ccache_prefix"])
            self.assertNotEqual(other["staging_key"], base["staging_key"])
        for other in [keys(CUSTOMIZATION_HASH="def"), cache_keys(CONFIG + "change", b"feed revisions"),
                      cache_keys(CONFIG, b"other feeds")]:
            self.assertNotEqual(other["staging_key"], base["staging_key"])

    def test_disk_only_and_complete_x86(self):
        device = Path("configs/x86-64.config").read_text()
        general = "CONFIG_PACKAGE_sqm-scripts-nss=y\n"
        extra = "CONFIG_TESTING_KERNEL=y\n"
        full = compose(device, general, extra, True, False)
        light = compose(device, general, extra, True, True)
        for key in ("ISO", "VDI", "QCOW2", "VHDX", "VMDK"):
            self.assertIn(f"CONFIG_{key}_IMAGES=y", full)
            self.assertNotIn(f"CONFIG_{key}_IMAGES=y", light)
            self.assertIn(f"# CONFIG_{key}_IMAGES is not set", light)
        self.assertIn(extra, light)
        self.assertNotIn(general, full)
        with self.assertRaises(ValueError):
            compose(CONFIG, general, extra, False, True)
        with self.assertRaisesRegex(ValueError, "QCOW2"):
            inspect_config(device, light, False)
        with self.assertRaises(ValueError):
            inspect_config(device, full, True)
        for option in ("GRUB_IMAGES", "GRUB_EFI_IMAGES", "TARGET_ROOTFS_EXT4FS", "TARGET_ROOTFS_SQUASHFS"):
            key = f"CONFIG_{option}=y"
            self.assertIn(key, light)
            with self.assertRaisesRegex(ValueError, option):
                inspect_config(device, light.replace(key, ""), True)
        for fs in ("squashfs", "ext4"):
            for name in ("combined.img.gz", "combined-efi.img.gz", "rootfs.img.gz"):
                (self.files / f"x86-{fs}-{name}").write_bytes(b"disk")
        (self.files / "x86-kernel.bin").write_bytes(b"kernel")
        check_images(self.files, device, light, "x86", True)
        with self.assertRaisesRegex(ValueError, "vdi"):
            check_images(self.files, device, full, "x86", False)
        for boot in ("", "-efi"):
            for fs in ("squashfs", "ext4"):
                for ext in ("vdi", "qcow2", "vhdx", "vmdk"):
                    (self.files / f"x86-{fs}-combined{boot}.{ext}").write_bytes(b"disk")
            (self.files / f"x86-image{boot}.iso").write_bytes(b"disk")
        check_images(self.files, device, full, "x86", False)
