# OpenWrt 云编译 · 固件与软件包

每周为京东云、IPQ60XX、IPQ807X 和 x86-64 构建 ImmortalWrt 或 LibWrt 固件。只需安装插件时，可直接下载单独编译的 OpenWrt 软件包。

[全部发布](https://github.com/BlackHu-art/openwrt-ci/releases) · [全量软件包](https://github.com/BlackHu-art/openwrt-ci/releases?q=sdk-full-) · [按需软件包](https://github.com/BlackHu-art/openwrt-ci/releases?q=sdk-part-) · [构建记录](https://github.com/BlackHu-art/openwrt-ci/actions) · [定制与排错](docs/README.md) · [反馈问题](https://github.com/BlackHu-art/openwrt-ci/issues)

**每次发布都有独立标签和下载页。** 下表链接按设备和版本筛选发布记录，请核对标签中的组名、内核和日期。保存某一版时，请收藏该版的发布页。原有固定标签和附件保留供历史下载，不再更新。

要准确查询每组最新正式版，可在项目根目录运行 `python3 -m scripts.latest`。只查全量软件包用 `python3 -m scripts.latest Packages`。[查询指定组或同一批次](docs/README.md#查找发布版本)

## 选择固件

先确认设备铭牌上的完整型号和硬件版本。下载镜像和同一发布页的 `*.sha256sums`，校验通过后再使用。

| 设备和版本 | 系统与内核系列 | 下载时查找 |
|---|---|---|
| [京东云普通版](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-JDCloud-6.18-k) | ImmortalWrt 25.12 · 6.18 | `qualcommax`，RE-CS-02 或 RE-SS-01 |
| [京东云 NoWiFi 版](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-JDCloud-NoWiFi-6.18-k) | ImmortalWrt 25.12 · 6.18 | `nowifi`，RE-CS-02、RE-SS-01 或 RE-CS-07 |
| [京东云普通版 6.12](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-JDCloud-6.12-k) | ImmortalWrt 25.12 · 6.12 | `qualcommax`，RE-CS-02 或 RE-SS-01 |
| [京东云 NoWiFi 版 6.12](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-JDCloud-NoWiFi-6.12-k) | ImmortalWrt 25.12 · 6.12 | `nowifi`，RE-CS-02、RE-SS-01 或 RE-CS-07 |
| [IPQ60XX](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-IPQ60XX-k) | LibWrt 25.12-nss · 6.12 | `ipq60xx-` 后接完整机型标识 |
| [IPQ807X](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-IPQ807X-k) | LibWrt 25.12-nss · 6.12 | `ipq807x-` 后接完整机型标识 |
| [x86-64 全格式](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-x86-64-k) | ImmortalWrt 25.12 · 6.12 | 按引导方式、文件系统和磁盘格式选择 |

京东云默认使用 6.18 内核，6.12 需手动勾选。**两种内核可能使用相同文件名**，请分目录保存。普通版文件名含 `qualcommax-ipq60xx-jdcloud_re-cs-02`，NoWiFi 版含 `nowifi-ipq60xx-jdcloud_re-cs-02`，这里以 RE-CS-02 为例。

IPQ60XX 页面也可能出现相同机型，使用的是 LibWrt 固件。Mango-DVK 受容量限制，精简了 FRP、Samba 和 PassWall 相关服务。

- `sysupgrade` 用于兼容系统的升级。首次安装前请按该机型说明确认镜像类型和步骤，不能仅凭 `factory` 字样判断。请先备份。
- 默认管理地址为 `10.0.0.1`，管理用户为 `root`。首次登录按镜像提示设置自己的密码。
- 新版构建会提供 `*.index.json`，列出本组文件、大小和源码版本。`.config` 和 `.manifest` 分别是配置和软件清单。[如何校验下载](docs/README.md#核对下载文件)

## 选择软件包

打开[全量软件包](https://github.com/BlackHu-art/openwrt-ci/releases?q=sdk-full-)，按 `版本-软件包-架构.zip` 选取，例如 `24.10-nginx-aarch64.zip`。全量覆盖四个版本的 `x86-64` 和 `aarch64`，共 8 个编译组合。[按需软件包](https://github.com/BlackHu-art/openwrt-ci/releases?q=sdk-part-)只含本次所选范围，单独发布。

1. 核对系统版本、包管理器和实际包架构。`main` 和 `25.12` 提供 APK，`24.10` 和 `23.05` 提供 IPK。`aarch64` 是分组名称，具体目标见 [对应表](docs/README.md#软件包目标)。
2. 解压后检查 `BUILDINFO.json` 的版本、目标、运行编号与状态。在有 GNU 校验工具的电脑上进入解压目录，运行 `sha256sum -c SHA256SUMS`。
3. 按需要选择文件并核对依赖。**nginx-full 和 nginx-ssl 二选一**。不要把整个目录中的安装包一次全选。主题的 `all.zip` 表示该组跨架构共用，仍需匹配系统版本。

## 自己编译

在自己的仓库启用 Actions，进入对应工作流点 **Run workflow**。本项目默认分支为 `master`。软件包选项里的 `main` 指 OpenWrt 主线。

- **单组固件**　选择[对应工作流](docs/README.md#定制固件)。x86-64 可勾选 `disk_only`，跳过 ISO 和虚拟磁盘，单独发布[磁盘精简版](https://github.com/BlackHu-art/openwrt-ci/releases?q=fw-x86-64-disk-k)。
- **全部七组固件和软件包**　在 [Trigger-All-Workflows](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/Trigger-All-Workflows.yml) 保留默认五组和 `Build-Packages`，再勾选京东云 6.12 普通版及 NoWiFi 版。保持 `x86_disk_only` 关闭。只要固件时取消 `Build-Packages`。
- **只编译 nginx**　在 [Build-Packages](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/Build-Packages.yml) 选择 `main / ALL / nginx`，同时生成两种架构。
- **全部软件包**　在同一工作流选择 `ALL / ALL / ALL`。手动默认只选了 `25.12` 系列。

计划任务设在北京时间每周六 02:00，实际启动和完成时间以 [Actions](https://github.com/BlackHu-art/openwrt-ci/actions) 为准。定时任务包含默认五组固件和全量软件包。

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
