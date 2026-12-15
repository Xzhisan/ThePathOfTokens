# Agent 用量 · 本地提供方接口 v1

## 本地发现与手动接入

Mac 自动检查已知的 Agent 数据目录。「数据来源」按使用日期排列已发现的工具，还支持展开「可接入的来源」手动添加记录。

| 来源 | 记录与归属 |
| --- | --- |
| Codex | 默认读取 `~/.codex`、`CODEX_HOME` 中的会话和归档，以及带精确 Token 数的桌面活动。独立账号目录可以通过「多账号…」添加。 |
| Anti-Gravity | 默认检查 `~/.gemini/antigravity/brain`、`~/.gemini/antigravity-cli/brain` 和 `~/.gemini/antigravity-ide/brain`，支持自选 `brain` 目录及统计日报 HTML 或 `latest_stats.json`。通过 Anti-Gravity 调用的 Gemini 模型归在 `anti`。 |
| Claude Code | 读取 `~/.claude/projects`、`~/.config/claude/projects` 或自定义 `CLAUDE_CONFIG_DIR`、`XDG_CONFIG_HOME` 下的项目会话 JSONL，包括有独立计量的子会话。可选配置目录、`projects`、单个项目或一份会话 JSONL。助手消息的输入、缓存创建、缓存读取和输出各计一次，来源 ID 为 `claude`。 |
| Gemini CLI | 从 `~/.gemini/tmp/<项目>/chats` 中的 JSON 或 JSONL 会话读取带有 Token 计数的响应，包括子会话。支持 `GEMINI_CLI_HOME`，也可选择配置目录、项目目录、`tmp`、`chats` 或单份会话文件。优先采用记录里的总量，输入中已包括的缓存只计一次。来源 ID 为 `gemini`，独立 Gemini App 的余额也可用该 ID 导入。 |

Codex 在「多账号…」中管理独立目录。其他来源旁的「数据位置…」可查看检测路径，也可添加本机目录或文件。Cursor 和 Devin 会检查默认配置及 `User/profiles/<配置 ID>/globalStorage` 下的数据库。Devin 也检查 Windsurf 和 Windsurf - Next 的额度缓存。可通过「数据位置…」指定数据库或目录。每个预留来源都可指定标准 JSON 文件，或包含 `<提供方 ID>.json` 的目录。Cursor 还支持官方 CSV。

从环境变量发现且已验证的 CLI 会话目录会在本机记住，之后从 Finder 启动也能继续采集。手选的路径配置保存在 Mac 的应用数据目录，文件名为 `source-paths.json`。每个来源 ID 对应一组本机路径，例如 `{"claude":["~/AgentData/Claude/projects"],"gemini":["~/AgentData/Gemini/tmp"]}`。iPhone 接收汇总快照以及各时段会话排行前五的标题、ID 和用量。会话原文、本机路径、账号标识不会出现在分享长报中。

### Herdr

Mac 源码构建版的「数据来源 → Herdr 工位用量…」默认关闭。开启后，TPT 在原有本机采集结束时读取正在运行的 Herdr。列表按实例、工作区和工位编号汇总，可切换今天、近 7 日和近 30 日（UTC+8）。编号只在对应的本机实例内有意义。「已匹配」表示工位提供了可唯一识别的会话。没有可关联的新增计量时显示长横线。

- 使用 [Herdr 0.9.5 的本地接口](https://raw.githubusercontent.com/herdrdev/herdr/v0.9.5/docs/next/website/src/content/docs/socket-api.mdx)（协议 22）。只对默认目录中的本地套接字请求 `session.snapshot`。检查目录、套接字、进程用户和程序位置。支持 `~/.local/bin`、`~/.cargo/bin`、`/opt/homebrew/bin`、`/usr/local/bin` 及其中指向实际程序的链接，忽略自定义地址、远程机器及未运行的实例。不会启动 Herdr、发送指令到工位、安装钩子或读取终端正文。接口附带的标题、路径、标签和自报数值不参与计算或保存。
- 两次采样间隔须在 120 秒以内，同一会话在两端都要唯一，实例、工作区、工位、标签页、终端和工具必须一致。只关联 TPT 原始计量新增的完整记录。Codex 需要可对账的累计差值，Antigravity CLI 需要步骤编号，Claude Code 需要新的消息计量。没有原生会话 UUID 的工位、多人共用的会话、导入的历史账单、重建索引及断线期间的消耗不做推算。
- 关联用量已包含在工具总量中。同一会话在 Herdr 以外继续使用，或在两次采样之间短暂换位，可能无法区分实际发起端。工位数字适合查看趋势，不能作为独立账单。
- Mac 应用数据目录中的 `herdr-local.json` 仅当前用户可读写。它包含本机随机密钥、经 HMAC 处理的匹配标识、维护连续性所需的时间和数字检查点、工位编号与计量汇总。每次成功处理时按 30 日窗口更新记录。此文件不进入 TPT 的 iCloud、排行、手机快照或长图。原有工具的会话排行同步规则不变。关闭并确认清除后，移除本机工位记录，原工具用量保留。

在仓库根目录构建 Mac 版后运行 `python3 -B work/verify_herdr_usage.py`，可用合成数据离线核验。无需连接真实 Herdr。

### 本机开发工具的其他存储位置

| 来源 ID | 默认位置与计量范围 |
| --- | --- |
| `opencode` | 默认读取 `~/.local/share/opencode/opencode.db`，支持 `OPENCODE_DB`、`XDG_DATA_HOME` 及手选数据库。兼容旧 `storage/message` 下的消息和步骤、SQLite 的消息及步骤，以及新版用量事件。[OpenCode CLI](https://opencode.ai/docs/cli/) |
| `kilocode` | 读取现代 Kilo CLI 与 IDE 共用的 `~/.local/share/kilo/kilo.db`，也支持 `KILO_DB` 和 `XDG_DATA_HOME`。旧 Kilo 扩展可读取下述任务文件。旧任务记录与新数据库在同一天均有实测用量时会合计。Kilo 迁移后，若旧记录已经删除且从未被 TPT 收录，复制到新版的会话文本无法补回旧 Token。[Kilo 会话存储](https://kilo.ai/docs/code-with-ai/agents/session-history) · [官方迁移代码](https://github.com/Kilo-Org/kilocode/blob/main/packages/kilo-vscode/src/legacy-migration/sessions/lib/messages.ts) |
| `cline`、`roocode`、`kilocode` | 在支持的 VS Code 系编辑器中读取 `User/globalStorage/<扩展 ID>/tasks/<任务>/ui_messages.json`，也检查 `User/profiles/<配置 ID>/globalStorage`。可手选任务目录或文件。只汇总有用量的 API 请求，未附模型 ID 的请求列作「未注明模型」。[Roo Code 消息字段](https://github.com/RooCodeInc/Roo-Code/blob/main/packages/types/src/message.ts) |
| `cline` | Cline CLI、桌面和 SDK 另支持 `~/.cline/data/sessions/<会话>/<会话>.messages.json`。可选择其他位置的会话目录或文件。[Cline 消息格式](https://github.com/cline/cline/blob/main/sdk/packages/core/docs/messages-contract-v1.md) |

### 已保存的用量文件怎么接入

打开对应来源的「数据位置…」会持续读取你选择的文件。「导入用量或额度…」用于一次性保存官方用量报表、Cursor CSV 或标准提供方 JSON。点主窗口右上角的刷新按钮可立即重新读取。以下步骤使用你已有的文件，接入过程无需把 API 密钥交给 TPT。

| 来源 ID | 文件及步骤 | 日期、用量和覆盖范围 |
| --- | --- | --- |
| `deepseek` | 在「数据位置…」选择官方 Chat Completions 或 Responses API 保存的 `.json`、`.jsonl`、`.ndjson`。 | 依据请求 ID、生成时间和 `usage.total_tokens` 计量，适用于带用量的完成响应或流式结果。选中模型 API 的记录才能统计开发者调用。[Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) · [Responses API](https://api-docs.deepseek.com/api/create-response/) |
| `hunyuan` | 在「腾讯混元 API → 数据位置…」选择逐请求响应，文件扩展名同上。 | 读取 `Response` 中的 `Id` 或 `RequestId`、`Created` 和 `Usage.TotalTokens`。模型名缺失时仍可记录已计量的总数。[腾讯混元对话 API](https://cloud.tencent.com/document/api/1729/105701) |
| `codebuddy` | 将 CodeBuddy Code CLI 的 `--output-format stream-json` 输出按 UTC+8 每天保存为一份文件，例如 `YYYY-MM-DD-codebuddy.jsonl`，在「数据位置…」选择文件。 | 读取 `usage_update` 中有用量的模型阶段，按会话、请求、阶段去重。优先用事件提供的时间，否则用文件名声明的日期。避免把跨日历史回放保存为同一天。CLI 导出和 WorkBuddy 桌面积分分开记录。[官方用量事件](https://www.codebuddy.cn/docs/cli/stream-json-turn-usage) |
| `doubao` | 从火山方舟获取 `GetInferenceUsage` 的 JSON 响应，点「导入用量或额度…」，或在「火山方舟 · 豆包 → 数据位置…」选择文件。建议按天查询并返回 `ModelName`。 | 读取 `Day` 和 `TotalTokens`，也可汇总小时数据。缺少 `ModelName` 时保留未注明模型的用量。重复导入同一天时应选覆盖完整范围的报表。Coding Plan、Agent Plan 的套餐额度有独立查询入口。[查询推理用量](https://docs.volcengine.com/docs/ark/get-inference-usage-api?lang=zh) · [套餐用量查询](https://docs.volcengine.com/docs/ark/usage-and-diagnostics?lang=zh) |
| `tokenhub` | 从腾讯云获取 `DescribeUsageRankList` JSON。查询参数使用 `Dimension=model`、`MetricType=tokens`、`ShowAll=false`、`Period=86400`，从 UTC+8 零点起查。全部分页可放在同一个 JSON 数组中。点「导入用量或额度…」或在该来源选择文件。 | 按 `Timestamps`、模型 `Key` 与 `Series.TotalToken` 计入对应日期。只按名次给出合计的 CSV 缺少逐日数值。TokenHub 可路由第三方模型，均归属 `tokenhub`。Token Plan 有独立的用量接口。[用量排行接口](https://cloud.tencent.com/document/api/1823/132340) · [平台支持范围](https://cloud.tencent.com/document/product/1823/132280) |
| `workbuddy` | WorkBuddy 桌面版可在自己的用量页查看积分。若有独立、可核实的用量，可通过提供方 JSON 导入。 | 个人套餐页和企业积分导出均以积分为单位。可将已知余额按「积分」上报，Token 图仅接收明确的 Token 计数。[个人用量](https://www.codebuddy.cn/docs/workbuddy/Usage) · [企业积分导出](https://cloud.tencent.com/document/product/1831/139899) |

开发者 API、团队账单和面向个人的聊天 App 各有自己的数据范围。豆包、元宝、DeepSeek 等消费端若只提供聊天文本或套餐读数，看板没有可核实的逐日 Token。导入云端账号报表前，应核对账号、日期、设备和已统计的客户端；编辑器与模型供应商可能记录同一次请求。

### Devin 官方团队用量

获授权的团队可用 Devin 服务密钥从 Analytics v2 获取 DOLLARS 计费策略下的逐日消费报告。查询设为 `product=agent`、`granularity=daily`、`group_by=user,model_uid`，以 `user_id` 选择对应用户。保存完整响应后运行下面的命令，再通过「导入用量或额度…」选择 `devin.json`。若响应还有下一页，请缩短日期范围，分别保存完整报表。[Devin Analytics v2 与 Token 字段](https://docs.devin.ai/desktop/accounts/api-reference/get-consumption#token-usage)

```sh
python3 work/src/devin_usage.py --user-id YOUR_DEVIN_UID --output devin.json daily-consumption.json
```

脚本只读取所选用户明确列出的输入、输出、缓存读取和缓存写入。可传入同一团队的多个完整报表文件，保留所需历史日期。只有 credits、ACU 或金额的行无法提供这些计数。本地周额度依然可以从 Devin 或 Windsurf 的缓存读取。

### GitHub Copilot 逐用户报告

组织或企业管理员可通过 Copilot usage metrics API 下载逐用户的 1 天或 28 天 NDJSON。选择一个 GitHub 登录名，从仓库根目录运行下面的命令，然后在 Mac 的「导入用量或额度…」中选择生成的 `copilot.json`。请将 `YOUR_LOGIN` 和文件名替换为自己的值。[获取报表](https://docs.github.com/en/rest/copilot/copilot-usage-metrics) · [字段与覆盖范围](https://docs.github.com/en/copilot/reference/copilot-usage-metrics/metrics-api-fields)

```sh
python3 work/src/copilot_usage.py --login YOUR_LOGIN --output copilot.json per-user.ndjson
```

脚本接受多个报表文件，读取所选账号在可识别的 Copilot 客户端中的输入和输出 Token，排除外部客户端与自带密钥（BYOK）用量。相同用户、相同日期的重复报表只计一次。同日数据相互冲突时，请保留同一统计范围的一份再转换。标准 JSON 采用完整快照，再次转换时应一并传入仍需保留的日期。GitHub 提供的是 **UTC 报表日**，无法从日总量还原到 UTC+8 的每次调用；App 沿用原始日期。

个人付费用户还可以从 GitHub 的账单页下载 **AI usage report**。其中有数据的 `input`、`output`、`cache_read`、`cache_write` 才是模型 Token 字段。个人 AI Credit 金额或请求次数保留原单位。若同一账号、同一日期同时有管理员报表与个人账单，请选一套提交。[个人用量账单](https://docs.github.com/en/copilot/how-tos/manage-and-track-spending/monitor-ai-usage) · [AI usage report 字段](https://docs.github.com/en/billing/reference/billing-reports)

转换个人 AI 用量 CSV 时加上 `--billing`。也可以传入按一个具体日期请求的个人 billing API JSON 响应。转换后的文件同样从「导入用量或额度…」导入。[个人每日 billing API](https://docs.github.com/en/rest/billing/usage#get-billing-ai-credit-usage-report-for-a-user)

```sh
python3 work/src/copilot_usage.py --billing --login YOUR_LOGIN --output copilot.json ai-usage.csv
```

### 最近使用、历史与额度

「近30天使用过」按查看设置时的 UTC+8 日期，取当天及之前 29 个自然日。「历史使用过」保留最后一次使用早于该窗口的来源。各组按最后使用日期从近到远排列，同日再按组内对应的 Token 用量排序。

换订阅、移除自选路径或清理源日志后，已经索引的用量与最近使用日期仍可查。提供方 JSON 和 Anti-Gravity 日报沿用已读的有效记录。同一路径的提供方 JSON 若被新版完整快照替换，以新版提供的日期和数值为准。历史累计覆盖这台 Mac 已采集或导入的记录，首次采集前就已删除的记录需要从仍可取得的导出补回。

| 本机能核实的记录 | 在看板上如何体现 |
| --- | --- |
| 原生记录或提供方 `days` 含正数 Token | 按记录日期进入来源用量、全期累计和最后使用日。 |
| 带日期的本地交互，例如 Cursor 的助手消息、Claude Code 或 Gemini CLI 中可识别的消息、Codex 已确认但缺少 Token 的本地生成活动 | 可更新最后使用日。只有来源补齐实际 Token 数，才增加用量。 |
| 客户端安装位置、目录、文件时间、额度或费用 | 可以帮助发现来源。额度环展示仍有效的余额。缺少使用日期时归为「已检测到，暂无使用记录」。 |
| 正在运行的受支持 macOS 图形客户端 | 另标「客户端已打开」。启动客户端、停留在窗口和后台同步都不能证明发生了模型调用。 |

GPT Work 云端会话若只有更新时间，沿用缺少计量的提示。认定这台 Mac 的最后使用日需要本地活动证据。订阅有效期请以提供方账单为准。

## 提供方 JSON

在「数据来源」中导入 JSON，或将完整快照按提供方 ID 命名，原子替换至「打开接口目录」所示文件夹。每次采集时载入。支持的 ID 有 `codex`、`anti`、`devin`、`cursor`、`claude`、`gemini`、`opencode`、`cline`、`roocode`、`kilocode`、`copilot`、`codebuddy`、`workbuddy`、`deepseek`、`hunyuan`、`tokenhub`、`doubao`、`openai`、`grok`、`kimi`、`qwen`。可将有权访问的官方用量或账单转换为下方 JSON。只有来源明确给出的 Token 数可以填入 `days`。余额、金额、积分和剩余请求次数应保留原单位。

普通输入、缓存读取和输出以来源明确提供的字段统计，其余用量在看板标为「未拆分」。会话排行按已有会话记录计算，标题来自本地标题索引。

「来源」中的 Anti-Gravity 模型明细会合并 App 和 CLI 同一生成模型的 Token。采集器按会话和步骤关联本地生成记录，核对模型标识以及输入、缓存读取、输出三项计数。生成记录暂缺时先采用会话日志中的模型名，两处都没有可核实的名称时显示「未标注」。后续取得匹配记录后，原有用量会归入对应模型，每条用量只计一次。

```json
{"version":1,"provider":"deepseek","balances":[{"id":"api-cny","title":"DeepSeek","remaining":18.55,"unit":"CNY","observedAt":"2026-12-03T22:00:00+08:00"}],"days":{"2026-12-03":{"deepseek-chat":12345}}}
```

以上仅为格式示例。每个独立额度池一个稳定 ID。共享额度池使用一条记录，多个模型独立限额时可分别上报。unit 支持 %、CNY、USD、积分、请求等；有额度上限时提供 limit，有重置时间时提供 expiresAt。没有上限的余额用虚线圆环显示。0 是可显示的测量值。未测量请省略。失效额度自动隐藏，未给失效时间的金额最多显示七天，悬停可看采集时间。

自行生成的 `days` 按 UTC+8 日期上报每个模型的绝对 Token 总数。只有官方逐日汇总而无逐请求时间时，内置转换器保留报表给出的日期。同一来源的同一天只选一套记录，避免原生用量与导出重叠。Cursor 同日优先采用官方 CSV 或已导入的用量，本地请求可补充其他日期。Codex、Anti-Gravity、Claude Code、Gemini CLI 等来源优先采用原生用量，导入可补充缺少原生记录的日期。提供方 JSON 是完整快照，更新时保留仍需展示的历史日期。不要把订阅积分、金额或上下文窗口大小填入 Token 总数。

组件默认从「下载」识别 Cursor 官方 CSV，可在「数据来源」关闭自动导入，或手动导入其他位置的文件。Cursor 官方 CSV 可以直接导入，需要 Date、Model、Total Tokens 三列。支持重叠日期的导出，重复事件自动合并。含有 Cost 美元金额时，在「数据来源」中按日汇总。Cursor 账户导出可能包括其他设备，请按想统计的范围导出。未导入的数据不会被计作零消耗。

DeepSeek 的 GET https://api.deepseek.com/user/balance 返回 balance_infos；适配器可以把每个 currency 的 total_balance 作为该币种的 remaining。不要将 API Key 写入 JSON。Devin 可使用管理员授权的账单导出，ACU 等实际单位写入余额字段；有明确 Token 数时才写入 days。

## Mac 额度刷新

额度环下沿是该来源的采样时间，多账号显示最早的有效采样。主窗口、副屏的刷新按钮会立即向官方来源查询。Codex 通过本机已登录的 CLI 查询额度，用工作区和用户的匿名组合匹配会话账号。Antigravity 使用 `agy usage --json`。本机 token 统计先发布，各来源的额度分别在返回后更新。查询失败时保留仍有效的上次读数并显示原因，窗口到期后隐藏。主窗口或副屏卡片可见时 Antigravity 自动查询至少间隔一分钟，Codex 官方查询至少间隔五分钟。失败后自动重试间隔最多五分钟。

Mac 后台约每分钟读取本机用量记录及已有额度样本。看板数据改变时，App 会请求 macOS 更新原生桌面小组件。小组件还会每隔 15 分钟请求重新读取，具体显示时间由系统调度。点小组件右下角的用量时间可直接读取最近采样。后台的官方额度查询与 iPhone 同步仍按小时运行。

## 自托管排行榜

组件默认关闭分享。在各自的 Mac 上打开「排行榜」，填入同一服务的 HTTPS 地址和昵称，点「同意分享并加入」。副屏右键也可打开。参与者可以看到前十名与自己的名次，分数相同并列，每天 UTC+8 零点换榜。公开榜单采用客户端自报的统计，每次安装有独立身份。退出会停止提交并请求服务删除记录，离线时下次采集重试。

服务端使用 Python 3.9 及以上版本的标准库。将本目录的 community.py 复制到自己的服务器，用 python3 community.py serve --db leaderboard.sqlite3 启动。默认监听 127.0.0.1:8790，同机可以用 http://127.0.0.1:8790 测试。多人使用时需配置一个 HTTPS 反向代理和访问频率限制。服务不验证厂商账单或每人唯一身份，适合自愿参与者之间比较。

## Codex 多账号额度

在设置里可切换分段圆弧、活动圆环、横向血条。分段圆弧按当前有有效额度读数的账号数均分圆周。一个账号用整圈，两个账号各占半圈，三个账号各占 120°。相邻账号之间留有细缝，单账号满额时整圈闭合。活动圆环每个账号一圈，横向血条每个账号一条。账号颜色固定，亮段长度表示该账号的剩余百分比。环顶显示各有效账号剩余百分比之和，悬停可查看账号、用量窗口、记录和重置时间。每个账号满额都计 100%。在设置中可以为本机识别的账号手动标注套餐。普通账号保留原色，200 美元档单金，500 美元及以上档双金。套餐标记随账号保存，同步至 iPhone。

组件读取近七天账号限定的 Codex 会话记录，用创建者及账号的组合标识去重，本地索引保留其摘要。周额度优先，只有其他周期的账号单独按周期分组。过期读数等新记录出现后再显示。未标注账号归属的旧日志只提供单管参考。多开窗口与重复导入同一会话不会增加血量或 Token。同一默认目录自动识别，独立 CODEX_HOME 在「数据来源 → Codex → 多账号」添加。此页的双账号和三账号试算使用示例值。
