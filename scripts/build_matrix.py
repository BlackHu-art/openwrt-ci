"""Turn the SDK dispatch choices into jobs shared by CI and its tests."""

import json
import os
from pathlib import Path

from .sdk_packages import THEMES, enabled, normalize_selection, plan

VERSIONS = ("main", "25.12", "24.10", "23.05")
ARCHES = ("x86-64", "aarch64")


def job(version, arch):
    if arch == "x86-64":
        target, subtarget, profile = "x86", "64", ""
        config = "configs/x86-64.config configs/Packages.config"
    elif version in ("23.05", "24.10"):
        target, subtarget, profile = "mediatek", "filogic", "rax3000m"
        config = "configs/Packages.config"
    else:
        target, subtarget, profile = "qualcommax", "ipq60xx", ""
        config = "configs/JDCloud.config configs/Packages.config"
    return {"sdk_version": version, "name": arch, "openwrt_target": target,
            "openwrt_subtarget": subtarget, "openwrt_target_profile": profile,
            "config_files": config}


def matrix(version, arch, package):
    package = normalize_selection(package)
    if version not in ("ALL", *VERSIONS) or arch not in ("ALL", *ARCHES):
        raise ValueError(f"Unsupported SDK choices: {version}, {arch}, {package}")
    versions = VERSIONS if version == "ALL" else [version]
    arches = ARCHES if arch == "ALL" else [arch]
    if arch == "ALL" and package in THEMES:
        arches = ["x86-64"]
    return {"include": [job(v, a) for v in versions for a in arches]}


def expected_archives(version, arch, package):
    files = set()
    for row in matrix(version, arch, package)["include"]:
        config = set().union(*(enabled(Path(path)) for path in row["config_files"].split()))
        groups, _ = plan(normalize_selection(package), row["name"], arch, config, config)
        for group in groups:
            suffix = "all" if group in THEMES else row["name"]
            files.add(f'{row["sdk_version"]}-{group}-{suffix}.zip')
    return files


if __name__ == "__main__":
    jobs = matrix(os.environ["SELECTED_SDK_VERSION"], os.environ["SELECTED_ARCH"], os.environ["SELECTED_PACKAGE"])
    print("matrix=" + json.dumps(jobs, separators=(",", ":")))
