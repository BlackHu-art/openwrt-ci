"""Publish only complete groups. Nothing in this module mutates a historical release."""

import json
import os
import re
import sys
import time
from pathlib import Path

from .build_matrix import expected_archives, matrix
from .customize import project_url
from .firmware import check_images, check_kernel, sha256, verify_index, write_index
from .github_release import NETWORK, GitHub, GitHubError
from .package_release import verify_archive
from .release_notes import firmware_notes, package_notes
from .release_tags import firmware_tag, identity, inventory_digest, packages_tag
from .sdk_packages import normalize_selection
from .sources import revision


def list_assets(api, rid):
    assets = {}
    for asset in api.assets(rid):
        key = asset["name"].casefold()
        if key in assets:
            raise ValueError(f"Ambiguous remote filename: {key}")
        assets[key] = asset
    return assets


def matches(asset, name, item):
    return bool(asset and asset["name"] == name and asset["state"] == "uploaded"
                and asset["size"] == item["size"] and asset["digest"] == "sha256:" + item["sha256"])


def upload(api, rid, path, expected):
    start = time.monotonic()
    for attempt in range(1, 5):
        try:
            asset = api.upload(rid, path, path.name)
        except (GitHubError, *NETWORK) as exc:
            if isinstance(exc, GitHubError) and not exc.transient and exc.status != 422:
                raise
            delay = max(2 ** attempt, getattr(exc, "delay", 0))
            print(f"::warning::{path.name} upload {attempt}: {exc}. Recheck in {delay}s", flush=True)
            time.sleep(delay)
            asset = list_assets(api, rid).get(path.name.casefold())
            if not asset:
                if attempt == 4:
                    raise
                continue
        if not matches(asset, path.name, expected):
            # A starter or a different upload is never promoted, deleted or replaced.
            raise ValueError(f"Draft asset verification failed: {path.name}")
        print(f"{path.name}: {expected['size']} bytes, {time.monotonic()-start:.1f}s, retries={attempt-1}", flush=True)
        return asset["id"]


def verify_remote(api, rid, files, ids):
    assets = list_assets(api, rid)
    if len(assets) != len(files):
        raise ValueError(f"Unexpected number of assets on release {rid}")
    for name, item in files.items():
        asset = assets.get(name.casefold())
        if not matches(asset, name, item) or ids[name] != asset["id"]:
            raise ValueError(f"Asset changed or missing: {name}")


def publish(api, root, tag, notes, verified):
    run, attempt, commit = identity()
    if not tag.endswith(f"-r{run}-a{attempt}-{commit[:12]}") or not tag.startswith(("fw-", "sdk-")):
        raise ValueError("Expected a new tag for this exact workflow attempt")
    files = {}
    for path in sorted(root.iterdir()):
        if (not re.fullmatch(r"[A-Za-z0-9][\w.-]*", path.name) or path.is_symlink()
                or not path.is_file() or not path.stat().st_size):
            raise ValueError(f"Unexpected or empty upload: {path.name}")
        files[path.name] = verified.get(path.name) or {"size": path.stat().st_size, "sha256": sha256(path)}
    if not verified or len({k.casefold() for k in files}) != len(files) or verified.keys() - files.keys():
        raise ValueError("Missing files or case-insensitive filename collision")
    title, body = notes
    body += f"\n\n<!-- inventory-sha256:{inventory_digest(files)} -->"
    draft = api.create_draft(tag, title, body, commit)
    rid = draft["id"]
    print(f"Created draft {rid} for {tag} at {commit}", flush=True)
    if list_assets(api, rid):
        raise ValueError("New draft was not empty")
    ids = {name: upload(api, rid, root / name, item) for name, item in files.items()}
    verify_remote(api, rid, files, ids)
    release = api.publish_draft(rid, tag, title, body, commit)
    verify_remote(api, rid, files, ids)
    if release["body"].replace("\r\n", "\n").strip() != body.strip():
        raise ValueError("Published release description does not match the checked inventory")
    result = f"已发布并核对 [{tag}]({release['html_url']}) 的 {len(files)} 个文件。项目提交 `{commit}`。"
    print(result)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            print(result, file=out)


def verify_plugins(rows):
    if not rows:
        raise ValueError("Missing custom package revisions")
    for url, branch, commit in rows:
        if revision("plugins", url, branch) != commit:
            raise ValueError(f"Custom source differs from lock: {url} {branch}")


def publish_firmware(api, root):
    prefix, group = os.environ["ARTIFACT_PREFIX"], os.environ["FIRMWARE_GROUP"]
    info = verify_index(root, prefix, group)
    repo, branch = os.environ["REPO_URL"], os.environ["REPO_BRANCH"]
    if info["source"] != {"repository": repo, "branch": branch, "commit": revision("firmware", repo, branch)}:
        raise ValueError("Firmware does not match locked source")
    sources = (root / f"{prefix}.third-party-sources.txt").read_text().splitlines()
    verify_plugins([line.split("\t") for line in sources[1:]])
    check_kernel((root / f"{prefix}.manifest").read_text(), info["kernel"])
    check_images(root, Path(os.environ["CONFIG_FILE"]).read_text(), (root / f"{prefix}.config").read_text(),
                 info["image_prefix"], group == "x86-64-disk")
    # Retrying just the release reuses the verified binaries, never the previous tag.
    info["tag"] = firmware_tag(group, prefix, info["kernel"])
    info["publish_attempt"] = identity()[1]
    write_index(root, info)
    publish(api, root, info["tag"], firmware_notes(info), info["files"])


def package_inputs(root, choices):
    """Take one whole successful artifact per row, never merge files across attempts."""
    expected = {(r["sdk_version"], r["name"]) for r in matrix(*choices)["include"]}
    # download-artifact v8 extracts a single matching artifact directly into root,
    # even with merge-multiple disabled. All members must agree on its attempt.
    first = next(root.glob("*.zip"), None)
    if first and len(expected) == 1 and first.is_file() and not first.is_symlink():
        built = int(verify_archive(first)["github"]["run_attempt"])
        if not 1 <= built <= int(identity()[1]):
            raise ValueError("Invalid SDK build attempt")
        return {next(iter(expected)): (built, root)}
    latest = {}
    for folder in root.iterdir():
        match = re.fullmatch(r"([\w.]+)-Packages-(aarch64|x86-64)-a([1-9][0-9]*)", folder.name)
        if not match or not folder.is_dir() or folder.is_symlink():
            raise ValueError(f"Unexpected SDK artifact: {folder.name}")
        row = match[1], match[2]
        attempt = int(match[3])
        if row not in expected or attempt > int(identity()[1]):
            raise ValueError(f"Unexpected SDK row or attempt: {folder.name}")
        if row not in latest or latest[row][0] < attempt:
            latest[row] = attempt, folder
    if expected - latest.keys():
        raise ValueError(f"Missing SDK artifacts: {sorted(expected - latest.keys())}")
    return latest


def publish_packages(api, root):
    choices = tuple(os.environ["SELECTED_" + k] for k in ("SDK_VERSION", "ARCH", "PACKAGE"))
    expected = expected_archives(*choices)
    run, attempt, commit = identity()
    entries, paths = {}, {}
    for (version, arch), (built, folder) in sorted(package_inputs(root, choices).items()):
        row = None
        for path in sorted(folder.iterdir()):
            if (path.name not in expected or path.name in paths or path.is_symlink() or not path.is_file()):
                raise ValueError(f"Unexpected or duplicate ZIP: {path}")
            info = verify_archive(path)
            sdk, build = info["sdk"], info["build"]
            if row is None:
                verify_plugins([(s["repository"], s["ref"], s["commit"]) for s in info["sources"]
                                if not s["name"].startswith("feed-")])
                row = sdk, build, info["sources"]
            elif row != (sdk, build, info["sources"]):
                raise ValueError(f"SDK, configuration or sources differ within {folder.name}")
            if (info["repository"]["url"] != project_url() or info["github"]["run_attempt"] != str(built)
                    or (sdk["version"], build["package_arch_name"]) != (version, arch)
                    or build["package_selected_arch"] != choices[1]
                    or build["package_selection"] != normalize_selection(choices[2])
                    or not re.fullmatch("[0-9a-f]{64}", sdk["sha256"])):
                raise ValueError(f"SDK archive provenance mismatch: {path}")
            paths[path.name] = path
            entries[path.name] = {
                "size": path.stat().st_size, "sha256": sha256(path), "sdk": version,
                "target": sdk["target"] + "/" + sdk["subtarget"], "sdk_sha256": sdk["sha256"],
                "run_id": run, "run_attempt": str(built), "commit": commit,
                "architectures": info["group"]["architectures"], "packages": info["group"]["files"],
            }
    if not entries or set(entries) != expected:
        raise ValueError(f"Incomplete SDK batch. Missing: {sorted(expected - entries.keys())}")
    tag = packages_tag(*choices)
    index = {"schema_version": 2, "tag": tag, "selection": choices, "repository": project_url(),
             "run_id": run, "publish_attempt": attempt, "commit": commit, "files": entries, "missing": []}
    output = root / "verified"
    output.mkdir()
    for name, path in paths.items():
        (output / name).hardlink_to(path)
    (output / "Packages.index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    publish(api, output, tag, package_notes(index), entries)


def main(mode, directory):
    {"firmware": publish_firmware, "packages": publish_packages}[mode](GitHub(), Path(directory))


if __name__ == "__main__":
    main(*sys.argv[1:])
