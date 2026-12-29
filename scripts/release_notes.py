"""Render only the contents of a single independently verified release."""

from .customize import project_url
from .release_tags import SDK_FULL

JD = {
    "Arthur.Athena": "普通版 · `qualcommax` · RE-CS-02、RE-SS-01",
    "Arthur.Athena.Taiyi.NoWiFi": "NoWiFi 版 · `nowifi` · RE-CS-02、RE-SS-01、RE-CS-07",
}


def download(tag, name, label):
    return f"[{label}]({project_url()}/releases/download/{tag}/{name})"


def provenance(info):
    run, commit = info["run_id"], info["commit"]
    return (f"[构建 {run}]({project_url()}/actions/runs/{run}) · "
            f"[项目提交 {commit[:12]}]({project_url()}/commit/{commit})")


def firmware_notes(info):
    tag, group, prefix = info["tag"], info["group"], info["prefix"]
    distro = "LibWrt" if group.startswith("IPQ") else "ImmortalWrt"
    title = f"{distro} · {group} · {info['kernel']} · {info['created_at'][:10]}"
    source = info["source"]
    src = source["repository"].removesuffix(".git")
    lines = [
        "### " + JD.get(prefix, group),
        f"Linux {info['kernel']} · `{info['target']}` · 管理地址 `{info['lan_ip']}`",
        " · ".join(download(tag, f"{prefix}.{ext}", label) for ext, label in (
            ("index.json", "本组文件索引"), ("sha256sums", "校验清单"), ("manifest", "软件清单"),
            ("config", "最终配置"), ("third-party-sources.txt", "第三方源码"))),
        f"{provenance(info)} · [上游 {source['branch']} · {source['commit'][:8]}]({src}/commit/{source['commit']})",
    ]
    if group == "IPQ60XX":
        lines.append("Mango-DVK 受分区容量限制，未内置 FRP、Samba 和 PassWall 相关组件。")
    elif group == "x86-64-disk":
        lines.append(f"本页只提供常用磁盘镜像。ISO 和虚拟磁盘见[全格式版]({project_url()}/releases?q=fw-x86-64-k)。")
    if info["luci"]:
        lines.extend(["<details><summary>管理页面插件（个别机型有差异）</summary>",
                      " ".join(f"`{name}`" for name in info["luci"]), "</details>"])
    return title, "\n\n".join(lines)


def package_notes(index):
    tag = index["tag"]
    scope = "全量" if tag.startswith(SDK_FULL + "-") else " / ".join(index["selection"])
    lines = [
        f"本次范围为 {scope}，共 {len(index['files'])} 个 ZIP。仅包含本次构建通过校验的完整批次。",
        "",
        provenance(index) + " · " + download(tag, "Packages.index.json", "文件清单与 SHA-256"),
        "",
        "请先核对 OpenWrt 系列、设备架构和软件源依赖。解压后检查 `BUILDINFO.json` 和 `SHA256SUMS`。",
        "**nginx-full 和 nginx-ssl 只选一个。** 不要批量安装整个目录。",
        "",
        "| ZIP | SDK 目标 | 构建产物架构 |",
        "|---|---|---|",
    ]
    for name, info in sorted(index["files"].items()):
        arch = "、".join(f"`{a}`" for a in info["architectures"])
        lines.append(f"| {download(tag, name, name)} | `{info['target']}` | {arch} |")
    return f"OpenWrt Packages · {scope} · {tag.split('-')[-4]}", "\n".join(lines)
