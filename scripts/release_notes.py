"""Render the download page without losing variants from other workflow runs."""

import re

from .customize import project_url

JD = {
    "Arthur.Athena": "普通版 · `qualcommax` · RE-CS-02、RE-SS-01",
    "Arthur.Athena.Taiyi.NoWiFi": "NoWiFi 版 · `nowifi` · RE-CS-02、RE-SS-01、RE-CS-07",
}


def download(tag, name, label):
    return f"[{label}]({project_url()}/releases/download/{tag}/{name})"


def run_link(run):
    return f"[构建 {run}]({project_url()}/actions/runs/{run})"


def firmware_section(info, prefix, previous):
    tag = info["tag"]
    start, end = f"<!-- firmware:{prefix} -->", "<!-- /firmware -->"
    if prefix != info["prefix"] and start in previous:
        section, closed, _ = previous.partition(start)[2].partition(end)
        if closed:
            return start + section + end
    lines = [start, "### " + JD.get(prefix, tag), ""]
    if prefix != info["prefix"]:
        lines += ["本组尚未生成新版索引，请核对旧附件时间及校验清单。",
                  download(tag, prefix + ".sha256sums", "校验清单"), end]
        return "\n".join(lines)

    source = info["source"]
    src = source["repository"].removesuffix(".git")
    lines += [
        f"Linux {info['kernel']} · {info['created_at'][:10]} · `{info['target']}` · 管理地址 `{info['lan_ip']}`",
        "",
        " · ".join(download(tag, f"{prefix}.{ext}", label) for ext, label in (
            ("index.json", "本组文件索引"), ("sha256sums", "校验清单"), ("manifest", "软件清单"),
            ("config", "最终配置"), ("third-party-sources.txt", "第三方源码"))),
        "",
        (f"{run_link(info['run_id'])} · [项目提交]({info['repository']}/commit/{info['commit']}) · "
         f"[上游 {source['branch']} · {source['commit'][:8]}]({src}/commit/{source['commit']})"),
    ]
    if info["luci"]:
        lines += ["", "<details><summary>管理页面插件（个别机型有差异）</summary>", "",
                  " ".join(f"`{name}`" for name in info["luci"]), "", "</details>"]
    lines.append(end)
    return "\n".join(lines)


def firmware_notes(info, previous):
    tag = info["tag"]
    distro = "LibWrt" if tag.startswith("IPQ") else "ImmortalWrt"
    title = f"{distro} · {tag} · {info['kernel']} · {info['created_at'][:10]}"
    sections = ["按具体机型和版本下载，先核对对应校验清单。清单外的历史附件不属于该组当前批次。"]
    if tag.startswith("JDCloud"):
        sections.append("标题显示最近更新的一组。两个版本可能分批构建，日期和内核请分别核对。")
    elif tag == "IPQ60XX":
        sections.append("Mango-DVK 受分区容量限制，未内置 FRP、Samba 和 PassWall 相关组件。")
    elif tag == "x86-64-disk":
        sections.append(f"本页只提供常用磁盘镜像。ISO 和虚拟磁盘见[全格式版]({project_url()}/releases/tag/x86-64)。")
    for prefix in JD if tag.startswith("JDCloud") else [info["prefix"]]:
        sections.append(firmware_section(info, prefix, previous))
    return title, "\n\n".join(sections)


def package_notes(entries, previous):
    # Keep rows from earlier valid groups on targeted or partially successful reruns.
    rows = {}
    for line in previous.splitlines():
        match = re.search(r"<!-- zip:([\w.-]+\.zip) -->$", line)
        if match:
            rows[match[1]] = line
    for name, info in entries.items():
        url = download("Packages", name, name)
        arch = "、".join(f"`{a}`" for a in info["architectures"])
        rows[name] = (f"| {url} | `{info['target']}` | {arch} | {run_link(info['run_id'])} "
                      f"<!-- zip:{name} -->")
    lines = [
        "先核对 OpenWrt 系列、设备架构和软件源依赖，再下载对应 ZIP。解压后检查 `BUILDINFO.json` 和 `SHA256SUMS`。",
        "",
        "**nginx-full 和 nginx-ssl 只选一个。** 不要批量安装整个目录。",
        "",
        download("Packages", "Packages.index.json", "最近一次成功上传的文件与校验值")
        + "。下表保留各组最近一次已核验的结果，其他附件可能来自更早批次。",
        "",
        "架构取自构建时的 IPK 原始文件名或 APK 输出目录。请再核对设备上的包管理器。",
        "",
        "| ZIP | SDK 目标 | 构建产物架构 | 来源 |",
        "|---|---|---|---|",
        *[rows[key] for key in sorted(rows)],
    ]
    return "OpenWrt Packages", "\n".join(lines)
