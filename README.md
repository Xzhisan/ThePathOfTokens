<p align="center">
  <img src="docs/assets/tpt-cover.jpg" alt="The Path of Tokens (TPT) — Native macOS and iOS AI coding token usage dashboard and widget" width="100%" />
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="https://xzhisan.github.io/ThePathOfTokens/">Website</a> · <a href="https://github.com/Xzhisan/ThePathOfTokens/releases/latest">Download macOS App</a> · <a href="work/src/Provider-API.md">Provider API</a>
</p>

<p align="center">
  <a href="https://github.com/Xzhisan/ThePathOfTokens/releases/tag/v1.17.1"><img src="https://img.shields.io/badge/release-v1.17.1-d4af37?style=flat-square" alt="Release v1.17.1" /></a>
  <img src="https://img.shields.io/badge/platform-macOS%2014%2B%20%7C%20iOS%2017%2B-000000?style=flat-square&logo=apple" alt="macOS 14+ and iOS 17+" />
  <img src="https://img.shields.io/badge/built%20with-SwiftUI%20%26%20WidgetKit-F05138?style=flat-square&logo=swift&logoColor=white" alt="Built with SwiftUI and WidgetKit" />
  <img src="https://img.shields.io/badge/privacy-100%25%20local%20%C2%B7%20no%20API%20keys-16a34a?style=flat-square" alt="100% local, no API keys required" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License" /></a>
</p>

# The Path of Tokens (TPT) — Native macOS & iOS AI Token Usage Dashboard

> **Where did today's tokens go?**<br>
> **The Path of Tokens (TPT)** (`Xzhisan/ThePathOfTokens`) is an open-source, **100% local SwiftUI macOS dashboard and iOS WidgetKit app** that tracks AI coding token usage, cache vs. output breakdown, remaining quotas, and session insights across **21 AI coding tools and model providers** — including **Codex, Claude Code, Antigravity (Anti-Gravity), Cursor, Gemini CLI, Cline, Roo Code, Kilo Code, OpenCode, Devin, Windsurf, GitHub Copilot, and DeepSeek** — without ever asking for your API keys or routing traffic through a proxy.

**[Download macOS App · v1.17.1 (Apple Silicon)](https://github.com/Xzhisan/ThePathOfTokens/releases/download/v1.17.1/TokenAtlas-1.17.1-macOS-arm64.zip)** · [Release Notes & SHA-256](https://github.com/Xzhisan/ThePathOfTokens/releases/tag/v1.17.1) · [Connect More Tools](work/src/Provider-API.md) · [View Annual Report Demo](docs/assets/tpt-overview.png) · [Private build preview](https://xzhisan.github.io/ThePathOfTokens/#preview)

![TPT macOS widget and dashboard showing 325M daily tokens split across Codex 56%, Antigravity 33%, and Cursor 11%](docs/images/dashboard-demo.png)

---

## Why TPT?

Most AI coding tools scatter logs across local JSONL files, SQLite databases, IDE extensions, and billing CSVs. TPT unifies them into a single native Apple Silicon dashboard you can pin to a secondary display or glance at on your iPhone Home Screen.

- **Zero API Keys & Zero Proxy** — Automatically discovers local session logs on your Mac or imports official usage reports. TPT processes usage logs on your Mac. Multi-device sync is optional.
- **21 Supported AI Tools & Providers** — Tracks CLI agents, AI IDEs, VS Code extensions, and API usage reports in one unified timeline.
- **Cache vs. Output Clarity** — Switch metrics between **Total Tokens**, **Uncached Input + Output**, **Output Only**, **Cache Read**, and **Metered Events** so repeated context reads never distort real generation volume.
- **Deep Usage Insights** — Inspect daily anomalies against your 14-day active median, rank top sessions, group usage by project/workspace, view 7×24 time-of-day heatmaps, estimate quota runway, and calculate API-equivalent cost using custom per-model pricing.
- **Gold Peak Days, 20 Achievements & Privacy-Safe Posters** — Days with **1.5B tokens or more** glow solid gold (and **2B+** add an animated sheen). Unlock **20 retroactive badges** and export monthly, annual, or lifetime shareable posters with accounts, project names, and session titles automatically redacted.
- **Multi-Mac iCloud Sync & iPhone WidgetKit** — Merge stats across multiple Macs via your private iCloud Drive and pin daily + cumulative totals to your iPhone Home Screen.

---

## Supported AI Coding Tools & Providers (21 Total)

TPT only counts verified token numbers in token charts — credits, balances, and request quotas are displayed separately in their original units.

| Category | Supported Tools / Providers | How TPT Reads Data |
| :--- | :--- | :--- |
| **Local AI Coding Agents** | **Codex** (incl. multi-account & GPT Work), **Claude Code**, **Antigravity / Anti-Gravity**, **Gemini CLI**, **OpenCode**, **CodeBuddy CLI** | Auto-discovers local logs (`~/.codex`, `~/.claude/projects`, `~/.gemini/antigravity/brain`, `~/.gemini/tmp`, `opencode.db`, stream JSONL) |
| **AI IDEs & Extensions** | **Cursor**, **Cline** (IDE / CLI / Desktop / SDK), **Roo Code**, **Kilo Code** (CLI & IDE), **Devin**, **Windsurf / Windsurf - Next**, **GitHub Copilot**, **WorkBuddy** | Reads local IDE/extension storage (`globalStorage`, `ui_messages.json`, `kilo.db`), quota caches, Cursor CSV, or official reports via built-in converters |
| **Model Platforms & APIs** | **OpenAI**, **DeepSeek**, **Grok**, **Kimi**, **Qwen**, **Doubao (Volcengine Ark)**, **Tencent Hunyuan**, **Tencent TokenHub** | Imports saved API response logs (`.json` / `.jsonl` / `.ndjson`), official usage exports, or standard [Provider JSON v1](work/src/Provider-API.md) |

> See [Provider-API.md](work/src/Provider-API.md) for exact file paths, environment variables (`CODEX_HOME`, `CLAUDE_CONFIG_DIR`, `GEMINI_CLI_HOME`, `OPENCODE_DB`, `KILO_DB`), and built-in scripts for Devin Analytics v2 and GitHub Copilot usage reports.

---

## From a Single Day to a Single Session

In the dashboard above, one day consumed **325M tokens** (with **Codex** accounting for **56%**). Tracing where those tokens went takes three steps:

1. **Pick any day on the heatmap** — Hover over provider slices to see per-model token counts and share of the day.
2. **Drill into spikes** — Switch to **Session Ranking** to locate the heaviest sessions, or open **Insights** to break down usage by project workspace, hour of day, and quota runway.
3. **Separate cache from generation** — Toggle the metric selector next to the 14-day bar chart to compare cached context reads against uncached input and output tokens.

---

## Achievements, Gold Peak Days & Shareable Posters

<p align="center">
  <img src="docs/images/gold-days.gif" alt="TPT animated gold glow on high-volume peak token days" width="88%" />
</p>

![TPT achievements view showing 14 unlocked badges, 112-day longest streak, and progress bars](docs/images/awards-demo.png)

- **20 Achievement Badges in v1.17.1** across four tracks — *Cumulative Milestones* (100M to 100B), *Single-Day Breakthroughs* (500M to 2B), *Usage Streaks* (7 to 180 days & full calendar month), and *Multi-Tool Exploration* — automatically backfilled from your historical logs with exact first-achieved dates.
- **One-Click Monthly, Annual & Lifetime Reports** — Export crisp summary posters ([view sample](docs/assets/tpt-overview.png)). Account identifiers, local paths, project names, and session titles are stripped automatically before export.

*All screenshots use synthetic demo data.* See [Usage Insights & Achievement Rules](docs/usage-insights.md) and [Report Templates](docs/usage-report-template.md).

---

## Preview of v1.17.2 (build 52)

These features are in a private build. The public **v1.17.1** release has 20 badges and preset reports.

- **32 badges, 14 repeatable.** Open a badge to see the count, first and latest dates, and each time you earned it. A 14-day streak earns the seven-day badge twice. Daily badges count once per qualifying day. Two monthly badges reward 20 active days or a full calendar month. Totals are recalculated from history in UTC+8, so syncing the same records again adds no extra awards.
- **iPhone Duo.** Unfold the screen to see the dashboard and Insights in two columns in portrait or landscape. The left column shows a 14-day trend and a seven-day source breakdown. The right shows badges, quotas and sync status. In Insights, compare the 28-day calendar with hourly activity. The badge grid adapts to the available width. Narrow screens and larger text use a single-column view.
- **Custom PNG reports.** Combine any of nine sections for an all-time report, including the heatmap, badge counts, model rankings and token breakdown. Monthly and annual reports add a tenth section for model changes and estimated costs where prices are available. Awards appear on the dates earned, including streaks that began before the selected period. Preview the 1080-pixel-wide image and save it to Photos or Files. The standard report and ten individual charts remain available.

---

## How TPT Compares

| Feature | **TPT** (`Xzhisan/ThePathOfTokens`) | CLI Statusline / Terminal Monitors | Cloud API Proxies / Gateways |
| :--- | :---: | :---: | :---: |
| Native macOS SwiftUI Dashboard & Secondary-Screen Pin | Yes | No (terminal only) | Web browser |
| Native iPhone WidgetKit Home Screen Widget | Yes | No | Rarely |
| Multi-Tool Unified Tracking (21 agents, IDEs & APIs) | Yes | Usually 1 tool | Only proxied API calls |
| Zero API Keys & Zero Traffic Interception | Yes (100% local logs) | Yes | No (requires routing/keys) |
| Cache Read vs. Output Metric Switching | Yes | Partial | Varies |
| Multi-Mac Sync via Private iCloud Drive | Yes | No | Cloud account required |
| Retroactive Achievements & Privacy-Safe Annual Posters | Yes | No | No |

---

## Quick Start

### Option 1: Download Prebuilt macOS App (Recommended)

**Requirements:** Apple Silicon Mac (`arm64`), **macOS 14 or later**, and `/usr/bin/python3` (install Xcode Command Line Tools if prompted).

1. Download [`TokenAtlas-1.17.1-macOS-arm64.zip`](https://github.com/Xzhisan/ThePathOfTokens/releases/download/v1.17.1/TokenAtlas-1.17.1-macOS-arm64.zip) (optional: verify integrity with [`SHA256SUMS.txt`](https://github.com/Xzhisan/ThePathOfTokens/releases/download/v1.17.1/SHA256SUMS.txt) via `shasum -a 256 -c SHA256SUMS.txt`).
2. Unzip and drag `Agent用量.app` into `/Applications`.
   > **Note on macOS Gatekeeper:** The public release uses a local ad-hoc signature and is not Apple-notarized. Right-click → **Open** (or allow it in **System Settings → Privacy & Security**) on first launch.
3. Open **Data Sources** to review auto-discovered local AI tools, add custom directories, or import official CSV/JSON usage reports.

### Option 2: Build macOS App from Source

**Herdr pane usage (Mac, experimental)** is available in this branch's source build. Open **Data Sources → Herdr 工位用量…** and turn on local tracking. TPT groups newly metered usage by workspace and pane when two consecutive samples agree. This adds no tokens to your totals. The feature is off by default and keeps its own records on this Mac. [Matching rules and limitations](work/src/Provider-API.md#herdr)

<details>
<summary>Build instructions (Xcode + Python 3 + Homebrew)</summary>

Run from the repository root. The compiled app is output to `work/build/Agent用量.app`:

```sh
brew install zstd
python3 work/deploy.py
```

</details>

### Option 3: Build iPhone App & iCloud Multi-Device Sync

<details>
<summary>Configure iOS 17+ WidgetKit & iCloud Drive sync</summary>

The iPhone companion app and WidgetKit widget require **iOS 17+** and your own Apple Developer team with matching App Group and iCloud Documents container identifiers on both Mac and iPhone:

```sh
# For an existing installation, keep the same three identifiers.
export TOKENATLAS_BUNDLE_PREFIX=com.yourname.TokenAtlas
export TOKENATLAS_APP_GROUP=group.com.yourname.TokenAtlas.phone
export TOKENATLAS_ICLOUD_CONTAINER=iCloud.com.yourname.TokenAtlas
python3 work/deploy.py
python3 work/make_phone_project.py
open work/phone/AgentUsagePhone.xcodeproj
```

Select your Apple Developer team in Xcode for both the iPhone app and Widget Extension targets, install to your iPhone, and sign into the same iCloud Drive account on Mac and iPhone. Once Mac writes a snapshot, add the **Agent 用量** widget to your iPhone Home Screen.

</details>

---

## Frequently Asked Questions (FAQ)

<details>
<summary><strong>Does TPT need my OpenAI, Anthropic, or Gemini API keys?</strong></summary>

No. TPT reads local session files already stored on your Mac by tools like Codex, Claude Code, Antigravity, Gemini CLI, Cursor, Cline, and OpenCode, or lets you import official usage CSV/JSON exports. No API keys are requested or stored.

</details>

<details>
<summary><strong>What data leaves my Mac if I enable iCloud sync or export a report?</strong></summary>

Optional iCloud Drive sync shares daily source and model totals between your Macs. The iPhone snapshot can also include hourly totals and the titles and IDs of ranked sessions. Local paths, project aliases and custom model prices stay on your Mac. Shared posters omit account IDs, project names and session titles. See [Device & Privacy](docs/usage-insights.md#设备与隐私).

</details>

<details>
<summary><strong>Why does the v1.17.1 download still say TokenAtlas?</strong></summary>

The Path of Tokens (TPT) is the new name of the macOS and iPhone project previously published by Xzhisan as TokenAtlas. The v1.17.1 ZIP and checksum are unchanged. New builds from this repository use TPT on exported reports. On your devices, look for Agent 用量.

</details>

<details>
<summary><strong>How does TPT avoid double-counting when I import official reports?</strong></summary>

TPT picks one authoritative record per source per day. Native local logs take priority for Codex, Antigravity, Claude Code, and Gemini CLI (imports only fill missing dates), while official CSV/imported reports take priority for Cursor. See [Provider-API.md](work/src/Provider-API.md) for full deduplication rules.

</details>

---

## Documentation & License

- [Provider API & Local Discovery Paths (v1)](work/src/Provider-API.md)
- [Usage Insights, Metrics, Achievements & Privacy](docs/usage-insights.md)
- [Annual & Monthly Report Copy Templates](docs/usage-report-template.md)
- License: [MIT](LICENSE) · [Third-Party Marks License](work/src/marks/LICENSE.txt) · [Zstandard License](work/third-party/Zstandard-LICENSE.txt)
