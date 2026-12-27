"""Verify a batch, stage all changed files, then switch stable release names."""

import json
import os
import re
import sys
import time
from pathlib import Path
from zipfile import BadZipFile

from .build_matrix import expected_archives
from .firmware import sha256, verify_index
from .github_release import NETWORK, GitHub, GitHubError
from .package_release import verify_archive
from .release_notes import firmware_notes, package_notes

NOTICE = "> **正在更新，请暂缓下载。** 完成后本提示会消失。请忽略 pending- 和 backup- 开头的临时附件。\n\n"


def list_assets(api, release):
    assets = {}
    for asset in api.assets(release):
        key = asset["name"].casefold()
        if key in assets:
            raise ValueError(f"Ambiguous remote filename: {key}")
        assets[key] = asset
    return assets


def matches(asset, name, item):
    return bool(asset and asset["name"] == name and asset["state"] == "uploaded"
                and asset["size"] == item["size"] and asset["digest"] == "sha256:" + item["sha256"])


def stage(api, release, path, pending, expected, staged):
    start = time.monotonic()
    for attempt in range(1, 5):
        try:
            asset = api.upload(release, path, pending)
        except (GitHubError, *NETWORK) as exc:
            if isinstance(exc, GitHubError) and not exc.transient and exc.status != 422:
                raise
            delay = max(2 ** attempt, getattr(exc, "delay", 0))
            print(f"::warning::{path.name} upload {attempt}: {exc}. Recheck in {delay}s", flush=True)
            time.sleep(delay)
            asset = list_assets(api, release).get(pending.casefold())
            if asset and asset["state"] == "starter":
                api.delete(asset["id"])
                asset = None
            if not asset:
                if attempt == 4:
                    raise
                continue
        staged[path.name] = asset
        if not matches(asset, pending, expected):
            raise ValueError(f"Staged asset verification failed: {path.name}")
        seconds = time.monotonic() - start
        print(f"{path.name}: {expected['size']} bytes, {seconds:.1f}s, retries={attempt - 1}", flush=True)
        return attempt - 1


def cleanup(api, assets):
    for asset in assets:
        try:
            api.delete(asset["id"])
        except (GitHubError, *NETWORK, ValueError) as exc:
            print(f"::warning::Unable to remove temporary asset {asset['id']}: {exc}")


def order(name):
    # Publish the inventory and checksums after all payloads.
    return (2 if name.endswith(".sha256sums") else 1 if name.endswith(".index.json") else 0, name)


def local_inventory(root, verified, include):
    files = {}
    for path in root.iterdir():
        if include is not None and path.name not in include:
            continue
        if (not re.fullmatch(r"[A-Za-z0-9][\w.-]*", path.name) or path.is_symlink()
                or not path.is_file() or not path.stat().st_size):
            raise ValueError(f"Unexpected or empty upload: {path.name}")
        files[path.name] = verified.get(path.name) or {"size": path.stat().st_size, "sha256": sha256(path)}
    if not files or len({k.casefold() for k in files}) != len(files) or verified.keys() - files.keys():
        raise ValueError("Missing files or case-insensitive filename collision")
    return files


def publish(api, tag, root, render, verified=None, include=None):
    files = local_inventory(root, verified or {}, include)
    release = api.release(tag)
    rid = release["id"]
    previous = release["body"] or ""
    title, body = render(previous.removeprefix(NOTICE))
    old = list_assets(api, rid)
    changed = [name for name in sorted(files, key=order) if not matches(old.get(name.casefold()), name, files[name])]
    if not changed:
        if (release["name"], previous) != (title, body):
            api.edit(rid, title, body)
        print("All release assets already verified.")
        return

    run = f"{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    staged, backups, undo = {}, [], []
    retries = 0
    for name in changed:
        if any(f"{kind}-{run}-{name}".casefold() in old for kind in ("pending", "backup")):
            raise ValueError(f"Unresolved temporary asset for {name}")
    try:
        api.edit(rid, release["name"], NOTICE + previous.removeprefix(NOTICE))
        for name in changed:
            retries += stage(api, rid, root / name, f"pending-{run}-{name}", files[name], staged)
        ready = list_assets(api, rid)
        for name, asset in staged.items():
            uploaded = ready.get(asset["name"].casefold())
            if not matches(uploaded, asset["name"], files[name]) or uploaded["id"] != asset["id"]:
                raise ValueError(f"Upload missing before promotion: {name}")
            before, now = old.get(name.casefold()), ready.get(name.casefold())
            if (before or {}).get("id") != (now or {}).get("id"):
                raise ValueError(f"Stable asset changed during upload: {name}")

        for name, asset in staged.items():
            original = old.get(name.casefold())
            if original:
                undo.append(original)
                backups.append(api.rename(original["id"], f"backup-{run}-{original['name']}"))
            undo.append(asset)
            api.rename(asset["id"], name)

        final = list_assets(api, rid)
        for name, item in files.items():
            if not matches(final.get(name.casefold()), name, item):
                raise ValueError(f"Final release verification failed: {name}")
        api.edit(rid, title, body)
    except BaseException:
        # Record the old name *before* each PATCH since a response can be lost.
        restored = True
        for asset in reversed(undo):
            try:
                api.rename(asset["id"], asset["name"])
            except (GitHubError, *NETWORK, ValueError) as exc:
                restored = False
                print(f"::error::Restore asset {asset['id']} to {asset['name']} manually: {exc}")
        if restored:
            cleanup(api, staged.values())
            api.edit(rid, release["name"], previous)
        raise
    cleanup(api, backups)
    result = f"已核对 {tag} 的 {len(files)} 个文件，上传 {len(changed)} 个，重试 {retries} 次。"
    print(result)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            print(result, file=out)


def publish_packages(api, root):
    expected = expected_archives(os.environ["SELECTED_SDK_VERSION"], os.environ["SELECTED_ARCH"],
                                 os.environ["SELECTED_PACKAGE"])
    entries, rejected = {}, []
    for path in sorted(root.glob("*.zip")):
        try:
            if path.name not in expected or path.is_symlink():
                raise ValueError("Unexpected ZIP for the selected matrix")
            info = verify_archive(path)
        except (BadZipFile, ValueError, KeyError, TypeError, OSError) as exc:
            print(f"::error::Rejected {path.name}: {exc}")
            rejected.append(path.name)
            continue
        sdk = info["sdk"]
        entries[path.name] = {
            "size": path.stat().st_size, "sha256": sha256(path), "sdk": sdk["version"],
            "target": sdk["target"] + "/" + sdk["subtarget"], "sdk_sha256": sdk.get("sha256"),
            "run_id": info["github"]["run_id"], "run_attempt": info["github"]["run_attempt"],
            "commit": info["repository"]["commit"], "architectures": info["group"]["architectures"],
            "packages": info["group"]["files"],
        }
    missing = sorted(expected - entries.keys())
    if entries:
        index = root / "Packages.index.json"
        index.write_text(json.dumps({"schema_version": 1, "files": entries, "missing": missing},
                                    indent=2, ensure_ascii=False) + "\n")
        publish(api, "Packages", root, lambda old: package_notes(entries, old), entries,
                include=set(entries) | {index.name})
    if rejected or missing or not entries:
        raise SystemExit("Incomplete SDK batch. Check the job reports. Missing: " + ", ".join(missing))


def main(mode, directory):
    api = GitHub()
    root = Path(directory)
    if mode == "firmware":
        tag = os.environ["FIRMWARE_TAG"]
        info = verify_index(root, os.environ["ARTIFACT_PREFIX"], tag)
        publish(api, tag, root, lambda old: firmware_notes(info, old), info["files"])
    elif mode == "packages":
        publish_packages(api, root)
    else:
        raise ValueError(f"Unknown release mode {mode}")


if __name__ == "__main__":
    main(*sys.argv[1:])
