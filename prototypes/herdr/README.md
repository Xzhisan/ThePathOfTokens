# Herdr 协作洞察 · TPT prototype

An offline prototype for attributing existing TPT usage to Herdr workspaces and panes. It uses synthetic data and runs independently of the shipping apps. Download [Herdr.html](preview/Herdr.html) with **Download raw file** and open it locally. The interactive demo is in Chinese.

这是一个独立的用量分析原型。页面只使用模拟数据，不连接 Herdr、个人用量数据库或 iCloud。这个分支没有把功能接入正式版。

![Herdr 协作洞察，展示近七天用量、工具分布和八个工位的排行](preview/duo.png)

## 试用

在 GitHub 打开 [Herdr.html](preview/Herdr.html)，点击 **Download raw file**，用浏览器打开下载的单个文件。也可直接查看 [SwiftUI 小窗预览](preview/mac.png)。

- 在「日常协作」切换工作室、时段或工具。点柱形查看某天，点工位查看工具分布。
- 切到「工位交接」，点「核对明细」。30 万 Token 中有 12 万能归到工位，占 40%。重叠期间和观察中断时的消耗仍留在 TPT 总量中。
- 「首次连接」和「暂无记录」展示证据不足的状态。样本的今日固定为 2026 年 12 月 14 日，按 UTC+8 划分日期。

## 如何归属

原型用已有计量事件计算工位用量，保持 TPT 每天、每个来源的总量不变。圆环以当前时段的 TPT 总量为分母。工位排行中的百分比以筛选后的关联用量为分母。

两次连续观察必须属于同一个 Herdr 运行实例，且工作室、工位、终端、工具和会话 ID 均保持一致。只关联两次观察之间的新增计量事件，区间左开右闭。原型暂用 120 秒作为最大观察间隔。

同一工具下的稳定事件键用于去重。同键数据冲突、同会话多工位、观察中断和工位切换时，相关用量不分配给工位。若事件合计超过某日某工具的原始用量，暂停该工具当天的归属计算。

同一会话可能同时在其他终端运行，两次观察不能证明每次调用的发起端。因此这里称为「关联用量」。真实工位的会话标识覆盖率、跨进程重启后去重和断线恢复仍需实测。

## 构建与测试

在仓库根目录运行下列命令。生成页面和运行单元测试只需 Python 3.9 或更高版本。

```sh
cd prototypes/herdr
python3 -B build.py
python3 -B -m unittest discover -s tests -v
cmp build/Herdr.html preview/Herdr.html
```

`src/herdr_lab.py` 实现内存中的归属计算。`src/sample.py` 生成四个场景，网页与原生卡片共用 `fixtures/demo.json`。发布的汇总样本只保留日期、总量、工作室别名、工位、工具和关联用量。修改页面或样本后，用生成的 `build/Herdr.html` 更新 `preview/Herdr.html`。

在 Apple Silicon Mac 上使用 Xcode 验证原生汇总、卡片渲染和 WebKit 交互。以下命令均在 `prototypes/herdr` 内运行。

```sh
mkdir -p build proof
xcrun swiftc -target arm64-apple-macos14.0 -parse-as-library native/HerdrSummary.swift native/HerdrCard.swift native/Proof.swift -o build/offline-card
build/offline-card
xcrun --sdk iphonesimulator swiftc -target arm64-apple-ios17.0-simulator -typecheck native/HerdrSummary.swift native/HerdrCard.swift
xcrun swiftc -target arm64-apple-macos14.0 -parse-as-library tests/WebKitCheck.swift -o build/web-check
build/web-check
```

已安装 Node、Playwright 和 Chromium 时，可运行 `node tests/visual.cjs`。环境变量 `CHROME` 可指定浏览器可执行文件。新生成的本地预览与检查输出位于 `proof/`。

### 可选的采集器对照

使用来自 [v1.17.1 发布页](https://github.com/Xzhisan/ThePathOfTokens/releases/tag/v1.17.1) 并校验过的 macOS 应用包和 Herdr 0.9.5。将环境变量 `TPT_APP` 设为应用包路径。测试会在临时目录运行采集器副本，请仅使用可信的应用包。

```sh
herdr api schema --json > build/schema.json
python3 -B tests/bridge.py "$TPT_APP" build/schema.json
```

对照测试使用 Herdr 协议 22 的字段定义及 Codex、Antigravity CLI、Claude Code 的合成记录。两次扫描的原始总量均为 1,005 Token，其中 840 归到工位，100 发生在接入前，65 未匹配。重复回放不增加用量。
