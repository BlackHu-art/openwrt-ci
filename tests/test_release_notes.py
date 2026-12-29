import unittest
from unittest.mock import patch

from scripts.release_notes import firmware_notes, package_notes
from scripts.release_tags import GROUPS, SDK_FULL, firmware_tag, packages_tag

ENV = dict(GITHUB_REPOSITORY="example/fork", GITHUB_RUN_ID="42", GITHUB_SHA="b"*40, GITHUB_RUN_ATTEMPT="1")


@patch.dict("os.environ", ENV)
class ReleaseNotesTest(unittest.TestCase):
    def test_unique_groups_and_attempts(self):
        tags = set()
        for group, (prefix, series) in GROUPS.items():
            kernel = series + ".68"
            tag = firmware_tag(group, prefix, kernel)
            self.assertTrue(tag.startswith(f"fw-{group}-k{kernel}-"))
            self.assertTrue(tag.endswith("-r42-a1-" + "b"*12))
            tags.add(tag)
            info = {"tag": tag, "group": group, "prefix": prefix, "kernel": kernel, "lan_ip": "10.0.0.1",
                    "created_at": "2026-12-27T13:30:00+08:00", "target": "qualcommax/ipq60xx",
                    "commit": ENV["GITHUB_SHA"], "run_id": "42", "source": {
                        "repository": "https://github.com/example/src.git", "commit": "a"*40, "branch": "test"},
                    "luci": ["luci-app-test"]}
            title, body = firmware_notes(info)
            self.assertIn(group, title)
            self.assertIn("runs/42", body)
            self.assertIn(f"example/fork/releases/download/{tag}/{prefix}.index.json", body)
            self.assertIn("luci-app-test", body)
            self.assertEqual("Mango-DVK" in body, group == "IPQ60XX")
            self.assertEqual("全格式" in body, group == "x86-64-disk")
            self.assertEqual("RE-CS-07" in body, "NoWiFi" in group)
            with patch.dict("os.environ", GITHUB_RUN_ATTEMPT="2"):
                self.assertNotEqual(tag, firmware_tag(group, prefix, kernel))
        self.assertEqual(len(tags), 8)
        with self.assertRaises(ValueError):
            firmware_tag("JDCloud-6.12", "Arthur.Athena", "6.18.68")
        with self.assertRaises(ValueError):
            firmware_tag("JDCloud-6.12", "Arthur.Athena.Taiyi.NoWiFi", "6.12.122")

    def test_selected_packages_and_full_have_distinct_links(self):
        full = packages_tag("ALL", "ALL", "ALL")
        self.assertTrue(full.startswith(SDK_FULL + "-"))
        selection = ("main", "aarch64", "nginx")
        partial = packages_tag(*selection)
        self.assertTrue(partial.startswith("sdk-part-main-aarch64-nginx-"))
        name = "main-nginx-aarch64.zip"
        entry = {"target": "qualcommax/ipq60xx", "architectures": ["aarch64_cortex-a53"]}
        title, body = package_notes({"tag": partial, "selection": selection, "files": {name: entry},
                                     "run_id": "42", "commit": ENV["GITHUB_SHA"]})
        self.assertIn("nginx", title)
        self.assertIn(f"/download/{partial}/{name}", body)
        self.assertIn(f"/download/{partial}/Packages.index.json", body)
        self.assertIn("aarch64_cortex-a53", body)
        self.assertNotIn(full, body)
        self.assertNotIn("/download/Packages/", body)
        with self.assertRaises(ValueError):
            packages_tag("ALL", "ALL", "bad/input")
        with patch.dict("os.environ", GITHUB_SHA="not-a-commit"), self.assertRaises(ValueError):
            packages_tag(*selection)
