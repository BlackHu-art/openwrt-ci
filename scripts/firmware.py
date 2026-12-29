"""Prepare an OpenWrt build, check its products and record exactly what can be released."""

import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .customize import default_ip, project_url

FORMATS = ("ISO", "QCOW2", "VDI", "VMDK", "VHDX")
X86 = "CONFIG_TARGET_x86_64_DEVICE_generic=y"
DEVICE = re.compile(r"CONFIG_TARGET_DEVICE_qualcommax_\w+_DEVICE_(.+)=y")
ENV = os.environ


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def compose(device, general, extra, remove_sqm, disk_only):
    lines = f"{device}\n{general}\n{extra}".splitlines()
    if remove_sqm:
        lines = [line for line in lines if line != "CONFIG_PACKAGE_sqm-scripts-nss=y"]
    if disk_only:
        if X86 not in lines:
            raise ValueError("disk_only requires an x86-64 configuration")
        for fmt in FORMATS:
            key = f"CONFIG_{fmt}_IMAGES"
            lines = [s for s in lines if not s.startswith(key + "=") and s != f"# {key} is not set"]
            lines.append(f"# {key} is not set")
    return "\n".join(lines) + "\n"


def inspect_config(requested, actual, disk_only):
    lines = set(requested.splitlines())
    enabled = set(actual.splitlines())
    required = {key for key in lines if DEVICE.fullmatch(key) or key == X86}
    if not required:
        raise ValueError("No supported firmware targets requested")
    formats = {f"CONFIG_{fmt}_IMAGES=y" for fmt in FORMATS}
    if X86 in required:
        required |= lines & {"CONFIG_TARGET_ROOTFS_EXT4FS=y", "CONFIG_TARGET_ROOTFS_SQUASHFS=y",
                             "CONFIG_GRUB_IMAGES=y", "CONFIG_GRUB_EFI_IMAGES=y"}
        if disk_only and formats & enabled:
            raise ValueError(f"Unexpected disk-only formats: {sorted(formats & enabled)}")
        if not disk_only:
            required |= lines & formats
    missing = required - enabled
    if missing:
        raise ValueError("Dropped by make defconfig: " + ", ".join(sorted(missing)))
    return sorted(match[1] for key in required if (match := DEVICE.fullmatch(key)))


def check_images(root, requested, actual, image_prefix, disk_only):
    profiles = inspect_config(requested, actual, disk_only)
    files = {p.name for p in root.iterdir() if p.is_file() and p.stat().st_size}
    expected = [f"{image_prefix}-{profile}-squashfs-sysupgrade.bin" for profile in profiles]
    if X86 in requested.splitlines():
        enabled = set(actual.splitlines())
        if not any(re.fullmatch(re.escape(image_prefix) + r"-.+-combined(-efi)?\.img(\.gz)?", f) for f in files):
            raise ValueError(f"No non-empty combined disk image for {image_prefix}")
        roots = [fs for key, fs in (("EXT4FS", "ext4"), ("SQUASHFS", "squashfs"))
                 if f"CONFIG_TARGET_ROOTFS_{key}=y" in enabled]
        boot = [suffix for key, suffix in (("GRUB", ""), ("GRUB_EFI", "-efi"))
                if f"CONFIG_{key}_IMAGES=y" in enabled]
        formats = ["img"] + [fmt.lower() for fmt in FORMATS[1:] if f"CONFIG_{fmt}_IMAGES=y" in enabled]
        expected.append(f"{image_prefix}-kernel.bin")
        for fs in roots:
            expected.append(f"{image_prefix}-{fs}-rootfs.img")
            for suffix in boot:
                expected.extend(f"{image_prefix}-{fs}-combined{suffix}.{ext}" for ext in formats)
        if "CONFIG_ISO_IMAGES=y" in enabled:
            expected.extend(f"{image_prefix}-image{suffix}.iso" for suffix in boot)
    missing = [name for name in expected if name not in files and
               (profiles or name + ".gz" not in files)]
    if missing:
        raise ValueError("Missing or empty images: " + ", ".join(missing))
    print(f"Verified {len(expected)} required images for {image_prefix}")


def check_kernel(manifest, expected):
    match = re.search(r"^kernel\s+-\s+(\d+\.\d+\.\d+)(?:[~-]|\s|$)", manifest, re.MULTILINE)
    if not match or match[1] != expected:
        raise ValueError(f"Expected kernel {expected}, found {match[1] if match else 'none'}")
    return match[1]


def target(config):
    return "/".join(re.search(rf'^CONFIG_TARGET_{key}="([^"]+)"$', config, re.MULTILINE)[1]
                    for key in ("BOARD", "SUBTARGET"))


def cache_keys(config, revisions):
    # ccache rechecks individual objects. Restoring staging requires an exact match.
    scope = [ENV[k] for k in ("RUNNER_OS", "RUNNER_ARCH", "REPO_URL", "REPO_BRANCH", "KERNEL_FILE",
                              "EXPECTED_KERNEL", "FIRMWARE_GROUP", "ARTIFACT_PREFIX")]
    scope += [target(config), ENV.get("ImageOS", "ubuntu24")]
    scope_hash = hashlib.sha256(json.dumps(scope).encode()).hexdigest()[:24]
    key = f"openwrt-v2-{ENV['ARTIFACT_PREFIX']}-{scope_hash}"
    digest = hashlib.sha256(revisions)
    for item in (config, ENV["CUSTOMIZATION_HASH"], ENV["SOURCE_SHA"], ENV.get("ImageVersion", "")):
        digest.update(b"\0" + item.encode())
    return {"ccache_prefix": key + "-ccache-", "ccache_key": key + "-ccache-" + digest.hexdigest(),
            "staging_key": key + "-staging-" + digest.hexdigest()}


def build_keys(root, requested, disk_only):
    config = (root / ".config").read_text()
    inspect_config(requested, config, disk_only)
    revisions = (root / "third-party-sources.txt").read_bytes()
    for feed in sorted((root / "feeds").iterdir()):
        if (feed / ".git").exists():
            revisions += feed.name.encode() + b"\0" + subprocess.check_output(
                ["git", "-C", str(feed), "rev-parse", "HEAD"])
    keys = cache_keys(config, revisions)
    with open(ENV["GITHUB_OUTPUT"], "a") as out:
        for name, value in keys.items():
            print(f"{name}={value}", file=out)
        print(f"artifact_name=firmware-{ENV['FIRMWARE_GROUP']}-{ENV['ARTIFACT_PREFIX']}-a{ENV['GITHUB_RUN_ATTEMPT']}", file=out)


def inventory(root, prefix):
    ignore = {prefix + ext for ext in (".index.json", ".sha256sums")}
    files = {}
    for path in sorted(root.iterdir()):
        if path.name in ignore:
            continue
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Unexpected or empty artifact: {path}")
        files[path.name] = {"size": path.stat().st_size, "sha256": sha256(path)}
    for suffix in (".config", ".manifest", ".config.buildinfo", ".third-party-sources.txt", ".Packages.tar.gz"):
        if prefix + suffix not in files:
            raise ValueError(f"Missing {prefix}{suffix}")
    return files


def sums(info, index):
    digests = {name: item["sha256"] for name, item in info["files"].items()}
    digests[index.name] = sha256(index)
    return "".join(f"{value}  {name}\n" for name, value in sorted(digests.items()))


def create_index(root, prefix, image_prefix, requested):
    config = (root / f"{prefix}.config").read_text()
    manifest = (root / f"{prefix}.manifest").read_text()
    kernel = check_kernel(manifest, ENV["EXPECTED_KERNEL"])
    check_images(root, requested.read_text(), config, image_prefix, ENV.get("DISK_ONLY") == "true")
    for name in ("feeds.buildinfo", "version.buildinfo", "profiles.json"):
        if (root / name).is_file():
            (root / name).rename(root / f"{prefix}.{name}")
    info = {
        "schema_version": 2, "group": ENV["FIRMWARE_GROUP"], "prefix": prefix, "image_prefix": image_prefix,
        "kernel": kernel, "target": target(config), "lan_ip": default_ip(),
        "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "repository": project_url(), "commit": ENV["GITHUB_SHA"], "run_id": ENV["GITHUB_RUN_ID"],
        "run_attempt": ENV["GITHUB_RUN_ATTEMPT"],
        "source": {"repository": ENV["REPO_URL"], "branch": ENV["REPO_BRANCH"], "commit": ENV["SOURCE_SHA"]},
        "luci": sorted(set(re.findall(r"^(luci-app-[\w.+-]+)\s", manifest, re.MULTILINE))),
        "files": inventory(root, prefix),
    }
    write_index(root, info)
    return info


def write_index(root, info):
    prefix = info["prefix"]
    index = root / f"{prefix}.index.json"
    index.write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n")
    (root / f"{prefix}.sha256sums").write_text(sums(info, index))


def verify_index(root, prefix, group):
    index = root / f"{prefix}.index.json"
    info = json.loads(index.read_text())
    if (info["schema_version"], info["group"], info["prefix"], info["commit"], info["run_id"], info["repository"]) != (
            2, group, prefix, ENV["GITHUB_SHA"], ENV["GITHUB_RUN_ID"], project_url()):
        raise ValueError("Firmware belongs to a different workflow, group or variant")
    if not 1 <= int(info["run_attempt"]) <= int(ENV["GITHUB_RUN_ATTEMPT"]):
        raise ValueError("Firmware build attempt does not belong to this run")
    if info["files"] != inventory(root, prefix) or (root / f"{prefix}.sha256sums").read_text() != sums(info, index):
        raise ValueError("Firmware inventory or checksums changed in transit")
    return info


def main(command, *args):
    disk_only = ENV.get("DISK_ONLY") == "true"
    if command == "check":
        requested, prefix, image_prefix, expected = args
        check_kernel(Path(f"{prefix}.manifest").read_text(), expected)
        check_images(Path.cwd(), Path(requested).read_text(), Path(f"{prefix}.config").read_text(),
                     image_prefix, disk_only)
        return
    root = Path(ENV["OPENWRT_PATH"])
    requested = Path(ENV["GITHUB_WORKSPACE"]) / ENV["CONFIG_FILE"]
    if command == "prepare":
        general = Path(ENV["GITHUB_WORKSPACE"]) / ENV["GENERAL_CONFIG_FILE"]
        (root / ".config").write_text(compose(requested.read_text(), general.read_text(),
            ENV["EXTRA_CONFIG"], ENV["REMOVE_SQM"] == "true", disk_only))
    elif command == "cache":
        build_keys(root, requested.read_text(), disk_only)
    elif command == "index":
        create_index(Path(args[0]), ENV["ARTIFACT_PREFIX"], args[1], requested)
    else:
        raise ValueError(f"Unknown command {command}")


if __name__ == "__main__":
    main(*sys.argv[1:])
