"""Check ZIPs received from Actions before publishing any package group."""

import json
import os
from pathlib import Path
from zipfile import ZipFile

from .build_matrix import ARCHES, VERSIONS, job
from .sdk_packages import (
    GROUPS,
    NGINX,
    THEMES,
    components,
    digest,
    matches,
    release_name,
    successful_targets,
)


def verify_archive(path):
    with ZipFile(path) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or not {"SHA256SUMS", "BUILDINFO.json"} <= set(names):
            raise ValueError(f"Duplicate files or missing metadata in {path}")
        expected = "".join(f"{digest(z.read(name))}  {name}\n"
                           for name in sorted(names) if name != "SHA256SUMS")
        if expected.encode() != z.read("SHA256SUMS"):
            raise ValueError(f"Package checksum mismatch in {path}")
        info = json.loads(z.read("BUILDINFO.json"))
        files = {f.filename: f.file_size for f in z.infolist() if f.filename not in ("BUILDINFO.json", "SHA256SUMS")}
    if (info["schema_version"] != 2 or info["status"] != "success"
            or info["github"]["run_id"] != os.environ["GITHUB_RUN_ID"]
            or info["repository"]["commit"] != os.environ["GITHUB_SHA"]):
        raise ValueError(f"Wrong build for {path}")

    build, group, sdk = info["build"], info["group"], info["sdk"]
    name, arch, version = group["name"], build["package_arch_name"], sdk["version"]
    if name not in GROUPS or arch not in ARCHES or version not in VERSIONS:
        raise ValueError(f"Unknown package group, architecture or SDK in {path}")
    row = job(version, arch)
    if any(sdk[k] != row["openwrt_" + k] for k in ("target", "subtarget")) or sdk["profile"] != row["openwrt_target_profile"]:
        raise ValueError(f"Wrong SDK target for {path}")
    suffix = "all" if name in THEMES else arch
    if path.name != f"{version}-{name}-{suffix}.zip":
        raise ValueError(f"Unexpected archive name {path}")

    variants = [v for v in NGINX if v in group["required"]]
    required, optional, parts = components(name, variants)
    targets = [f"package/{part}/compile" for part in parts]
    if not required or required != group["required"] or targets != group["targets"]:
        raise ValueError(f"Inconsistent group definition for {path}")
    if not set(targets) <= successful_targets(build["compile_results"]):
        raise ValueError(f"Failed or missing compilation in {path}")

    seen, architectures = set(), set()
    extension = ".ipk" if version in ("23.05", "24.10") else ".apk"
    for member in group["files"]:
        package, original = member["package"], member["original"]
        source_arch = member["architecture"]
        if package in seen or package not in required + optional or not matches(original, package):
            raise ValueError(f"Unexpected package {package} in {path}")
        if Path(original).name != original or not original.endswith(extension):
            raise ValueError(f"Unexpected package filename {original}")
        if source_arch not in ("all", "noarch") and not (
                source_arch in ("x86_64", "x86-64") if arch == "x86-64" else
                source_arch == "aarch64" or source_arch.startswith("aarch64_")):
            raise ValueError(f"Wrong package architecture {source_arch} for {path}")
        expected_name, original_arch = release_name(Path(source_arch) / "feed" / original, version, suffix)
        if original_arch != source_arch or expected_name != member["filename"] or not files.pop(expected_name, 0):
            raise ValueError(f"Missing or mismatched package {original} in {path}")
        seen.add(package)
        architectures.add(source_arch)
    if files or set(required) - seen or sorted(architectures) != group["architectures"]:
        raise ValueError(f"Unexpected or incomplete file list in {path}")
    return info
