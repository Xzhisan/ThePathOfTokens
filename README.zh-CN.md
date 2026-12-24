<p align="center">
  <img src="docs/assets/tpt-cover.jpg" alt="The Path of Tokens（TPT）· Mac 与 iPhone 上的 AI Token 用量看板" width="100%" />
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> · <a href="https://xzhisan.github.io/ThePathOfTokens/zh/">项目官网</a> · <a href="https://github.com/Xzhisan/ThePathOfTokens/releases/latest">下载 Mac 版</a> · <a href="work/src/Provider-API.md">接入更多工具</a>
</p>

<p align="center">
  <a href="https://github.com/Xzhisan/ThePathOfTokens/releases/tag/v1.20.0"><img src="https://img.shields.io/badge/版本-v1.20.0-d4af37?style=flat-square" alt="版本 v1.20.0" /></a>
  <img src="https://img.shields.io/badge/平台-macOS%2014%2B%20%7C%20iOS%2017%2B-000000?style=flat-square&logo=apple" alt="支持 macOS 14+ 与 iOS 17+" />
  <img src="https://img.shields.io/badge/技术栈-SwiftUI%20%26%20WidgetKit-F05138?style=flat-square&logo=swift&logoColor=white" alt="原生 SwiftUI 与 WidgetKit" />
  <img src="https://img.shields.io/badge/隐私-100%25%20本地采集%20%C2%B7%20无需%20API%20Key-16a34a?style=flat-square" alt="纯本地运行，无需 API Key" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/许可证-MIT-blue?style=flat-square" alt="MIT 许可证" /></a>
</p>

# The Path of Tokens (TPT) — Mac 与 iPhone 上的原生 AI Token 用量看板

> **今天的 Token 花在哪儿了？**<br>
> **The Path of Tokens（TPT）**（`Xzhisan/ThePathOfTokens`）是一款开源、**在本机解析用量的 SwiftUI macOS 看板与 iPhone WidgetKit 小组件**。无需交出 API Key 或搭建代理，就能把 **Codex、Claude Code、Antigravity（Anti-Gravity）、Cursor、Gemini CLI、Cline、Roo Code、Kilo Code、OpenCode、Devin、Windsurf、GitHub Copilot、DeepSeek** 等 **21 款 AI 工具与模型平台**的用量和剩余额度放进一张 Mac 看板。把它固定在副屏上，随时看今天用了多少；遇到一个特别亮的格子，点开就能回看那天在忙什么。

**[下载 Mac 版 · v1.20.0](https://github.com/Xzhisan/ThePathOfTokens/releases/download/v1.20.0/ThePathOfTokens-1.20.0-macOS-arm64.zip)** · [更新说明与校验](https://github.com/Xzhisan/ThePathOfTokens/releases/tag/v1.20.0) · [接入更多工具](work/src/Provider-API.md) · [查看长报样张](docs/assets/tpt-overview.png) · [个人版功能预览](https://xzhisan.github.io/ThePathOfTokens/zh/#preview)

**Mac 1.20.0（59）** 支持分开查看 Claude Code 配置目录中的用量，独立目录须手动启用。可分别检查输入、缓存写入、缓存读取和输出。Codex 总量包含缓存读取。在「数据来源」查看 Codex 的本机会话索引进度。点「多账号…」可添加其他 CODEX_HOME 目录，包含会话和归档。只有云端活动、缺少本机计量的会话无法补算。官方周额度单独显示，不能用百分比反推 Token。

![TPT Mac 小组件与看板示例，当日合计 3.25 亿 Token，Codex 占 56%，Antigravity 占 33%，Cursor 占 11%](docs/images/dashboard-demo.png)

---

## 已支持的 21 款 AI 编程工具与模型平台

TPT 只将来源明确计数的 Token 计入用量图表；积分、余额、剩余请求次数保留原单位单独展示。

| 分类 | 支持的工具 / 平台 | 数据接入方式 |
| :--- | :--- | :--- |
| **本地 AI 编程 Agent** | **Codex**（含多账号与 GPT Work）、**Claude Code**、**Antigravity / Anti-Gravity**、**Gemini CLI**、**OpenCode**、**CodeBuddy CLI** | 自动发现本机日志（`~/.codex`、`~/.claude/projects`、`~/.gemini/antigravity/brain`、`~/.gemini/tmp`、`opencode.db` 等） |
| **AI IDE 与插件** | **Cursor**、**Cline**（IDE / CLI / 桌面 / SDK）、**Roo Code**、**Kilo Code**（CLI 与 IDE）、**Devin**、**Windsurf / Windsurf - Next**、**GitHub Copilot**、**WorkBuddy** | 读取本地存储（`globalStorage`、`ui_messages.json`、`kilo.db`）、额度缓存、Cursor CSV 或官方报表转换 |
| **模型平台与 API** | **OpenAI**、**DeepSeek**、**Grok**、**Kimi**、**Qwen**、**豆包（火山方舟）**、**腾讯混元**、**腾讯云 TokenHub** | 导入已保存的 API 响应日志（`.json` / `.jsonl` / `.ndjson`）、官方账单或标准 [提供方 JSON v1](work/src/Provider-API.md) |

> 完整目录路径、环境变量与 Devin / GitHub Copilot 内置转换脚本见 [Provider-API.md](work/src/Provider-API.md)。

---

## 从一天，看到一次会话

上图这一天用了 **3.25 亿 Token**，其中 Codex 占 **56%**。想知道这 1.82 亿都用在哪儿？在 Mac 主窗口或副屏看板里试试这三步：

1. **选一天**。点热力图上的格子，悬停在来源扇区，查看每个模型的用量和它占全天的比例。
2. **找出高峰**。切到「会话排行」找出用量最高的会话。打开「洞察」，还可以按项目工作区、24 小时时段、额度续航和自填单价估算的 API 等值金额回看。
3. **分开看缓存和输出**。切换柱状图旁的统计口径（总量 / 非缓存输入+输出 / 仅输出 / 缓存读取 / 计量次数），看看有多少上下文被重复读取，模型又实际生成了多少内容。

---

## 一路用下来，留下了什么？

<p align="center">
  <img src="docs/images/gold-days.gif" alt="TPT 高峰日金光热力图动画示例" width="88%" />
</p>

![TPT 成就示例，已获得 14 枚奖章，最长连续使用 112 天，下方展示其中 7 项的进度](docs/images/awards-demo.png)

在公开版 v1.20.0 中，第一次单日突破、连续使用一个月、同一天尝试多种模型……**20 枚成就奖章**会从已有历史记录里找回首次达成的那一天。单日满 **15 亿 Token** 亮起纯金色，满 **20 亿**再加流动光泽和金边。想分享时，一键生成月报、年报或历史长图，图中会自动隐去账号、项目名和会话标题。

*以上示例均使用虚构数据。* [用量与成就怎么算](docs/usage-insights.md) · [长报文案模板](docs/usage-report-template.md)

---

## 个人版功能预览

以下功能已在个人版实现。公开版 **v1.20.0** 包含 20 枚奖章和预设长图。

- **32 枚奖章，14 枚可重复获得。** 点开奖章可以查看获得次数、首次、最近和历次获奖日期。连续使用 14 天能拿到两次「一周不落」。单日奖章每天各计一次，「勤奋月」要求当月活跃满 20 天，「完美月份」要求当月每天都有用量。按 UTC+8 从历史记录回算，重复同步不会多算。
- **iPhone Duo 展开双栏。** 横竖屏下，左栏显示近 14 天趋势和近 7 天来源占比，右栏显示奖章、额度和同步状态。洞察页把近 28 天日历与时段分布放在一起。奖章墙随可用宽度调整列数，宽屏下每组 8 枚可排成一行。收起屏幕或调大字号后，首页和洞察页会切回单栏。
- **自选长图。** 历史总览可从 9 项中多选，包括热力图、奖章与次数、模型排行和 Token 构成。月报和年报多出第 10 项「模型变化与成本估算」，只估算已定价部分。跨月连续奖章按实际获奖日计入当期。预览后可将宽 1080 像素、高度自适应的 PNG 存到相册或文件。原有标准版和 10 种单项图仍可用。

---

## 与常见 Token 统计方案的对比

| 能力维度 | **TPT**（`Xzhisan/ThePathOfTokens`） | 终端 Statusline / CLI 工具 | 云端 API 代理 / 网关 |
| :--- | :---: | :---: | :---: |
| 原生 SwiftUI Mac 看板与副屏常驻 | 支持 | 不支持（仅终端） | 网页查看 |
| 原生 iPhone WidgetKit 主屏小组件 | 支持 | 不支持 | 极少支持 |
| 跨工具统一统计（21 款 Agent / IDE / API） | 支持 | 通常仅单工具 | 仅经代理的 API |
| 零 API Key、零流量劫持（纯本地解析） | 支持 | 支持 | 需接管流量或密钥 |
| 缓存读取 vs 实际输出口径切换 | 支持 | 部分支持 | 视平台而定 |
| 多台 Mac 私人 iCloud 云盘同步 | 支持 | 不支持 | 需云端账号 |
| 历史成就奖章 + 去敏年度/月度长报 | 支持 | 不支持 | 不支持 |

---

## 开始使用

**Apple 芯片 Mac，macOS 14 或更高版本。** 解压后将 `Agent用量.app` 拖入「应用程序」。公开包采用本地签名，未经 Apple 公证（首次打开可在「系统设置 → 隐私与安全性」放行）。采集需要 `/usr/bin/python3`，若系统提示缺少开发者工具，请安装 Xcode 命令行工具。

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
# 已经装过旧版时，请沿用原来的三项标识。
export TOKENATLAS_BUNDLE_PREFIX=com.yourname.TokenAtlas
export TOKENATLAS_APP_GROUP=group.com.yourname.TokenAtlas.phone
export TOKENATLAS_ICLOUD_CONTAINER=iCloud.com.yourname.TokenAtlas
python3 work/deploy.py
python3 work/make_phone_project.py
open work/phone/AgentUsagePhone.xcodeproj
```

在 Xcode 中为 iPhone App 和小组件选择团队并安装到手机。两台设备登录同一个 iCloud 云盘账号，Mac 生成快照后，即可在手机主屏添加「Agent 用量」小组件。

</details>

---

## 常见问题（FAQ）

<details>
<summary><strong>使用 TPT 需要把我的 OpenAI / Claude / DeepSeek API Key 交给它吗？</strong></summary>

不需要。TPT 只读取你本机已有工具生成的会话日志（或你手动导入的官方用量报表），全程无需提供任何 API Key，也不会拦截你的模型请求。

</details>

<details>
<summary><strong>开启多设备同步或导出年度长报时，会不会泄露代码或项目名？</strong></summary>

开启 iCloud 云盘同步后，多台 Mac 会共享按日汇总的来源和模型用量。iPhone 快照还可能包含时段汇总、排行中的会话标题和会话标识。目录路径、项目别名和模型单价留在 Mac 本机。分享长图会隐去账号标识、项目名和会话标题。详见 [设备与隐私](docs/usage-insights.md#设备与隐私)。

</details>

<details>
<summary><strong>如何统计第二个 Claude Code 配置的用量？</strong></summary>

在 Mac 打开「数据来源 → Claude → 数据位置」，核对提示的 projects 目录，点「启用此目录」。没有提示时用「添加位置」选取目录。共用目录的账号只能看合计，跨目录的同一消息 ID 只计一次。配置名和路径仅保存在本机。

</details>

---

## 许可证

[MIT](LICENSE) · [第三方图标许可](work/src/marks/LICENSE.txt) · [Zstandard 许可](work/third-party/Zstandard-LICENSE.txt)
