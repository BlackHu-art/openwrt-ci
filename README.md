# OpenWrt 云编译 · 固件与软件包

每周为京东云、IPQ60XX、IPQ807X 和 x86-64 构建 ImmortalWrt 或 LibWrt 固件。只需安装插件时，可直接下载单独编译的 OpenWrt 软件包。

[全部发布](https://github.com/BlackHu-art/openwrt-ci/releases) · [独立软件包](https://github.com/BlackHu-art/openwrt-ci/releases/tag/Packages) · [构建记录](https://github.com/BlackHu-art/openwrt-ci/actions) · [定制与排错](docs/README.md) · [反馈问题](https://github.com/BlackHu-art/openwrt-ci/issues)

## 选择固件

先确认设备铭牌上的完整型号和硬件版本，再到对应发布页查找文件。**同一发布页可能保留旧文件。** 先看对应版本的 `*.sha256sums` 校验清单，只下载清单中的文件。页面提示正在更新时，请等提示消失再下载。

| 设备和版本 | 系统与内核系列 | 下载时查找 |
|---|---|---|
| [京东云普通版](https://github.com/BlackHu-art/openwrt-ci/releases/tag/JDCloud) | ImmortalWrt 25.12 · 6.18 | `qualcommax`，RE-CS-02 或 RE-SS-01 |
| [京东云 NoWiFi 版](https://github.com/BlackHu-art/openwrt-ci/releases/tag/JDCloud) | ImmortalWrt 25.12 · 6.18 | `nowifi`，RE-CS-02、RE-SS-01 或 RE-CS-07 |
| [IPQ60XX](https://github.com/BlackHu-art/openwrt-ci/releases/tag/IPQ60XX) | LibWrt 25.12-nss · 6.12 | `ipq60xx-` 后接完整机型标识 |
| [IPQ807X](https://github.com/BlackHu-art/openwrt-ci/releases/tag/IPQ807X) | LibWrt 25.12-nss · 6.12 | `ipq807x-` 后接完整机型标识 |
| [x86-64](https://github.com/BlackHu-art/openwrt-ci/releases/tag/x86-64) | ImmortalWrt 25.12 · 6.12 | 按引导方式、文件系统和磁盘格式选择 |

京东云普通版和 NoWiFi 版默认使用 6.18 内核。另有两项可手动勾选的 6.12 版本，发布到独立的 `JDCloud-6.12` 标签。Mango-DVK 受容量限制，单独精简了 FRP、Samba 和 PassWall 相关服务。

例如京东云 RE-CS-02 的两个版本在同一个页面。普通版文件名含 `qualcommax-ipq60xx-jdcloud_re-cs-02`，NoWiFi 版含 `nowifi-ipq60xx-jdcloud_re-cs-02`。IPQ60XX 页面也可能出现相同机型，使用的是另一套固件。

- `sysupgrade` 用于兼容系统的升级。首次安装前请按该机型说明确认镜像类型和步骤，不能仅凭 `factory` 字样判断。请先备份。
- 默认管理地址为 `10.0.0.1`，管理用户为 `root`。首次登录按镜像提示设置自己的密码。
- 新版构建会提供 `*.index.json`，列出本组文件、大小和源码版本。`.config` 和 `.manifest` 分别是配置和软件清单。[如何校验下载](docs/README.md#核对下载文件)

## 选择软件包

在 [Packages](https://github.com/BlackHu-art/openwrt-ci/releases/tag/Packages) 按 `版本-软件包-架构.zip` 选取，例如 `24.10-nginx-aarch64.zip`。

1. 核对系统版本、包管理器和实际包架构。`main` 和 `25.12` 提供 APK，`24.10` 和 `23.05` 提供 IPK。`aarch64` 是分组名称，具体目标见 [对应表](docs/README.md#软件包目标)。
2. 解压后检查 `BUILDINFO.json` 的版本、目标、运行编号与状态。在有 GNU 校验工具的电脑上进入解压目录，运行 `sha256sum -c SHA256SUMS`。
3. 按需要选择文件并核对依赖。**nginx-full 和 nginx-ssl 二选一**。不要把整个目录中的安装包一次全选。主题的 `all.zip` 表示该组跨架构共用，仍需匹配系统版本。

## 自己编译

在自己的仓库启用 Actions，进入对应工作流点 **Run workflow**。本项目默认分支为 `master`。软件包选项里的 `main` 指 OpenWrt 主线。

- **单组固件**　选择[对应工作流](docs/README.md#定制固件)。x86-64 可勾选 `disk_only`，跳过 ISO 和虚拟磁盘，单独发布到 `x86-64-disk`。
- **全部固件**　在 [Trigger-All-Workflows](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/Trigger-All-Workflows.yml) 保留默认五组，不勾选额外的京东云 6.12，取消 `Build-Packages`，保留 x86-64 全格式。
- **只编译 nginx**　在 [Build-Packages](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/Build-Packages.yml) 选择 `main / ALL / nginx`，同时生成两种架构。
- **全部软件包**　在同一工作流选择 `ALL / ALL / ALL`。手动默认只选了 `25.12` 系列。

计划任务设在北京时间每周六 02:00，实际启动和完成时间以 [Actions](https://github.com/BlackHu-art/openwrt-ci/actions) 为准。定时任务同时包含固件和独立软件包。

## 反馈与来源

遇到问题，请在[本仓库 Issues](https://github.com/BlackHu-art/openwrt-ci/issues) 提供机型、硬件版本、完整文件名、运行链接和第一条报错，隐去密码等私密信息。源码分支、测试、下载重试机制与历史变更见[维护说明](docs/README.md)。

[相关项目 openwrt_release](https://github.com/BlackHu-art/openwrt_release) · [云编译参考](https://github.com/haiibo/OpenWrt) · [上游项目](https://github.com/laipeng668/openwrt-ci-roc) · [项目许可文件](LICENSE)

<details>
<summary>管理界面示例（2026 年 6 月，京东云 RE-CS-02，旧版本）</summary>

![京东云 RE-CS-02 管理界面示例](Homepage.png)

</details>

## 使用提示

- 本人不对任何人因使用本固件所遭受的任何理论或实际的损失承担责任！
- 本固件禁止用于任何商业用途，请务必严格遵守国家互联网使用相关法律规定！
