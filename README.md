![TokenAtlas · Mac 与 iPhone 上的 AI 用量地图](docs/images/tokenatlas-cover.jpg)

# 今天的 Token 花在哪儿了？

TokenAtlas 把 Codex、Claude Code、Anti-Gravity 等工具的用量和剩余额度放进一张 Mac 看板。把它固定在副屏上，随时看今天用了多少。遇到一个特别亮的格子，点开就能回看那天在忙什么。

**[下载 Mac 版 · v1.17.1](https://github.com/Xzhisan/TokenAtlas/releases/download/v1.17.1/TokenAtlas-1.17.1-macOS-arm64.zip)**　·　[更新说明与校验](https://github.com/Xzhisan/TokenAtlas/releases/tag/v1.17.1)　·　[接入更多工具](work/src/Provider-API.md)　·　[查看长报样张](docs/images/tokenatlas-overview-demo.png)

![Mac 小组件示例，当日合计 3.25 亿 Token，Codex 占 56%，Anti-Gravity 占 33%，Cursor 占 11%](docs/images/dashboard-demo.png)

## 从一天，看到一次会话

上图这一天用了 **3.25 亿 Token**，其中 Codex 占 **56%**。想知道这 1.82 亿都用在哪儿？在 Mac 主窗口或副屏看板里试试这三步。

1. **选一天**。点热力图上的格子，悬停在来源扇区，查看每个模型的用量和它占全天的比例。
2. **找出高峰**。切到「会话排行」找出用量最高的会话。打开「洞察」，还可以按项目和时段回看。
3. **分开看缓存和输出**。切换柱状图旁的统计口径，看看有多少上下文被重复读取，模型又实际生成了多少内容。

## 一路用下来，留下了什么？

![成就示例，已获得 14 枚奖章，最长连续使用 112 天，下方展示其中 7 项的进度](docs/images/awards-demo.png)

第一次单日突破、连续使用一个月、同一天尝试多种模型……**20 枚成就奖章**会从已有记录里找回首次达成的那一天。高峰日会在热力图上亮起金光。想分享时，一键生成月报、年报或历史长图，图中会隐去账号、项目名和会话标题。

*以上示例均使用虚构数据。* [用量与成就怎么算](docs/usage-insights.md) · [长报文案模板](docs/usage-report-template.md)

## 开始使用

**Apple 芯片 Mac，macOS 14 或更高版本。** 解压后将 `Agent用量.app` 拖入「应用程序」。公开包采用本地签名，未经 Apple 公证。采集需要 `/usr/bin/python3`，若系统提示缺少开发者工具，请安装 Xcode 命令行工具。

首次打开「数据来源」，查看自动发现的本机记录。找不到某个工具时，可指定数据目录或[导入官方用量报表](work/src/Provider-API.md)。只统计有明确计数的 Token，积分和余额单独显示。

在多台 Mac 上开启同一 iCloud 账号的设备同步，即可切换单机或合计。iPhone 小组件把当日和累计用量放在一起，需自行构建安装。同步和分享范围见[设备与隐私](docs/usage-insights.md#设备与隐私)。

<details>
<summary>从源码构建 Mac 版</summary>

安装 Xcode、Python 3 和 Homebrew 后，在仓库根目录运行以下命令。构建产物位于 `work/build/Agent用量.app`。

```sh
brew install zstd
python3 work/deploy.py
```

</details>

<details>
<summary>配置 iPhone 和 iCloud 同步</summary>

iPhone 版需要 iOS 17+。在自己的 Apple 开发者团队配置 App Group 和 iCloud Documents 容器，两端构建时使用相同标识。将示例中的前缀换成自己的。

```sh
export TOKENATLAS_BUNDLE_PREFIX=com.yourname.TokenAtlas
export TOKENATLAS_APP_GROUP=group.com.yourname.TokenAtlas.phone
export TOKENATLAS_ICLOUD_CONTAINER=iCloud.com.yourname.TokenAtlas
python3 work/deploy.py
python3 work/make_phone_project.py
open work/phone/AgentUsagePhone.xcodeproj
```

在 Xcode 中为 iPhone App 和小组件选择团队并安装到手机。两台设备登录同一个 iCloud 云盘账号，Mac 生成快照后，即可在手机主屏添加「Agent 用量」小组件。

</details>

## 许可证

[MIT](LICENSE) · [第三方图标许可](work/src/marks/LICENSE.txt) · [Zstandard 许可](work/third-party/Zstandard-LICENSE.txt)
