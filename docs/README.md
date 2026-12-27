# 构建和维护指南

[返回下载页](../README.md) · [全部工作流](https://github.com/BlackHu-art/openwrt-ci/actions) · [配置目录](../configs) · [构建脚本](../scripts) · [发布与恢复](#发布与恢复) · [本地检查](#本地检查)

## 定制固件

在自己的仓库修改设备配置或公共配置，提交后选择已有工作流。工作流使用仓库分支 `master`。定时任务每周运行五组固件和独立软件包，手动触发时可以分别勾选。

| 工作流 | 设备配置 | 固件源码与分支 | 发布资料前缀 |
|---|---|---|---|
| [JDCloud-ImmortalWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-ImmortalWrt.yml) | `JDCloud.config` | [ImmortalWrt](https://github.com/laipeng668/immortalwrt/tree/openwrt-25.12) · openwrt-25.12 | `Arthur.Athena` |
| [JDCloud-NoWiFi-ImmortalWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-NoWiFi-ImmortalWrt.yml) | `JDCloud.NoWiFi.config` | 同上 | `Arthur.Athena.Taiyi.NoWiFi` |
| [IPQ60XX-LibWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/IPQ60XX-LibWrt.yml) | `IPQ60XX.config` | [LibWrt](https://github.com/laipeng668/LibWrt/tree/25.12-nss) · 25.12-nss | `IPQ60XX` |
| [IPQ807X-LibWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/IPQ807X-LibWrt.yml) | `IPQ807X.config` | 同上 | `IPQ807X` |
| [x86-64-ImmortalWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/x86-64-ImmortalWrt.yml) | `x86-64.config` | [ImmortalWrt](https://github.com/immortalwrt/immortalwrt/tree/openwrt-25.12) · openwrt-25.12 | `x86.64` |

京东云的两个默认入口通过附加配置启用 6.18 内核。另可手动选择 [普通版 6.12](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-6.12-ImmortalWrt.yml) 或 [NoWiFi 版 6.12](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-NoWiFi-6.12-ImmortalWrt.yml)，两者共用独立的 `JDCloud-6.12` 标签。

x86-64 默认构建完整格式。手动运行单组时可勾选 `disk_only`，在总入口则勾选 `x86_disk_only`。这会跳过 ISO、QCOW2、VDI、VHDX、VMDK，保留普通和 EFI 引导的磁盘镜像、根文件系统镜像和内核。精简结果使用 `x86-64-disk` 标签，首次成功发布后才有下载页。定时任务始终构建全格式。

设备文件都在 `configs/` 下。固件工作流按顺序读取设备配置、`General.config` 和本次工作流额外的内核设置。给不同设备单独加插件时，先查公共配置有没有同名设置，避免后面一项改变前面的选择。最终以 `make defconfig` 整理后的 `.config` 和实际镜像为准。

- **为所有设备打开 Lucky**　将 `General.config` 中的 `CONFIG_PACKAGE_luci-app-lucky=n` 改成 `=y`。关闭时改回 `=n` 或写成 `# CONFIG_PACKAGE_luci-app-lucky is not set`。简单在原来的赋值前加一个井号会留下无效行。
- **只为个别机型加包**　参考 `JDCloud.config` 中 RE-CS-02 的示例。`CONFIG_PACKAGE_luci-app-athena-led=m` 让构建系统生成可选包，在相应的 `CONFIG_TARGET_DEVICE_PACKAGES_…` 列表中指定安装机型。`=m` 单独使用不保证该插件内置。
- **修改管理地址**　改 [configs/default-ip](../configs/default-ip) 并同步首页说明。固件和发布说明共用这个值。启动脚本中找不到预期的局域网默认地址时，构建会停止。管理界面 LuCI 的署名位置变化时，构建只发警告。终端欢迎信息在 [configs/banner](../configs/banner)。

新增一组构建时，再参考对应工作流调用 `Build-OpenWrt.yml`，核对设备配置、分支、内核文件、输出前缀、软件清单和发布标签。需要参加全量编译时，同时检查 `Trigger-All-Workflows.yml` 的入口。

## 软件包目标

SDK 是用来单独编译软件包的工具集。独立包使用 OpenWrt SDK，固件使用上表的源码。版本名看起来相同也需核对实际系统、包架构和依赖。

| 架构选项 | SDK 系列 | 编译目标 | 配置输入 |
|---|---|---|---|
| x86-64 | 全部 | `x86/64` | `x86-64.config` + `Packages.config` |
| aarch64 | main、25.12 | `qualcommax/ipq60xx` | `JDCloud.config` + `Packages.config` |
| aarch64 | 24.10、23.05 | `mediatek/filogic` | 内置 `rax3000m` 模板 + `Packages.config` |

`main` 取主线快照，稳定系列解析该系列可用的最新正式版本。手动输入顺序为 `sdk_version / arch / package`。全量使用 `ALL / ALL / ALL`，默认手动值为 `25.12 / ALL / ALL`。输入 `ALL` 表示选择全部，下载文件名 `all.zip` 表示通用主题。

| 分组 | 使用提示 |
|---|---|
| `nginx` | 优先核实需要的版本。选择 `nginx-full` 或 `nginx-ssl` 中的一种，并核对 `nginx-ssl-util` 等依赖。 |
| `luci-app-frpc`、`luci-app-frps` | 按客户端或服务端选择，核对基础程序和管理界面。 |
| `luci-app-gecoosac`、`luci-app-lucky`、`luci-app-openlist2` | 核对基础程序、LuCI 管理界面和需要的语言包。 |
| `luci-theme-argon`、`luci-theme-aurora` | 含主题和主题配置插件。选择双架构时同一版本只发布一份。 |

默认全量每个版本有 6 组各两份，再加 2 组通用主题，四个版本共 56 个 ZIP。选全部架构时仅 x86-64 任务下载、编译和发布通用主题。显式选择单一架构仍能编译主题。原有的 `frp`、`gecoosac`、`lucky` 和 `openlist2` 等调用参数继续可用。

[编译分组](../scripts/sdk_packages.py)同时决定要执行的目标和 ZIP 所需的文件。程序与对应的 LuCI 界面、主题与相应的配置插件必须配齐，简繁中文语言包可选。nginx 按启用的变体检查。frpc 和 frps 共用同一次程序编译，各自检查界面。程序编译失败时，即使目录里还有旧文件，也不会发布依赖它的组。

## 核对下载文件

- **固件**　前缀见上表。新版 `*.index.json` 记录运行编号、项目和上游提交、目标、内核、文件大小和 SHA-256。SHA-256 是用来核对文件内容的摘要。`*.sha256sums` 也包含索引本身的摘要。只下载一个镜像时，在电脑上执行 `sha256sum 文件名`，与对应行比较。下载了清单列出的全部文件后，可在同一目录执行 `sha256sum -c 清单文件名`。
- **软件包**　`Packages.index.json` 只列最近一次上传的批次及其缺项。发布页表格按 ZIP 保留各自最近的构建链接。进入解压目录执行 `sha256sum -c SHA256SUMS`。`BUILDINFO.json` 中的 `github.run_id`、`sdk.target`、`sdk.subtarget`、`group.files` 和 `build.compile_results` 分别帮助核实运行、目标、实际文件和编译结果。
- **架构**　例如旧系列的 `aarch64` 是下载分组，原始 IPK 可能是 `aarch64_cortex-a53`。新版索引记录 IPK 原始文件名中的架构或 APK 输出目录名。安装前仍要核对设备包管理器支持的架构与依赖。
- **配置**　`*.config` 是最终配置，`*.config.buildinfo` 是构建配置摘要，`*.manifest` 是这一组的软件清单。对设备有单独加减包时，还需核对 `CONFIG_TARGET_DEVICE_PACKAGES_…`。上游生成的 `feeds.buildinfo`、`version.buildinfo` 和 `profiles.json` 会按组添加前缀保留。NoWiFi 原始资料可能仍写 `qualcommax`，发布文件名以改名后的索引和校验清单为准。

旧版本可能没有新版索引。请核对附件时间、已有清单和对应运行，避免混用不同批次的资料。

## 下载和源码记录

- 从 [OpenWrt 下载站](https://downloads.openwrt.org/) 获取版本信息，使用仓库[构建公钥](../keys)验证校验清单签名，从同一份清单取 SDK 文件名和摘要。主线快照变化时，重新解析整组信息。公钥变更时先核对 [官方密钥仓库](https://github.com/openwrt/keyring)。现有主指纹为 `8A8BC12F46B836C0F9CDB36F1D53D1877742E911`。
- 元数据请求上限为 120 秒，失败可退回 HTTP/1.1。SDK 归档默认单次 1,800 秒、总预算 3,600 秒、每轮最多 12 次传输。对应参数依次是 `SDK_DOWNLOAD_REQUEST_TIMEOUT`、`SDK_DOWNLOAD_TIMEOUT`、`SDK_DOWNLOAD_RETRY_COUNT`。中断后可续传，文件名或摘要变化时重新下载。独立软件包流程不跨运行保存 SDK 缓存。
- 固件附件 `*.third-party-sources.txt` 记录定制仓库和提交。软件包的 `BUILDINFO.json` 记录实际配置摘要、SDK、第三方仓库和编译结果。当前来源与跟踪分支以 [SDK-script.sh](https://github.com/BlackHu-art/openwrt-ci/blob/master/scripts/SDK-script.sh) 开头的列表及 [Roc-script.sh](https://github.com/BlackHu-art/openwrt-ci/blob/master/scripts/Roc-script.sh) 为准。同一个项目提交在不同时间可能拉到不同上游代码。

## 问题定位

| 现象 | 优先检查 |
|---|---|
| 编译显示成功却找不到升级文件 | 在最终 `.config` 搜索完整机型，并在编译日志中查找 `is too big`。查看附件更新时间，区分旧版和本轮。 |
| 固件页面写的插件与下载内容不符 | 京东云两个版本共用一个标签。依照上表的各自前缀核对 `.manifest` 和 `.config`，留意按机型追加的软件包。 |
| 软件包无法安装 | 核对包内架构和本机支持的架构，特别是 `aarch64_cortex-a53`。检查依赖、互斥包和系统版本。 |
| 下载中断 | 区分克隆源码、更新软件源和下载 SDK。先查重试记录、最后一个下载地址、超时和校验日志。 |
| 补丁失败 | 用实际源码提交检查上游是否已包含同一修复。保留第一条失败日志，避免重复套用旧补丁。 |

## 发布与恢复

推送和合并请求只运行 [Checks](../.github/workflows/Checks.yml)。固件及独立软件包由手动入口或每周定时任务构建。构建任务只读仓库，发布任务可以更新 Releases，固件缓存清理任务只处理同一分支、同一配置范围内更旧的缓存。构建流程不会清除全仓的运行历史。

1. **编译前**　`make defconfig` 展开配置后立即检查机型和镜像格式。若机型被移除，先核对上游设备定义。不要通过扩大设备容量限制绕过检查。
2. **打包后**　核对内核、各机型非空升级镜像或 x86 磁盘格式。缺件会停止该组发布，其他独立任务可以继续。固件中间产物保存 3 天，软件包 ZIP 和 `sdk-report-…` 报告保存 7 天。报告中可以查看缺件、重试、耗时和退出码。
3. **上传前**　发布任务重新检查固件索引、文件大小和摘要，或逐个检查 ZIP、文件清单、组件与编译结果。软件包有部分失败时，只发布通过复检的组，同时保留失败状态。用户取消工作流时不再启动发布。
4. **上传时**　相同标签的发布任务串行执行。先提示暂停下载，跳过同名且内容一致的文件。变更文件先以 `pending-` 开头上传，确认远端文件大小和摘要全部正确后，把同名旧件暂存为 `backup-`，将新件切换到原下载名，最后切换索引和校验清单。复核完成后更新正文并清理本次替换的备份。不同名的历史附件继续保留。
5. **重跑**　仅发布失败且中间产物还在时，可在原运行中重试发布任务。构建失败时先修复原因，再重跑对应组。普通版和 NoWiFi 版分别更新自己的说明。若首次迁移后只发布其中一版，另一版先保留旧清单入口。

GitHub 按文件切换名称，期间个别链接可能短暂不可用。脚本遇到可处理的错误会尝试恢复旧名称和旧正文。强制终止、网络长时间中断或恢复失败时，请先暂停同标签发布。按 `运行编号-尝试次数` 区分临时附件，对照原构建记录和校验值核实每个文件，优先恢复缺失的原名，保留未确认的备份。确认文件与说明一致后再重跑，避免批量清空固定标签。

## 本地检查

在项目根目录运行。建议使用 Ubuntu 24.04、Bash 5、Python 3.11 以上版本、Git、GNU awk / sed / coreutils / findutils、GnuPG、curl、patch、tar、gzip 和 unzip。工作流中固定了 actionlint 1.7.12 和 ShellCheck 0.12.0 的下载地址和校验值。

```bash
bash scripts/check.sh
bash tests/miniupnpd-patches.test.sh
```

第一项离线检查工作流、脚本、135 种软件包输入组合和发布故障恢复。第二项默认联网，用固定的[上游补丁](https://github.com/immortalwrt/packages/commit/e765fb8870b5911992eb4b5a1624ad451e42f4a8)及源码回归。离线时可依次传入含 Makefile 和 patches 的目录、miniupnpd 2.3.11 原始压缩包。推送后还会用独立小文件检查 Actions 缓存、产物传输和文件权限，不更新下载页。

## 缓存与耗时

- 工具链缓存只恢复当前配置匹配的主机工具和交叉编译工具链。键包含运行环境、源码提交、内核、目标、配置、定制脚本和软件源版本。构建标记时间保持原值。编译对象缓存 ccache 可以在同一目标、内核和版本范围内回退，由 ccache 重新判断对象能否复用。
- 固件摘要记录缓存命中和编译重试。发布日志逐文件记录字节数、上传时间和重试次数。SDK 报告按 make 目标记录总耗时，包含依赖和重试。程序与界面可能共用依赖，不能直接把这段时间归给一个程序。
- 比较速度时固定源码、软件源及配置。冷缓存和热缓存分别至少跑三次，比较中位数。先核对机型、镜像格式和软件清单，再看整次耗时、各任务占用分钟数、重试和缺件。精简版减少的文件体积不能直接换算成节省的时间。

## 历史设计

下表用于追溯变更。早期下载时限已由续传方案更新，旧版 frp 临时改法已撤销。当前行为以同一提交的脚本和测试为准。

| 主题 | 计划 | 设计 |
|---|---|---|
| 移除 aria2 | [2026-08-09](superpowers/plans/2026-08-09-remove-aria2.md) | [适用范围](superpowers/specs/2026-08-09-remove-aria2-design.md) |
| 同步上游修复 | [2026-10-07](superpowers/plans/2026-10-07-sync-upstream-fixes.md) | — |
| SDK 下载 | [2026-11-07](superpowers/plans/2026-11-07-sdk-download.md) | [超时和重试](superpowers/specs/2026-11-07-sdk-download-design.md) |
| SDK 断点续传 | [2026-11-07](superpowers/plans/2026-11-07-sdk-resume.md) | [进度和校验](superpowers/specs/2026-11-07-sdk-resume-design.md) |

[原云编译教程](https://www.youtube.com/watch?v=6j4ofS0GT38) · [社区软件包介绍](https://www.right.com.cn/FORUM/forum.php?mod=viewthread&tid=8384897) · [LibWrt 上游问题](https://github.com/LiBwrt/LibWrt/issues)
