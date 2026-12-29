"""Look up complete public releases by group, never by repository-wide 'latest'."""

import argparse
import datetime
import gzip
import http.client
import json
import os
import re
import ssl
import sys
from pathlib import Path
from urllib.request import Request, urlopen

from .build_matrix import expected_archives
from .customize import project_url
from .release_tags import GROUPS, SDK_FULL, inventory_digest

CHOICES = (*GROUPS, "Packages")
TAG = re.compile(
    rf"(?:fw-(?P<group>{'|'.join(map(re.escape, GROUPS))})-k(?P<series>[0-9]+\.[0-9]+)\.[0-9]+|{re.escape(SDK_FULL)})"
    r"-(?P<date>[0-9]{8})-r(?P<run>[1-9][0-9]*)-a(?P<attempt>[1-9][0-9]*)-(?P<sha>[0-9a-f]{12})"
)


def pages(path):
    repo = project_url().removeprefix("https://github.com/")
    context = ssl.create_default_context()
    # Python.org builds on macOS may ship without their own trust store.
    if (sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]
            and not {"SSL_CERT_FILE", "SSL_CERT_DIR"}.intersection(os.environ)
            and Path("/etc/ssl/cert.pem").is_file()):
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    page = 1
    while True:
        url = f"https://api.github.com/repos/{repo}/releases{path}?per_page=100&page={page}"
        req = Request(url, headers={"User-Agent": "openwrt-ci", "Accept": "application/vnd.github+json",
                                    "Accept-Encoding": "gzip"})
        with urlopen(req, timeout=30, context=context) as response:
            data = response.read()
            batch = json.loads(gzip.decompress(data) if response.headers.get("Content-Encoding") == "gzip" else data)
        if not isinstance(batch, list) or any(not isinstance(item, dict) for item in batch):
            raise ValueError(f"GitHub 返回的列表无效 {url}")
        yield from batch
        if len(batch) < 100:
            return
        page += 1


def identity(release):
    if release.get("draft") is not False or release.get("prerelease") is not False or not release.get("published_at"):
        return
    match = TAG.fullmatch(release.get("tag_name") or "")
    sha = release.get("target_commitish") or ""
    if not match or not re.fullmatch(r"[0-9a-f]{40}", sha) or not sha.startswith(match["sha"]):
        return
    group = match["group"] or "Packages"
    if group != "Packages" and match["series"] != GROUPS[group][1]:
        return
    try:
        datetime.datetime.strptime(match["date"], "%Y%m%d")
        return group, (int(match["run"]), int(match["attempt"]))
    except ValueError:
        return


def complete(release, group):
    markers = re.findall(r"<!-- inventory-sha256:([0-9a-f]{64}) -->", release.get("body") or "")
    if len(markers) != 1:
        return False
    assets = release.get("assets") or []
    if len(assets) >= 100:
        assets = pages(f"/{release['id']}/assets")
    files = {}
    for asset in assets:
        name, size, digest = asset.get("name"), asset.get("size"), asset.get("digest") or ""
        if (not name or name in files or type(size) is not int or size <= 0
                or asset.get("state") != "uploaded" or not re.fullmatch("sha256:[0-9a-f]{64}", digest)):
            return False
        files[name] = {"size": size, "sha256": digest.removeprefix("sha256:")}
    if inventory_digest(files) != markers[0]:
        return False
    if group == "Packages":
        return set(files) == expected_archives("ALL", "ALL", "ALL") | {"Packages.index.json"}
    prefix = GROUPS[group][0]
    required = {"index.json", "sha256sums", "config", "manifest", "config.buildinfo", "Packages.tar.gz",
                "third-party-sources.txt"}
    if not all(f"{prefix}.{ext}" in files for ext in required):
        return False
    if group.startswith("x86-64"):
        has_disk = any(re.search(r"-combined(-efi)?\.img(\.gz)?$", name) for name in files)
        return has_disk and any(name.endswith((".iso", ".iso.gz")) for name in files) == (group == "x86-64")
    return any(name.endswith("-sysupgrade.bin") for name in files)


def find(groups):
    # Release creation time and API ordering do not determine which run is newest.
    winners = {}
    for release in pages(""):
        key = identity(release)
        if not key:
            continue
        group, rank = key
        if group not in groups or (group in winners and rank <= winners[group][0]):
            continue
        if complete(release, group):
            winners[group] = (rank, f"{project_url()}/releases/tag/{release['tag_name']}")
    return {group: value[1] for group, value in winners.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="按构建运行编号和尝试次数查询各组最新的完整正式发布")
    parser.add_argument("group", nargs="?", choices=CHOICES)
    group = parser.parse_args(argv).group
    try:
        found = find([group] if group else CHOICES)
    except (OSError, http.client.HTTPException, ValueError, EOFError) as exc:
        print(f"无法完整查询 GitHub 发布记录，{exc}", file=sys.stderr)
        return 2
    if group:
        if group not in found:
            print(f"{group} 暂无符合新规则的完整正式版", file=sys.stderr)
            return 1
        print(found[group])
    else:
        for name in CHOICES:
            print(name, found.get(name, "暂无符合新规则的完整正式版"), sep="\t")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
