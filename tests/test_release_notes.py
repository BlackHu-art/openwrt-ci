import unittest
from unittest.mock import patch

from scripts.release_notes import firmware_notes, package_notes


@patch.dict("os.environ", GITHUB_REPOSITORY="example/fork")
class ReleaseNotesTest(unittest.TestCase):
    def info(self, prefix, plugin, run):
        return {"tag": "JDCloud", "prefix": prefix, "kernel": "6.18.68", "lan_ip": "10.0.0.1",
                "created_at": "2026-12-27T13:30:00+08:00", "target": "qualcommax/ipq60xx",
                "repository": "https://github.com/example/fork", "commit": "b" * 40, "run_id": str(run),
                "run_attempt": "1", "source": {"repository": "https://github.com/example/src.git",
                "commit": "a" * 40, "branch": "test"}, "files": {"image.bin": {}}, "luci": [plugin]}

    def test_jd_shared_tag_and_partial_rerun(self):
        wifi = self.info("Arthur.Athena", "luci-app-openlist2", 123)
        nowifi = self.info("Arthur.Athena.Taiyi.NoWiFi", "luci-app-gecoosac", 124)
        title, body = firmware_notes(wifi, "old release before migration")
        self.assertEqual(title, "ImmortalWrt · JDCloud · 6.18.68 · 2026-12-27")
        self.assertIn("RE-CS-07", body)
        self.assertIn("nowifi", body)
        self.assertIn("Arthur.Athena.Taiyi.NoWiFi.sha256sums", body)
        _, body = firmware_notes(nowifi, body)
        self.assertIn("luci-app-openlist2", body)
        self.assertIn("luci-app-gecoosac", body)
        wifi.update(run_id="125", luci=["luci-app-lucky"])
        _, body = firmware_notes(wifi, body)
        self.assertIn("luci-app-gecoosac", body)
        self.assertIn("luci-app-lucky", body)
        self.assertIn("runs/124", body)
        self.assertIn("runs/125", body)
        self.assertNotIn("runs/123", body)
        self.assertNotIn("luci-app-openlist2", body)
        self.assertIn("https://github.com/example/fork/releases/download/JDCloud/Arthur.Athena.index.json", body)
        self.assertEqual(firmware_notes(wifi, body)[1], body)

    def test_non_jd_release(self):
        info = self.info("IPQ60XX", "luci-app-test", 126)
        info.update(tag="IPQ60XX", kernel="6.12.122")
        title, body = firmware_notes(info, "")
        self.assertIn("LibWrt", title)
        self.assertIn("Mango-DVK", body)
        self.assertNotIn("NoWiFi", body)
        info.update(tag="x86-64-disk", prefix="x86.64")
        title, body = firmware_notes(info, "")
        self.assertIn("ImmortalWrt", title)
        self.assertIn("全格式", body)
        self.assertNotIn("Mango-DVK", body)

    def test_preserve_other_packages(self):
        def entry(run):
            return {"run_id": str(run), "sdk": "23.05", "target": "mediatek/filogic",
                    "architectures": ["aarch64_cortex-a53", "all"]}
        one = "23.05-nginx-aarch64.zip"
        two = "23.05-luci-app-lucky-aarch64.zip"
        _, body = package_notes({one: entry(120), two: entry(121)}, "")
        _, body = package_notes({one: entry(123)}, body)
        self.assertNotIn("runs/120", body)
        self.assertIn("runs/121", body)
        self.assertIn("runs/123", body)
        self.assertIn("aarch64_cortex-a53", body)
        self.assertIn("只选一个", body)
        self.assertIn("Packages.index.json", body)
        self.assertEqual(package_notes({one: entry(123)}, body)[1], body)
