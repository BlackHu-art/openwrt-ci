"""Plan OpenWrt SDK builds, then package only complete groups."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

# A group can depend on several targets, and the same target can serve two groups.
# Translations are the only optional members of a selected LuCI group.
PROGRAM_TARGETS = {
    "frpc": "feeds/packages/frp",
    "frps": "feeds/packages/frp",
    "nginx": "feeds/packages/nginx",
    "openlist2": "openlist2/openlist2",
    "lucky": "lucky/lucky",
    "gecoosac": "luci-app-gecoosac/gecoosac",
}
THEMES = ("luci-theme-argon", "luci-theme-aurora")
APP_GROUPS = {
    "luci-app-frpc": "feeds/luci/luci-app-frpc",
    "luci-app-frps": "feeds/luci/luci-app-frps",
    "luci-app-openlist2": "openlist2/luci-app-openlist2",
    "luci-app-lucky": "lucky/luci-app-lucky",
    "luci-app-gecoosac": "luci-app-gecoosac/luci-app-gecoosac",
}
GROUPS = ("nginx", *APP_GROUPS, *THEMES)
NGINX = ("nginx-full", "nginx-ssl", "nginx")


def normalize_selection(selection):
    aliases = {"": "all", "全部": "all", "nginx-ssl": "nginx", "nginx-full": "nginx",
               "openlist": "luci-app-openlist2", "luci-app-openlist": "luci-app-openlist2"}
    aliases.update({name.removeprefix("luci-app-"): name for name in APP_GROUPS})
    canonical = aliases.get(selection.lower(), selection.lower())
    if canonical not in ("all", "frp", *GROUPS):
        raise ValueError(f"Unsupported package selection: {selection}")
    return canonical


def components(group, nginx):
    if group == "nginx":
        return list(nginx), [], [PROGRAM_TARGETS["nginx"]]
    if group in THEMES:
        config = group.replace("theme-", "app-") + "-config"
        required = targets = [group, config]
    else:
        program = group.removeprefix("luci-app-")
        required = [program, group]
        targets = [PROGRAM_TARGETS[program], APP_GROUPS[group]]
    app = required[-1].removeprefix("luci-app-")
    translations = [f"luci-i18n-{app}-zh-{lang}" for lang in ("cn", "tw")]
    return required, translations, targets


def enabled(path):
    return set(re.findall(r"^CONFIG_PACKAGE_([^=\s]+)=[my]$", path.read_text(), re.MULTILINE))


def plan(selection, arch, selected_arch, requested, actual):
    """Keep the original request even when make defconfig drops a missing package."""
    groups = {}
    targets = {}
    for group in GROUPS:
        if group in THEMES and selected_arch == "ALL" and arch != "x86-64":
            continue
        if selection == "frp" and group not in ("luci-app-frpc", "luci-app-frps"):
            continue
        if selection not in ("all", "frp", group):
            continue
        variants = [n for n in NGINX if n in requested or n in actual]
        if "nginx" in variants and len(variants) > 1:
            variants.remove("nginx")  # A virtual alias for the concrete variants.
        required, optional, paths = components(group, variants or ["nginx-full"])
        if selection == "all" and requested.isdisjoint(required):
            continue
        compile_targets = [f"package/{path}/compile" for path in paths]
        groups[group] = {"required": required, "optional": optional, "targets": compile_targets}
        for target, package in zip(compile_targets, required):
            if package in actual or (group == "nginx" and set(variants) & actual):
                targets[target] = None
    return groups, list(targets)


def matches(filename, package):
    # A dash is also part of package names. nginx-ssl-util is not nginx-ssl.
    return re.match(re.escape(package) + r"(?:_|-(?:[0-9]|git|v[0-9]))", filename)


def release_name(path, version, arch):
    name = path.stem.replace("~", "-")
    if path.suffix == ".ipk":
        # IPKs use package_version_arch, and the arch may itself contain underscores.
        package, release, original_arch = name.split("_", 2)
        return f"{version}-{package}_{release}_{arch}.ipk", original_arch
    return f"{version}-{name}-{arch}.apk", path.parent.parent.name


def digest(data):
    return hashlib.sha256(data).hexdigest()


def collect_files(package_dir, groups):
    by_package = {}
    for group in groups.values():
        for package in group["required"] + group["optional"]:
            by_package[package] = []
    for path in sorted(package_dir.rglob("*")):
        if path.suffix not in (".apk", ".ipk") or not path.is_file() or path.is_symlink():
            continue
        for package, files in by_package.items():
            if matches(path.name, package):
                files.append(path)
                break
    return by_package


def write_archive(output, info, group, spec, members):
    version = info["sdk"]["version"]
    arch = "all" if group in THEMES else info["build"]["package_arch_name"]
    files, payloads = [], {}
    for package, path in members:
        name, original_arch = release_name(path, version, arch)
        if name in payloads:
            raise ValueError(f"duplicate release filename: {name}")
        payloads[name] = path.read_bytes()
        files.append({"package": package, "filename": name, "original": path.name,
                      "architecture": original_arch})
    metadata = {**info, "status": "success", "group": {
        "name": group, "required": spec["required"], "targets": spec["targets"],
        "architectures": sorted({f["architecture"] for f in files}), "files": files,
    }}
    payloads["BUILDINFO.json"] = (json.dumps(metadata, indent=2, ensure_ascii=False) + "\n").encode()
    payloads["SHA256SUMS"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(payloads.items())
    ).encode()
    path = output / f"{version}-{group}-{arch}.zip"
    tmp = path.with_suffix(".part")
    try:
        with ZipFile(tmp, "w", compression=ZIP_DEFLATED) as z:
            for name, data in payloads.items():
                z.writestr(name, data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path.name


def successful_targets(results):
    return {r["target"] for r in results if r["status"] == "success" and not r["exit_code"]}


def pack(groups, bin_dir, info, output, report_path):
    results = info["build"]["compile_results"]
    successful = successful_targets(results)
    packages = collect_files(bin_dir, groups)
    problems, published = {}, []
    for name, spec in groups.items():
        errors = [f"failed or missing target {t}" for t in spec["targets"] if t not in successful]
        members = []
        for package in spec["required"] + spec["optional"]:
            paths = packages[package]
            if not paths and package in spec["required"]:
                errors.append(f"missing {package}")
            elif len(paths) > 1 or (paths and not paths[0].stat().st_size):
                errors.append(f"duplicate or empty {package}")
            elif paths:
                members.append((package, paths[0]))
        if len({path.suffix for _, path in members}) > 1:
            errors.append("mixed APK and IPK")
        if errors:
            problems[name] = errors
            print(f"::error::{name}: {', '.join(errors)}", file=sys.stderr)
        else:
            published.append(write_archive(output, info, name, spec, members))
    report = {"published": published, "rejected": problems, "compile_results": results}
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            print("### SDK 编译与打包\n\n| 目标 | 秒 | 并行返回码 | 最终返回码 |\n|---|---:|---:|---:|", file=summary)
            for r in results:
                print(f'| `{r["target"]}` | {r["elapsed_seconds"]} | {r["parallel_exit_code"]} | {r["exit_code"]} |', file=summary)
            print("\n可发布分组", "、".join(published) or "无", file=summary)
            for name, errors in problems.items():
                print(f"\n未打包 `{name}` · {', '.join(errors)}", file=summary)
    return bool(published) and not problems


def main(cmd, *args):
    if cmd == "normalize":
        print(normalize_selection(args[0]))
    elif cmd == "plan":
        selection, arch, selected_arch, requested, actual, output = args
        groups, targets = plan(selection, arch, selected_arch, enabled(Path(requested)), enabled(Path(actual)))
        Path(output).write_text(json.dumps(groups))
        if not groups or not targets:
            raise SystemExit(f"No enabled compile targets for {selection}")
        print(*targets, sep="\n")
    elif cmd == "pack":
        plan_path, bin_dir, info, output, report = map(Path, args)
        if not pack(json.loads(plan_path.read_text()), bin_dir,
                    json.loads(info.read_text()), output, report):
            raise SystemExit(1)
    else:
        raise SystemExit(f"Unsupported command: {cmd}")


if __name__ == "__main__":
    main(*sys.argv[1:])
