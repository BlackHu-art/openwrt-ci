<div align="center">
<h1>OpenWrt — 云编译</h1>

## 特别提示

- **本人不对任何人因使用本固件所遭受的任何理论或实际的损失承担责任！**

- **本固件禁止用于任何商业用途，请务必严格遵守国家互联网使用相关法律规定！**

## 项目说明
- [固件下载](https://github.com/BlackHu-art/openwrt-ci/releases) · [独立软件包](https://github.com/BlackHu-art/openwrt-ci/releases/tag/Packages) · [构建记录](https://github.com/BlackHu-art/openwrt-ci/actions) · [反馈问题](https://github.com/BlackHu-art/openwrt-ci/issues)
- 默认管理地址：**`10.0.0.1`**，默认用户：**`root`**，默认密码：**`none`**
- [云编译来源](https://github.com/haiibo/OpenWrt) [视频教程](https://www.youtube.com/watch?v=6j4ofS0GT38) [问题合集](https://github.com/LiBwrt/openwrt-6.x/issues)

## 仓库说明
- 本人 fork 的仓库：[ImmortalWrt](https://github.com/laipeng668/immortalwrt) [LibWrt](https://github.com/laipeng668/openwrt-6.x)，内容大体一致。
- `ImmortalWrt` 和 `LibWrt` 分别通过 rebase 和 merge 进行更新，相互印证。
- `LibWrt` 因为 DTS 更为丰富，所以支持更多的机型。

## 定制固件
- [京东云](https://github.com/BlackHu-art/openwrt-ci/releases/tag/JDCloud) 普通版和 NoWiFi 版默认使用 6.18 内核。文件名含 `qualcommax` 的是普通版，含 `nowifi` 的是 NoWiFi 版。6.12 内核可单独手动编译，使用独立的 `JDCloud-6.12` 标签。
- [IPQ60XX](https://github.com/BlackHu-art/openwrt-ci/releases/tag/IPQ60XX)、[IPQ807X](https://github.com/BlackHu-art/openwrt-ci/releases/tag/IPQ807X) 和 [x86-64](https://github.com/BlackHu-art/openwrt-ci/releases/tag/x86-64) 使用 6.12 内核。Mango-DVK 的镜像容量有限，仅该机型去掉 FRP、Samba 和 PassWall 相关组件。
- [Trigger-All-Workflows](https://github.com/BlackHu-art/openwrt-ci/actions/workflows/Trigger-All-Workflows.yml) 默认包含五组固件和独立软件包。只需要五组固件时，取消 `Build-Packages`，保留两项额外的 6.12 京东云构建为未选中状态。
- 首先要登录 Github 账号，然后 fork 此项目到你自己的 Github 仓库。
- 修改 `configs` 目录对应的文件添加或删除插件，或者上传自己的 `xx.config` 配置文件。
- 不需要的软件包可用 `CONFIG_PACKAGE_包名=n` 或 `# CONFIG_PACKAGE_包名 is not set`。同时检查公共配置和设备专用软件包列表。
- 插件对应名称及功能请参考恩山网友帖子：[OpenWrt软件包全量解释](https://www.right.com.cn/FORUM/forum.php?mod=viewthread&tid=8384897)。
- 如需修改默认 IP、添加或删除插件包以及一些其他设置请在 `scripts/Roc-script.sh` 文件内修改。
- 固件构建会按设备配置和 `configs/General.config` 拉取实际启用的第三方软件包，并统一更新共用的 Go 工具包；各仓库均使用对应分支的最新提交。
- 每次固件构建都会记录第三方仓库的实际分支和 commit，并在 Release 中附带 `<固件前缀>.third-party-sources.txt` 供核对；该记录文件不会写入固件。
- miniupnpd 使用 ImmortalWrt packages `master` 的最新版本；上游已通过 [`e765fb8`](https://github.com/immortalwrt/packages/commit/e765fb8870b5911992eb4b5a1624ad451e42f4a8) 正式修复 2.3.11 的补丁兼容问题，本仓库已移除临时移植及其检查脚本。可运行 `bash tests/miniupnpd-patches.test.sh` 验证固件加载路径和真实源码补丁序列。
- 添加或修改 `xx.yml` 文件，最后点击 `Actions` 运行要编译的 `workflow` 即可开始编译。
- 编译完成后在本仓库 [Releases](https://github.com/BlackHu-art/openwrt-ci/releases) 对应标签内下载。固定标签会保留历史文件，请核对当前版本的 `*.sha256sums` 清单和附件更新时间。

## 单独编译软件包
- 点击 `Actions` 运行 `Build-Packages`，`sdk_version` 可选择 `ALL` 同时编译全部版本，或选择 `main` 主线 snapshots、`23.05`、`24.10`、`25.12` 系列的最新稳定版 SDK。
- 默认同时编译 `x86-64` 和 `aarch64` 两个架构：`x86/64` 使用 `configs/x86-64.config + configs/Packages.config`；`aarch64` 在 `main`、`25.12` 使用 `configs/JDCloud.config + configs/Packages.config`，在 `23.05`、`24.10` 使用 SDK 脚本内置的 rax3000m 配置 + `configs/Packages.config`。
- `package` 默认是 `ALL`，下拉只保留独立软件包 `nginx`，以及 `luci-app-frpc`、`luci-app-frps`、`luci-app-gecoosac`、`luci-app-lucky`、`luci-app-openlist2`、`luci-theme-argon`、`luci-theme-aurora` 这些 LuCI 入口；选择 LuCI 软件包时会同时编译并发布对应基础包或主题配置插件。旧的 `frp`、`gecoosac`、`lucky`、`openlist2` 输入仅作为兼容别名保留。
- 脚本按每个矩阵的版本和架构，从 `https://downloads.openwrt.org/.versions.json` 选择稳定版、从目标目录的 `sha256sums` 定位 SDK，不依赖可能返回 502 的 HTML 目录页面。随后验证官方签名和 SHA-256，并在本次构建中使用同一组精确 URL 与哈希，避免 snapshots 更新造成前后不一致。
- SDK 签名信任锚来自 OpenWrt 官方 [`openwrt/keyring`](https://github.com/openwrt/keyring) 密钥仓库的构建公钥，仓库内固定主指纹为 `8A8BC12F46B836C0F9CDB36F1D53D1877742E911`；未知签名会直接终止构建，官方换钥时需人工核对后更新公钥。
- 元数据单次传输最多 120 秒，首次失败后切换到 HTTP/1.1 重试；SDK 大文件直接使用 HTTP/1.1，并在断流或超时后从已下载的位置续传。SDK 单次请求默认最多 30 分钟，总下载预算为 60 分钟（各轮快照元数据刷新共用预算），每轮最多 12 次传输；可通过 `SDK_DOWNLOAD_REQUEST_TIMEOUT`、`SDK_DOWNLOAD_TIMEOUT`（单位：秒）和 `SDK_DOWNLOAD_RETRY_COUNT` 调整。连续 60 秒低于 1 KiB/s 会中止本次传输并保留续传进度；只有通过签名清单中 SHA-256 校验的完整 SDK 才会用于构建，元数据对应的文件名或哈希变化、下载内容损坏时会丢弃旧片段。
- `Build-Packages` 不使用 GitHub Actions 持久缓存；SDK 每次构建都会重新下载并验证签名和 SHA-256，软件包源码也会重新拉取。
- 实际编译的软件包会参考 `configs/Packages.config` 里的软件包选项，例如 `frpc`、`frps`、`nginx-full`、`lucky`、`luci-app-gecoosac`、`luci-app-argon-config`、`luci-app-aurora-config`、`luci-app-lucky`、`luci-app-openlist2`、`luci-theme-argon` 和 `luci-theme-aurora`。
- 编译的软件包来源及跟踪分支如下；每次构建都会拉取对应分支的最新提交，并把实际 commit 写入 `BUILDINFO.json`，不会固定第三方源码版本：
  - `https://github.com/laipeng668/packages` 的 `master` 分支：`lang/golang`（共用 Go 工具包，所有软件包选择都会更新）
  - `https://github.com/laipeng668/packages` 的 `frp-binary` 分支：`net/frp`
  - `https://github.com/laipeng668/packages` 的 `nginx` 分支：`net/nginx`
  - `https://github.com/laipeng668/luci` 的 `frp` 分支：`applications/luci-app-frpc`、`applications/luci-app-frps`
  - `https://github.com/laipeng668/luci-app-gecoosac` 的 `main` 分支：`gecoosac`、`luci-app-gecoosac`
  - `https://github.com/gdy666/luci-app-lucky` 的 `main` 分支：`lucky`、`luci-app-lucky`
  - `https://github.com/laipeng668/luci-app-openlist2` 的 `main` 分支：`openlist2`、`luci-app-openlist2`
  - `https://github.com/jerrykuku/luci-theme-argon` 的 `master` 分支：`luci-theme-argon`
  - `https://github.com/jerrykuku/luci-app-argon-config` 的 `master` 分支：`luci-app-argon-config`
  - `https://github.com/eamonxg/luci-theme-aurora` 的 `master` 分支：`luci-theme-aurora`
  - `https://github.com/eamonxg/luci-app-aurora-config` 的 `master` 分支：`luci-app-aurora-config`
- 编译产物按 `<SDK>-<软件包>-<架构>.zip` 分组，上传到本次运行的 `Artifacts` 和 [Packages 发布页](https://github.com/BlackHu-art/openwrt-ci/releases/tag/Packages)。`luci-theme-argon` 和 `luci-theme-aurora` 使用 `all` 架构后缀，`arch=ALL` 时各自只保留一份。
- 解压后请核对实际包架构、版本和依赖。`aarch64` 是分组名称。**nginx-full 和 nginx-ssl 只选一个**，避免把解压目录内的安装包全部选中。
- 编译矩阵中部分任务失败时，工作流仍会把其他成功任务的产物发布到 `Packages` Release；如果没有任何成功产物，则跳过 Release 上传。用户主动取消工作流时不会继续发布。
- 单个矩阵内的软件包会独立记录编译结果；部分软件包失败时，已成功的软件包仍会打包上传，同时该矩阵任务保持失败状态。每个 ZIP 内包含 `BUILDINFO.json` 和 `SHA256SUMS`，用于核对 SDK、源码版本、编译结果和文件哈希。

## 页面预览
![Homepage](Homepage.png)
</div>
