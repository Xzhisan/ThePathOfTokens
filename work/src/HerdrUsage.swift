import Foundation
import SwiftUI

// Host only. This is never part of Snapshot, a cloud archive, or a poster.
struct HerdrReport: Decodable, Sendable {
    enum Phase: String, Decodable {
        case waiting, ready, offline, unmatched, interrupted, limited
    }
    enum Tool: String, Decodable {
        case codex, cli, claude
        var title: String {
            switch self {
            case .codex: "Codex"
            case .cli: "Antigravity CLI"
            case .claude: "Claude Code"
            }
        }
    }
    struct Entry: Decodable {
        let day: String
        let instance, workspace, pane: Int
        let tool: Tool
        let tokens: Int64
    }
    struct Seat: Hashable {
        let instance, workspace, pane: Int
        var label: String {
            let prefix = instance == 0 ? "默认" : "实例 \(instance)"
            return "\(prefix) · W\(workspace) · P\(pane)"
        }
    }
    struct Row: Identifiable {
        let id: Seat
        var meters: [Tool: Int64] = [:]
        var tokens: Int64 { meters.values.reduce(0, +) }
    }
    let enabled: Bool
    let phase: Phase?
    let updated: Int64?
    let matched, agents: Int?
    let rows: [Entry]?

    func ranking(days: Int, now: Date) -> [Row] {
        guard enabled, [1, 7, 30].contains(days), let rows, rows.count <= 4096 else { return [] }
        let start = Calendar8.key(Calendar8.day(now, 1 - days))
        let today = Calendar8.key(now)
        var grouped = [Seat: Row]()
        var total: Int64 = 0
        for row in rows where row.day >= start && row.day <= today {
            guard Calendar8.validDay(row.day, through: today), (0..<512).contains(row.instance),
                  (1...999999).contains(row.workspace), (1...999999).contains(row.pane),
                  row.tokens > 0, row.tokens <= 9_007_199_254_740_991 - total else { return [] }
            let seat = Seat(instance: row.instance, workspace: row.workspace, pane: row.pane)
            grouped[seat, default: Row(id: seat)].meters[row.tool, default: 0] += row.tokens
            total += row.tokens
        }
        return grouped.values.sorted {
            if $0.tokens != $1.tokens { return $0.tokens > $1.tokens }
            return ($0.id.instance, $0.id.workspace, $0.id.pane) < ($1.id.instance, $1.id.workspace, $1.id.pane)
        }
    }

    func message(at now: Date) -> String {
        if let updated, updated > 0, abs(now.timeIntervalSince1970 - Double(updated)/1000) > 120 {
            return "上次采样已过期，等待本机刷新。"
        }
        switch phase {
        case .ready: return "仅统计连续匹配期间的新增用量。"
        case .offline: return "没有连接到本机 Herdr，已暂停关联。"
        case .unmatched: return "暂无可唯一匹配的会话。"
        case .interrupted: return "采样中断，待连续两次核对后恢复。"
        case .limited: return "有冲突或超出计量上限的记录，已跳过。"
        case .waiting, nil: return "等待连续两次本机采样，通常需要一到两分钟。"
        }
    }
}

private enum HerdrAction: String, Sendable {
    case status, enable, disable

    func run() -> HerdrReport? {
        guard let script = Bundle.main.url(forResource: "herdr_usage", withExtension: "py") else { return nil }
        let task = Process()
        task.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        task.arguments = ["-I", "-B", script.path, rawValue, Snapshot.base.path]
        task.standardInput = FileHandle.nullDevice
        task.standardError = FileHandle.nullDevice
        let output = Pipe()
        task.standardOutput = output
        do {
            try task.run()
            let bytes = output.fileHandleForReading.readDataToEndOfFile()
            task.waitUntilExit()
            guard task.terminationStatus == 0, bytes.count <= 1_048_576 else { return nil }
            return try JSONDecoder().decode(HerdrReport.self, from: bytes)
        } catch { return nil }
    }
}

struct HerdrBreakdown: View {
    let report: HerdrReport
    let now: Date
    @State private var days = 7

    var body: some View {
        let ranking = report.ranking(days: days, now: now)
        let total = ranking.reduce(Int64(0)) { $0 + $1.tokens }
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("关联用量").font(.headline)
                Spacer()
                Picker("时段", selection: $days) {
                    Text("今天").tag(1)
                    Text("近 7 日").tag(7)
                    Text("近 30 日").tag(30)
                }.pickerStyle(.segmented).labelsHidden().frame(width: 212)
            }
            HStack(alignment: .firstTextBaseline) {
                Text(ranking.isEmpty ? "—" : compact(total))
                    .font(.system(size: 28, weight: .semibold, design: .rounded))
                    .foregroundStyle(Ink.warm).monospacedDigit().help(total.formatted())
                Text("Token").foregroundStyle(.secondary)
                Spacer()
                Text("已匹配 \(report.matched ?? 0) / \(report.agents ?? 0) 个工位")
                    .font(.callout).monospacedDigit()
            }
            HStack {
                Text(report.message(at: now))
                Spacer()
                if let updated = report.updated, updated > 0 {
                    Text("采样 " + Calendar8.hm.string(from: Date(timeIntervalSince1970: Double(updated)/1000)))
                        .monospacedDigit()
                }
            }.font(.caption).foregroundStyle(.secondary)
            Divider()
            if ranking.isEmpty {
                VStack(spacing: 8) {
                    Image(systemName: "rectangle.split.3x1").font(.title2).foregroundStyle(Ink.warm)
                    Text("所选时段暂无关联用量").font(.headline)
                    Text("首次接入前的记录、工位切换和未匹配的会话只保留在原工具总量中。")
                        .font(.caption).multilineTextAlignment(.center).foregroundStyle(.secondary)
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 9) {
                        ForEach(ranking) { row in
                            VStack(alignment: .leading, spacing: 3) {
                                HStack {
                                    Text(row.id.label).fontWeight(.medium)
                                    Spacer()
                                    Text(row.tokens.formatted() + " Token").monospacedDigit()
                                }
                                GeometryReader { proxy in
                                    Capsule().fill(Color.secondary.opacity(0.18))
                                        .overlay(alignment: .leading) {
                                            Capsule().fill(Ink.orange)
                                                .frame(width: proxy.size.width * CGFloat(row.tokens) / CGFloat(total))
                                        }
                                }.frame(height: 4).accessibilityHidden(true)
                                Text(row.meters.keys.sorted { $0.rawValue < $1.rawValue }.map {
                                    $0.title + " " + compact(row.meters[$0, default: 0])
                                }.joined(separator: "   ·   ")).font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }.padding(.trailing, 5)
                }
            }
        }
    }
}

struct HerdrUsageSheet: View {
    @Environment(\.dismiss) private var dismiss
    @State private var report: HerdrReport?
    @State private var busy = false
    @State private var failed = false
    @State private var confirmOff = false
    let updated: Double?

    private func refresh(_ action: HerdrAction) {
        guard !busy else { return }
        busy = true
        Task {
            let value = await Task.detached(priority: .utility) { action.run() }.value
            if let value { report = value }
            failed = value == nil
            busy = false
        }
    }

    var body: some View {
        let enabled = report?.enabled == true
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label("Herdr 工位用量", systemImage: "rectangle.split.3x1")
                    .font(.title2.bold())
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Toggle(enabled ? "本机统计已开启" : "本机统计", isOn: Binding(get: { enabled }, set: { on in
                    if on { refresh(.enable) } else { confirmOff = true }
                })).toggleStyle(.switch).id(enabled).disabled(busy || report == nil)
                    .accessibilityIdentifier("herdr.enable")
            }
            if failed {
                HStack {
                    Text("本机记录暂时无法读取或保存。").foregroundStyle(Ink.warm)
                    Spacer()
                    Button("重试") { refresh(.status) }
                    Button("关闭并清除…") { confirmOff = true }
                }.disabled(busy)
            }
            if let report, report.enabled {
                TimelineView(.periodic(from: .now, by: 30)) { tick in
                    HerdrBreakdown(report: report, now: tick.date)
                }
            } else {
                VStack(spacing: 12) {
                    Image(systemName: "lock.shield").font(.system(size: 34)).foregroundStyle(Ink.warm)
                    Text("按工作区和工位查看已有 Token 用量").font(.headline)
                    Text("开启后，在 TPT 本机刷新时核对 Herdr 会话标识。\n仅处理能唯一匹配的 Codex、Claude Code 和 Antigravity CLI 记录。")
                        .multilineTextAlignment(.center).foregroundStyle(.secondary)
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            Text("近 30 天的工位汇总和去重记录仅存本机。会话标识经过散列处理，不读取终端正文。关联用量已包含在原工具总量中。")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                Text("UTC+8").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("完成") { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20).frame(width: 516, height: 470)
        .onAppear { refresh(.status) }
        .onChange(of: updated) { _, _ in refresh(.status) }
        .confirmationDialog("关闭 Herdr 本机统计？", isPresented: $confirmOff, titleVisibility: .visible) {
            Button("关闭并清除工位记录", role: .destructive) { refresh(.disable) }
            Button("取消", role: .cancel) {}
        } message: { Text("只清除此 Mac 的 Herdr 关联记录。原工具的 Token 历史会保留。") }
    }
}
