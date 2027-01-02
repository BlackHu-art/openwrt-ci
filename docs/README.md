# 构建和维护指南

[返回下载页](../README.md) · [维护约定](../AGENTS.md) · [全部工作流](https://github.com/BlackHu-art/openwrt-ci/actions) · [配置目录](../configs) · [构建脚本](../scripts) · [发布与恢复](#发布与恢复) · [本地检查](#本地检查)

## 查找发布版本

[下载表](../README.md#选择固件)中的链接按组筛选历史发布。网页搜索结果可能滞后，同一天也可能有多次构建。查询每组最新正式版时，在项目根目录运行以下命令，按需选择其中一条。

```bash
python3 -m scripts.latest
python3 -m scripts.latest JDCloud-NoWiFi-6.12
python3 -m scripts.latest x86-64
python3 -m scripts.latest Packages
```

不带参数时分组查询。每组先比较构建运行编号，再比较发布尝试次数。`Packages` 只查全量软件包。查找指定插件的单独构建时，在[按需发布记录](https://github.com/BlackHu-art/openwrt-ci/releases?q=sdk-part-)中核对所选版本、架构和插件。某个组没有新式发布时，请按历史记录核实来源。

**要找同一批次**，请打开[总工作流](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/Trigger-All-Workflows.yml)中的目标运行，按各发布任务摘要的链接下载。逐项确认运行编号和项目完整提交相同。各组最新版本可能来自不同运行。

| 发布范围 | 标签前缀 |
|---|---|
| 每组固件 | `fw-<组名>-k<完整内核>-` |
| 全量软件包 | `sdk-full-23.05_24.10_25.12_main-` |
| 按需软件包 | `sdk-part-<SDK>-<架构>-<选择>-` |

前缀后接 `<北京时间YYYYMMDD>-r<GITHUB_RUN_ID>-a<GITHUB_RUN_ATTEMPT>-<项目提交前12位>`。其中 `r` 后是运行链接末尾的数字，`a` 后是此次发布尝试次数。标签指向实际构建的项目提交 `GITHUB_SHA`。上游固件源码的提交另见文件索引。

旧的 `IPQ60XX`、`IPQ807X`、`JDCloud`、`x86-64`、`Packages` 等固定标签仅供历史下载。已有链接、附件、发布页和工作流运行记录保留。更新书签或脚本时，请选择具体发布标签，避免用全仓最新页代替分组查询。

## 定制固件

在自己的仓库修改设备配置或公共配置，提交后选择已有工作流。默认分支为 `master`。定时任务每周运行默认五组固件和全量软件包。手动执行七组固件和全量软件包时，在总工作流保留默认项，再勾选两个京东云 6.12 选项，保持 `x86_disk_only` 关闭。

| 工作流 | 设备配置 | 固件源码与分支 | 发布资料前缀 |
|---|---|---|---|
| [JDCloud-ImmortalWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-ImmortalWrt.yml) | `JDCloud.config` | [ImmortalWrt](https://github.com/laipeng668/immortalwrt/tree/openwrt-25.12) · openwrt-25.12 | `Arthur.Athena` |
| [JDCloud-NoWiFi-ImmortalWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-NoWiFi-ImmortalWrt.yml) | `JDCloud.NoWiFi.config` | 同上 | `Arthur.Athena.Taiyi.NoWiFi` |
| [IPQ60XX-LibWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/IPQ60XX-LibWrt.yml) | `IPQ60XX.config` | [LibWrt](https://github.com/laipeng668/LibWrt/tree/25.12-nss) · 25.12-nss | `IPQ60XX` |
| [IPQ807X-LibWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/IPQ807X-LibWrt.yml) | `IPQ807X.config` | 同上 | `IPQ807X` |
| [x86-64-ImmortalWrt](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/x86-64-ImmortalWrt.yml) | `x86-64.config` | [ImmortalWrt](https://github.com/immortalwrt/immortalwrt/tree/openwrt-25.12) · openwrt-25.12 | `x86.64` |

京东云的两个默认入口通过附加配置启用 6.18 内核。另可手动选择 [普通版 6.12](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-6.12-ImmortalWrt.yml) 或 [NoWiFi 版 6.12](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/JDCloud-NoWiFi-6.12-ImmortalWrt.yml)。四组各有独立发布页和查询名，分别为 `JDCloud-6.18`、`JDCloud-NoWiFi-6.18`、`JDCloud-6.12`、`JDCloud-NoWiFi-6.12`。同一版型的两种内核使用相同配置文件和资料前缀，下载时分目录存放。

x86-64 默认构建完整格式。手动运行单组时可勾选 `disk_only`，在总入口则勾选 `x86_disk_only`。这会跳过 ISO、QCOW2、VDI、VHDX、VMDK，保留普通和 EFI 引导的磁盘镜像、根文件系统镜像和内核。精简结果使用独立组名 `x86-64-disk`。定时任务始终构建全格式。

设备文件都在 `configs/` 下。固件工作流按顺序读取设备配置、`General.config` 和本次工作流额外的内核设置。给不同设备单独加插件时，先查公共配置有没有同名设置，避免后面一项改变前面的选择。最终以 `make defconfig` 整理后的 `.config` 和实际镜像为准。

- **为所有设备打开 Lucky**　将 `General.config` 中的 `CONFIG_PACKAGE_luci-app-lucky=n` 改成 `=y`。关闭时改回 `=n` 或写成 `# CONFIG_PACKAGE_luci-app-lucky is not set`。简单在原来的赋值前加一个井号会留下无效行。
- **只为个别机型加包**　参考 `JDCloud.config` 中 RE-CS-02 的示例。`CONFIG_PACKAGE_luci-app-athena-led=m` 让构建系统生成可选包，在相应的 `CONFIG_TARGET_DEVICE_PACKAGES_…` 列表中指定安装机型。`=m` 单独使用不保证该插件内置。
- **修改管理地址**　改 [configs/default-ip](../configs/default-ip) 并同步首页说明。固件和发布说明共用这个值。启动脚本中找不到预期的局域网默认地址时，构建会停止。管理界面 LuCI 的署名位置变化时，构建只发警告。终端欢迎信息在 [configs/banner](../configs/banner)。

新增一组构建时，参考对应工作流调用 `Build-OpenWrt.yml`，核对设备配置、源码版本、内核文件、输出前缀、软件清单和发布组名。同步更新版本查询、下载入口和测试。需要参加全量编译时，同时检查 `Trigger-All-Workflows.yml` 的入口。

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

全量覆盖四个版本和两种架构，共 8 个编译组合。每个版本有 6 组各两份，再加 2 个通用主题，共 14 个 ZIP，四个版本共 56 个。选全部架构时仅 x86-64 任务下载、编译和打包通用主题。显式选择单一架构仍能编译主题。原有的 `frp`、`gecoosac`、`lucky` 和 `openlist2` 等调用参数继续可用。

[编译分组](../scripts/sdk_packages.py)同时决定要执行的目标和 ZIP 所需的文件。程序与对应的 LuCI 界面、主题与相应的配置插件必须配齐，简繁中文语言包可选。nginx 按启用的变体检查。frpc 和 frps 共用同一次程序编译，各自检查界面。程序编译失败时，即使目录里还有旧文件，也不会发布依赖它的组。

## 核对下载文件

- **固件**　前缀见上表。新版 `*.index.json` 记录运行编号、项目和上游提交、目标、内核、文件大小和 SHA-256。SHA-256 是用来核对文件内容的摘要。`*.sha256sums` 也包含索引本身的摘要。只下载一个镜像时，在电脑上执行 `sha256sum 文件名`，与对应行比较。下载了清单列出的全部文件后，可在同一目录执行 `sha256sum -c 清单文件名`。
- **软件包**　`Packages.index.json` 只列该次发布的 ZIP。先核对 ZIP 文件名、大小和 SHA-256，再进入解压目录执行 `sha256sum -c SHA256SUMS`。`BUILDINFO.json` 中的 `github.run_id`、`sdk.target`、`sdk.subtarget`、`group.files` 和 `build.compile_results` 分别帮助核实运行、目标、实际文件和编译结果。
- **架构**　例如旧系列的 `aarch64` 是下载分组，原始 IPK 可能是 `aarch64_cortex-a53`。新版索引记录 IPK 原始文件名中的架构或 APK 输出目录名。安装前仍要核对设备包管理器支持的架构与依赖。
- **配置**　`*.config` 是最终配置，`*.config.buildinfo` 是构建配置摘要，`*.manifest` 是这一组的软件清单。对设备有单独加减包时，还需核对 `CONFIG_TARGET_DEVICE_PACKAGES_…`。上游生成的 `feeds.buildinfo`、`version.buildinfo` 和 `profiles.json` 会按组添加前缀保留。NoWiFi 原始资料可能仍写 `qualcommax`，部分 x86-64 虚拟磁盘在原始资料中按解压后的文件记录。下载文件名和摘要以该次发布的索引和校验清单为准。

旧版本可能没有新版索引。请核对附件时间、已有清单和对应运行，避免混用不同批次的资料。

## 下载和源码记录

2027-01-02 复查了[第 45 次定时构建](https://github.com/BlackHu-art/openwrt-ci/actions/runs/53214900347)。主线 x86-64 的清单多次中断，aarch64 的 SDK 续传用完一小时仍未完成。两个任务均在编译前退出。本次按[上游网络唤醒修复](https://github.com/laipeng668/openwrt-ci-roc/commit/b7fc55068a70b0e52570e5fefdd82352f468b7f8)改用已锁定的 LuCI `openwrt-25.12` 软件源内置的 `luci-app-wol`，避免再次从主线替换。主题锁定到 [Aurora 1.4.5](https://github.com/eamonxg/luci-theme-aurora/commit/d297158b006d2cbfb5b31dd04c1a67c6fa0667a4)，修复表格提示框显示。保留现有导航、机型、内核和代理核心配置。

2026-12-29 的锁定版本以[第 43 次全量构建](https://github.com/BlackHu-art/openwrt-ci/actions/runs/52123397055)的来源清单为基线。[PassWall 更新](https://github.com/Openwrt-Passwall/openwrt-passwall/compare/b1c329fd08f1fdb6e2779d9a50b19a17468624d5...1d248b9247e73462f8d692c3e2b812e9f0d9cf27)修复同地址端口节点匹配、访问控制和防火墙规则恢复。Mango-DVK 单独排除简繁两种翻译包，避免翻译包依赖把已经精简的主程序带回。未启用的 SingBox、视频图形组件更新留待相关配置需要时再评估。

- [scripts/sources.json](../scripts/sources.json) 固定固件主仓库（`firmware`）、固件软件源（`feeds`）和定制仓库（`plugins`）的提交。每项用去掉 `.git` 的仓库地址和 `@分支` 区分，值为完整的 40 位提交号。启用新的可选插件前先补齐所需条目。更新时比较对应分支和已固定提交，核查设备定义、内核和补丁兼容性，记录采用修复的原因。变更随项目提交一同测试。
- 独立软件包也使用锁定的定制仓库。SDK 本身仍按所选系列解析官方签名版本，内置官方软件源沿用各自 SDK 提供的版本。不同时间触发同一项目提交时，官方 SDK 和内置源可能不同。排查差异时同时核对 SDK 文件名和摘要。
- 从 [OpenWrt 下载站](https://downloads.openwrt.org/) 获取版本信息，使用仓库[构建公钥](../keys)验证校验清单签名，从同一份清单取 SDK 文件名和摘要。主线快照变化时，重新解析整组信息。公钥变更时先核对 [官方密钥仓库](https://github.com/openwrt/keyring)。现有主指纹为 `8A8BC12F46B836C0F9CDB36F1D53D1877742E911`。
- 官方主线快照优先分段下载。清单每段 1 MiB，SDK 每段 4 MiB，最多同时传 4 段。核对每段位置、文件总长度和版本标识（ETag）后按序拼接，中断时只补缺失的字节。清单分段阶段最多 240 秒，每次请求上限 60 秒。失败时丢弃不完整清单，回退到常规请求（单次 120 秒）。只有通过签名校验的清单才能用于选择 SDK。
- SDK 归档分段请求上限为 180 秒，普通续传单次上限为 1,800 秒（`SDK_DOWNLOAD_REQUEST_TIMEOUT`）。不支持分段时退回普通续传。归档总预算（`SDK_DOWNLOAD_TIMEOUT`）在 Actions 主线任务中为 5,400 秒，稳定版及本地默认为 3,600 秒，含失败后重新解析清单的时间。每段或每轮普通续传最多尝试 12 次（`SDK_DOWNLOAD_RETRY_COUNT`）。文件名或摘要变化时重新下载，通过 SHA-256 校验后才解包。不跨运行保存 SDK 缓存。
- 发布后用 `*.index.json`、`*.feeds.buildinfo` 和 `*.third-party-sources.txt` 分别核对固件主仓、软件源和定制仓库的实际提交。软件包的 `BUILDINFO.json` 记录实际配置摘要、SDK、第三方仓库和编译结果。需要追查具体取用哪些插件时，请查看 [SDK-script.sh](../scripts/SDK-script.sh) 和 [Roc-script.sh](../scripts/Roc-script.sh)。

## 问题定位

| 现象 | 优先检查 |
|---|---|
| 编译显示成功却找不到升级文件 | 先核对发布任务结果及对应标签，再在最终 `.config` 搜索完整机型，并在编译日志中查找 `is too big`。 |
| 固件页面写的插件与下载内容不符 | 核对组名、实际内核、项目提交和运行编号。使用同页的 `.manifest` 和 `.config`，留意按机型追加的软件包。 |
| 软件包无法安装 | 核对包内架构和本机支持的架构，特别是 `aarch64_cortex-a53`。检查依赖、互斥包和系统版本。 |
| 下载中断 | 区分克隆源码、更新软件源和下载 SDK。先查重试记录、最后一个下载地址、超时和校验日志。 |
| 补丁失败 | 用实际源码提交检查上游是否已包含同一修复。保留第一条失败日志，避免重复套用旧补丁。 |

## 发布与恢复

推送和合并请求只运行 [Checks](../.github/workflows/Checks.yml)。固件及独立软件包由手动入口或每周定时任务构建。构建任务只读仓库，发布任务创建独立的新版本。每个固件组单独发布，所选软件包整体发布。七组固件加全量软件包应有 8 个正式发布页。

1. **编译前**　`make defconfig` 展开配置后立即检查机型和镜像格式。若机型被移除，先核对上游设备定义。不要通过扩大设备容量限制绕过检查。
2. **打包后**　核对内核、各机型非空升级镜像或 x86 磁盘格式。缺件会停止该组发布，其他独立任务可以继续。Actions 中间产物按运行尝试编号隔离。固件中间产物保存 3 天，软件包 ZIP 和 `sdk-report-…` 报告保存 7 天。报告中可以查看缺件、重试、耗时和退出码。
3. **发布前**　复核项目提交、运行编号、固件索引、文件大小和摘要。软件包按本次输入生成预期列表，逐个检查 ZIP、组件和编译结果。任一所选组合失败或缺件，整批软件包都不公开。只需某个插件时，另行选择该插件编译，生成独立的按需发布。
4. **发布时**　按组和构建标识创建新标签对应的专属草稿。同名标签或发布已存在时停止，保留现场。上传完成后，比对远端附件与预期的完整文件列表、大小和 SHA-256，全部一致才公开。只上传到 Actions 的中间产物（Artifacts）不能作为发布成功的依据。
5. **验收**　打开正式发布页，确认标签对应目标项目提交，复核运行链接、附件、索引和校验值。全量软件包应有 56 个 ZIP 和 `Packages.index.json`。逐组记录正式链接和测试范围，编译和文件校验通过不代表实机可用。

### 失败后如何恢复

- **传输失败或状态不明**　先按发布标签核对远端状态。若已公开且核验通过，无需重复发布。若只留下草稿，保留草稿及其附件。中间产物仍在时，优先在原运行中重跑失败的发布任务，使用新尝试编号创建独立版本。不要手工公开或复用未通过复核的草稿。
- **编译失败**　从第一条错误开始排查。网络等临时故障可在同一提交上只重跑失败项。若必须改代码，推送修复后从新提交重新构建需要一同交付的全部组，核对每组项目提交一致。不要把旧提交的附件补到新批次中。
- **历史保留**　旧标签、旧附件、旧 Release 和历史运行记录不覆盖、不删除、不自动清理。不要重跑仍使用固定标签的历史发布流程。中间产物按工作流保留期到期，编译缓存清理只处理同一分支、同一配置范围内的旧缓存。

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
