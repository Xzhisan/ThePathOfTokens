import SwiftUI

struct DeviceScopeMenu: View {
    let state: DeviceSyncViewState
    let select: (DeviceUsageScope) -> Void
    let settings: () -> Void

    var body: some View {
        Group {
            if state.verified, let profile = state.profile {
                Menu {
                    Picker("统计设备", selection: Binding(get: { state.scope }, set: select)) {
                        Text("全部设备（\(state.devices.count + 1)）").tag(DeviceUsageScope.all)
                        Text("本机 · " + profile.label).tag(DeviceUsageScope.local)
                        ForEach(state.devices) { device in
                            Text(state.deviceTitle(device)).tag(DeviceUsageScope.device(device.deviceID))
                        }
                    }
                    Divider()
                    Button("设备同步设置…", action: settings)
                } label: {
                    Label(state.title, systemImage: "desktopcomputer")
                        .lineLimit(1)
                        .frame(maxWidth: 112)
                }
                .accessibilityLabel("统计设备 · " + state.title)
                .help("选择全部设备、本机或一台已同步的 Mac")
            } else {
                Button(action: settings) { Label("设备", systemImage: "desktopcomputer") }
                    .accessibilityLabel("设备同步设置")
                    .help("通过 iCloud 同步多台 Mac 的用量")
            }
        }.controlSize(.small)
    }
}

struct DeviceSyncSettings: View {
    let state: DeviceSyncViewState
    let reload: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var label = ""
    @State private var busy = false
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("设备同步").font(.title2.bold())
                Spacer()
                Button("完成") { dismiss() }
            }
            Text("在每台 Mac 上登录同一个 iCloud 账号，启用 iCloud 云盘，再在这里开启同步。")
            Text("同步内容包括设备名称、每日来源、模型的 Token 汇总和账单去重摘要。账号额度、会话内容和本机路径留在各自设备。")
                .foregroundStyle(.secondary)
            Text("新版会去重相同的每日导入账单。部分重叠的账单或旧版数据请只导入一台 Mac。额度仅显示本机。")
                .foregroundStyle(.secondary)
            TextField("这台 Mac 的名称", text: $label, prompt: Text("例如 工作室 Mac"))
                .textFieldStyle(.roundedBorder)
            if state.verified {
                HStack {
                    Label("已绑定当前 iCloud", systemImage: "checkmark.icloud")
                    Spacer()
                    if let synced = state.synced {
                        Text(synced.formatted(date: .abbreviated, time: .shortened)).monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                }
                if state.devices.isEmpty {
                    Text("正在等待另一台 Mac 开启同步。").foregroundStyle(.secondary)
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 7) {
                            ForEach(state.devices) { device in
                                HStack {
                                    Text(state.deviceTitle(device))
                                    Spacer()
                                    Text(Date(timeIntervalSince1970: device.updated)
                                        .formatted(date: .abbreviated, time: .shortened))
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                    }.frame(maxHeight: 95)
                }
            }
            if let message = error ?? state.issue {
                Text(message).foregroundStyle(Ink.warm)
            }
            HStack {
                if state.profile != nil { Button("停用本机同步") { perform(disable: true) } }
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                Button(state.verified ? "同步更新" : "开启 iCloud 同步") { perform(disable: false) }
                    .keyboardShortcut(.defaultAction)
            }.disabled(busy)
        }
        .font(.callout)
        .padding(20)
        .frame(width: 480, alignment: .leading)
        .onAppear { label = state.profile?.label ?? "Mac" }
    }

    private func perform(disable: Bool) {
        busy = true
        error = nil
        let nextLabel = label
        Task {
            do {
                try await Task.detached(priority: .utility) {
                    if disable { try DeviceSync.disable() }
                    else {
                        try await DeviceSync.enable(label: nextLabel)
                        try await DeviceSync.sync(Snapshot.read(), force: true)
                    }
                }.value
            } catch {
                self.error = error.localizedDescription
            }
            busy = false
            reload()
        }
    }
}
