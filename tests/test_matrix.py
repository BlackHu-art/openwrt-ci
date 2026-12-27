"""Check the actual choices exposed by Build-Packages without running the SDK."""

import itertools
import re
import unittest
from pathlib import Path

from scripts.build_matrix import matrix
from scripts.sdk_packages import enabled, plan


class MatrixTest(unittest.TestCase):
    def test_all_dispatch_choices(self):
        workflow = Path(".github/workflows/Build-Packages.yml").read_text()
        choices = [re.findall(r"^          - '?(.*?)'?$", block, re.MULTILINE) for block in
                   workflow.split("  workflow_call:")[0].split("        options:\n")[1:]]
        versions, arches, packages = choices
        self.assertEqual(versions, ["ALL", "main", "25.12", "24.10", "23.05"])
        self.assertEqual(arches, ["ALL", "x86-64", "aarch64"])
        self.assertEqual(len(set(packages)), 9)
        total = 0
        for version, arch, package in itertools.product(*choices):
            rows = matrix(version, arch, package)["include"]
            vs = versions[1:] if version == "ALL" else [version]
            aa = arches[1:] if arch == "ALL" else [arch]
            if arch == "ALL" and package.startswith("luci-theme-"):
                aa = ["x86-64"]
            self.assertEqual([(r["sdk_version"], r["name"]) for r in rows],
                             list(itertools.product(vs, aa)))
            total += len(rows)
            for row in rows:
                if row["name"] == "x86-64":
                    expected = ("x86", "64", "", "configs/x86-64.config configs/Packages.config")
                elif row["sdk_version"] in ("23.05", "24.10"):
                    expected = ("mediatek", "filogic", "rax3000m", "configs/Packages.config")
                else:
                    expected = ("qualcommax", "ipq60xx", "", "configs/JDCloud.config configs/Packages.config")
                self.assertEqual(tuple(row[k] for k in ("openwrt_target", "openwrt_subtarget",
                                 "openwrt_target_profile", "config_files")), expected)
        self.assertEqual(total, 272)

    def test_default_build_has_56_unique_archives(self):
        archives = []
        for row in matrix("ALL", "ALL", "ALL")["include"]:
            config = set().union(*(enabled(Path(f)) for f in row["config_files"].split()))
            groups, targets = plan("all", row["name"], "ALL", config, config)
            self.assertEqual(len(targets), len(set(targets)))
            for group in groups:
                arch = "all" if group.startswith("luci-theme-") else row["name"]
                archives.append(f'{row["sdk_version"]}-{group}-{arch}.zip')
        self.assertEqual(len(archives), 56)
        self.assertEqual(len(set(archives)), 56)

    def test_legacy_selection_still_works_in_workflow_call(self):
        for alias in ("frp", "frpc", "frps", "nginx-full", "nginx-ssl", "openlist2", "gecoosac", "lucky"):
            self.assertEqual(len(matrix("ALL", "ALL", alias)["include"]), 8)

    def test_invalid_input(self):
        for index in range(3):
            args = ["ALL"] * 3
            args[index] = "unknown"
            with self.assertRaises(ValueError):
                matrix(*args)
