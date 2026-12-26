import SwiftUI
import WidgetKit
import AppKit
import Combine

enum RunningAgentApps {
    // Inspect only the public bundle identifier. An open client can have no metered activity.
    private static let providers: [String: PlatformID] = [
        "com.openai.codex": .codex,
        "com.google.antigravity": .anti,
        "com.anthropic.claudefordesktop": .claude,
        "com.todesktop.230313mzl4w4u92": .cursor,
        "com.exafunction.windsurf": .devin,
        "com.google.geminimacos": .gemini,
        "com.moonshot.kimichat": .kimi
    ]

    static func current() -> Set<PlatformID> {
        Set(NSWorkspace.shared.runningApplications.compactMap { app in
            guard !app.isTerminated, let identifier = app.bundleIdentifier else { return nil }
            return providers[identifier.lowercased()]
        })
    }
}

private struct PhoneDeliveryStatus: Codable, Equatable {
    let published: Date?
    let issue: String?
    var nativePublished: Date?
    var folderPublished: Date?
    private static var file: URL { Snapshot.base.appendingPathComponent("phone-delivery.json") }
    static func read() -> Self? {
        guard let data = try? Data(contentsOf: file) else { return nil }
        return try? JSONDecoder().decode(Self.self, from: data)
    }
    static func publish(_ snapshot: Snapshot, force: Bool) {
        let before = read()
        let delivery = PhoneSync.publishChannels(snapshot, style: QuotaStyle.read(), force: force)
        let after = Self(published: delivery.mostRecent ?? before?.published,
                         issue: delivery.issues.isEmpty ? nil : delivery.issues.joined(separator: " · "),
                         nativePublished: delivery.native ?? before?.nativePublished,
                         folderPublished: delivery.folder ?? before?.folderPublished)
        if before != after {
            try? JSONEncoder().encode(after).write(to: file, options: .atomic)
        }
    }
}

enum Service {
    static let id=TokenAtlasIdentity.base + ".refresh"
    static func run(_ executable:URL,_ arguments:[String]) throws -> Int32 {
        let p=Process(); p.executableURL=executable; p.arguments=arguments
        try p.run(); p.waitUntilExit(); return p.terminationStatus
    }
    static func notifyWidget(force: Bool = false) {
        WidgetDelivery.requestIfChanged(in: Snapshot.base, force: force) {
            WidgetCenter.shared.reloadTimelines(ofKind: TokenAtlasIdentity.widgetKind)
        }
    }
    static func collect(forcePhone: Bool = false, forceQuotas: Bool = false, localOnly: Bool = false, wait: Bool = false) -> Bool {
        guard let script=Bundle.main.url(forResource:"collect",withExtension:"py") else { return false }
        var arguments = [script.path, "--state", Snapshot.base.path]
        if forceQuotas { arguments.append("--refresh-quotas") }
        if localOnly { arguments.append("--local-only") }
        if wait { arguments.append("--wait") }
        guard (try? run(URL(fileURLWithPath:"/usr/bin/python3"),arguments)) == 0 else { return false }
        if let snapshot = Snapshot.panel() { try? AwardBook.refresh(snapshot) }
        notifyWidget(force: forceQuotas)
        if !localOnly, let snapshot = Snapshot.read() { PhoneDeliveryStatus.publish(snapshot, force: forcePhone) }
        return true
    }
    static func refreshWidget() -> Bool {
        // A concurrent foreground or hourly collection may already have published this minute.
        if let snapshot = Snapshot.read(), snapshot.remaining == 0,
           (0..<45).contains(Date().timeIntervalSince1970 - snapshot.updated) {
            try? AwardBook.refresh(snapshot)
            notifyWidget()
            return true
        }
        return collect(localOnly: true)
    }
    static func launchctl(_ args:[String]) -> Int32 {
        let p=Process(); p.executableURL=URL(fileURLWithPath:"/bin/launchctl"); p.arguments=args
        p.standardOutput=FileHandle.nullDevice; p.standardError=FileHandle.nullDevice
        do { try p.run(); p.waitUntilExit(); return p.terminationStatus } catch { return -1 }
    }
    static let desktopID = TokenAtlasIdentity.base + ".desktop"
    static func installRefreshAgents() -> Bool {
        guard let binary=Bundle.main.executableURL else { return false }
        let hourly = installJob(id,arguments:[binary.path,"--hourly-refresh"],schedule:[
            "StartInterval":3600,"ProcessType":"Background","LowPriorityIO":true])
        let local = installJob(TokenAtlasIdentity.base + ".widget-refresh", arguments:[binary.path,"--widget-refresh"], schedule:[
            "StartInterval":60,"ProcessType":"Background","LowPriorityIO":true])
        return hourly && local
    }
    static func desktop(_ enable: Bool) -> Bool {
        let directory=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents")
        let file=directory.appendingPathComponent(desktopID+".plist")
        if !enable {
            let job="gui/\(getuid())/"+desktopID
            if launchctl(["print",job])==0 && launchctl(["bootout",job]) != 0 {return false}
            if FileManager.default.fileExists(atPath:file.path) {
                do {try FileManager.default.removeItem(at:file)} catch {return false}
            }
            return true
        }
        let binary=Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/UsageDesktop.app/Contents/MacOS/UsageDesktop")
        guard FileManager.default.isExecutableFile(atPath:binary.path) else {return false}
        return installJob(desktopID,arguments:[binary.path,Bundle.main.object(forInfoDictionaryKey:"CFBundleVersion") as? String ?? "5"],schedule:["ProcessType":"Interactive","KeepAlive":["SuccessfulExit":false],"LimitLoadToSessionType":"Aqua"])
    }
    private static func installJob(_ id:String,arguments:[String],schedule:[String:Any]) -> Bool {
        let fd=FileManager.default, domain="gui/\(getuid())"
        let dir=fd.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents")
        let plist=dir.appendingPathComponent(id+".plist")
        var spec:[String:Any]=["Label":id,"ProgramArguments":arguments,"RunAtLoad":true,
            "AssociatedBundleIdentifiers":[TokenAtlasIdentity.base]]
        spec.merge(schedule){_,new in new}
        do {
            let data=try PropertyListSerialization.data(fromPropertyList:spec,format:.xml,options:0)
            try fd.createDirectory(at:dir,withIntermediateDirectories:true)
            let changed=(try? Data(contentsOf:plist)) != data
            if changed {
                try data.write(to:plist,options:.atomic)
                if launchctl(["print",domain+"/"+id])==0 { _=launchctl(["bootout",domain+"/"+id]) }
            } else if launchctl(["print",domain+"/"+id])==0 { return true }
            for attempt in 0..<5 {
                if attempt>0 {Thread.sleep(forTimeInterval:0.3)}
                if launchctl(["bootstrap",domain,plist.path])==0{return true}
            }
            return launchctl(["print",domain+"/"+id])==0
        } catch { return false }
    }
}
@MainActor final class Store: ObservableObject {
    @Published var data: Snapshot?
    @Published private(set) var devices = DeviceSyncViewState()
    @Published var deviceError: String?
    private(set) var localData: Snapshot?
    private var accountEpoch = 0
    @Published var quotaStyle = QuotaStyle.sectors
    @Published var busy=false
    @Published var hourly:Bool?
    @Published var error=false
    @Published var agent:PlatformID?
    @Published var chosen:Date?
    @Published var showInfo=false
    @Published var showPhone=false
    @Published var phonePublished:Date?
    @Published var nativePublished:Date?
    @Published var folderPublished:Date?
    @Published var phoneIssue:String?
    @Published var showBoard=false
    @Published var desktopEnabled = UserDefaults.standard.object(forKey:"showSecondaryCard") as? Bool ?? true
    @Published var desktopBusy = false
    @Published var desktopFailed = false
    func setDesktop(_ enabled:Bool) {
        guard !desktopBusy else { return }
        desktopBusy=true
        Task.detached(priority:.utility) {
            let ok=Service.desktop(enabled)
            await MainActor.run {
                self.desktopBusy=false; self.desktopFailed = !ok
                if ok {
                    self.desktopEnabled=enabled
                    UserDefaults.standard.set(enabled,forKey:"showSecondaryCard")
                }
            }
        }
    }
    private var started=false
    func start() {
        guard !started else { return }; started=true
        setDesktop(desktopEnabled)
        Task.detached(priority:.utility) {
            let ok=Service.installRefreshAgents()
            await MainActor.run { self.hourly=ok }
        }
        checkInitialAge = true
        read()
    }
    private var checkInitialAge = false
    private var reading = false
    private var readAgain = false
    func cloudAccountChanged() {
        accountEpoch += 1
        devices = DeviceSyncViewState()
        data = localData
        read()
    }
    func read() {
        if reading { readAgain = true; return }
        reading = true
        Task {
            repeat {
                readAgain = false
                let epoch = accountEpoch
                let (new, style, phone, devices) = await Task.detached(priority: .userInitiated) {
                    (Snapshot.panel(), QuotaStyle.read(), PhoneDeliveryStatus.read(), await DeviceSync.viewState())
                }.value
                guard epoch == accountEpoch else { continue }
                let snapshot = new ?? localData
                if snapshot?.updated != localData?.updated || devices != self.devices {
                    let display = await Task.detached(priority: .userInitiated) {
                        snapshot.map(devices.project)
                    }.value
                    guard epoch == accountEpoch else { continue }
                    localData = snapshot
                    self.devices = devices
                    data = display
                    AppDelegate.shared?.updateSummary(display)
                }
                if style != quotaStyle { quotaStyle = style }
                if phonePublished != phone?.published { phonePublished = phone?.published }
                if nativePublished != phone?.nativePublished { nativePublished = phone?.nativePublished }
                if folderPublished != phone?.folderPublished { folderPublished = phone?.folderPublished }
                if phoneIssue != phone?.issue { phoneIssue = phone?.issue }
                if checkInitialAge {
                    checkInitialAge = false
                    // A freshly collected snapshot is ready to browse without launching another scan.
                    if new.map({ Date().timeIntervalSince1970 - $0.updated >= 60 }) ?? true { refresh() }
                }
            } while readAgain
            reading = false
        }
    }
    func selectDevice(_ scope: DeviceUsageScope) {
        do {
            try DeviceSync.choose(scope, state: devices)
            deviceError = nil
            read()
        } catch { deviceError = error.localizedDescription }
    }
    @Published private(set) var checkingQuotas = false
    @Published private(set) var lastRefreshDuration: TimeInterval?
    private var pendingQuotaRefresh = false
    private var pendingPhoneRefresh = false
    func autoRefresh() {
        guard !busy else { return }
        if let updated = localData?.updated, Date().timeIntervalSince1970 - updated < 55 {
            read()
            return
        }
        refresh(localOnly: true)
    }
    func refresh(forcePhone: Bool = false, forceQuotas: Bool = false, localOnly: Bool = false, wait: Bool = false) {
        if forceQuotas { checkingQuotas = true }
        if busy {
            pendingQuotaRefresh = pendingQuotaRefresh || forceQuotas
            pendingPhoneRefresh = pendingPhoneRefresh || forcePhone
            return
        }
        busy=true
        let startedAt = Date()
        Task.detached(priority:.utility) {
            let ok=Service.collect(forcePhone: forcePhone, forceQuotas: forceQuotas, localOnly: localOnly, wait: wait)
            if ok && !localOnly { _ = try? await DeviceSync.sync(Snapshot.read()) }
            let elapsed = Date().timeIntervalSince(startedAt)
            await MainActor.run {
                self.busy=false; self.error = !ok; self.lastRefreshDuration = elapsed; self.read()
                if self.pendingQuotaRefresh || self.pendingPhoneRefresh {
                    let quota = self.pendingQuotaRefresh, phone = self.pendingPhoneRefresh
                    self.pendingQuotaRefresh = false
                    self.pendingPhoneRefresh = false
                    self.refresh(forcePhone: phone, forceQuotas: quota, wait: true)
                } else { self.checkingQuotas = false }
            }
        }
    }
    func retryService() {
        Task.detached(priority:.utility) {
            let ok=Service.installRefreshAgents()
            await MainActor.run { self.hourly=ok }
        }
    }
}
private final class MainWindowCloseProxy: NSObject, NSWindowDelegate {
    weak var original: NSWindowDelegate?
    let onClose: @MainActor (NSWindow) -> Bool
    init(original: NSWindowDelegate?, onClose: @escaping @MainActor (NSWindow) -> Bool) {
        self.original = original
        self.onClose = onClose
    }
    override func responds(to aSelector: Selector!) -> Bool {
        if super.responds(to: aSelector) { return true }
        return original?.responds(to: aSelector) ?? false
    }
    override func forwardingTarget(for aSelector: Selector!) -> Any? {
        if super.responds(to: aSelector) { return self }
        return original
    }
    @MainActor func windowShouldClose(_ sender: NSWindow) -> Bool {
        onClose(sender)
    }
}

@MainActor final class AppDelegate: NSObject, NSApplicationDelegate {
    static weak var shared: AppDelegate?
    var isQuitting = false
    weak var mainWindow: NSWindow?
    var onRefresh: (() -> Void)?
    private var statusItem: NSStatusItem?
    private var summaryItem: NSMenuItem?
    private var themeItems: [AppTheme: NSMenuItem] = [:]
    private var closeProxy: MainWindowCloseProxy?
    private var themeSub: AnyCancellable?

    func applicationDidFinishLaunching(_ notification: Notification) {
        Self.shared = self
        applyAppearance(ThemePreferences.shared.mode)
        themeSub = ThemePreferences.shared.$mode.receive(on: RunLoop.main).sink { [weak self] mode in
            self?.applyAppearance(mode)
        }
        setupStatusItem()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { showMainWindow() }
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        isQuitting = true
        return .terminateNow
    }

    func attachMainWindow(_ window: NSWindow) {
        guard mainWindow !== window else { return }
        mainWindow = window
        if !(window.delegate is MainWindowCloseProxy) {
            let proxy = MainWindowCloseProxy(original: window.delegate) { [weak self] target in
                guard let self, !self.isQuitting else { return true }
                target.orderOut(nil)
                return false
            }
            closeProxy = proxy
            window.delegate = proxy
        }
    }

    func showMainWindow() {
        NSApp.activate(ignoringOtherApps: true)
        if let window = mainWindow {
            if window.isMiniaturized { window.deminiaturize(nil) }
            window.makeKeyAndOrderFront(nil)
            return
        }
        if let fallback = NSApp.windows.first(where: { $0.canBecomeMain && !($0.identifier?.rawValue.contains("Settings") ?? false) }) {
            if fallback.isMiniaturized { fallback.deminiaturize(nil) }
            fallback.makeKeyAndOrderFront(nil)
        }
    }

    func updateSummary(_ snapshot: Snapshot?) {
        guard let summaryItem else { return }
        if let snapshot {
            let today = compact(snapshot.total(Date()))
            let total = compact(snapshot.lifetime)
            summaryItem.title = "今日 \(today) · 累计 \(total)"
        } else {
            summaryItem.title = "Agent 用量"
        }
    }

    private func applyAppearance(_ mode: AppTheme) {
        NSApp.appearance = mode.nsAppearance
        for (option, item) in themeItems {
            item.state = option == mode ? .on : .off
        }
    }

    private func setupStatusItem() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if let button = item.button {
            let image = NSImage(systemSymbolName: "chart.dots.scatter", accessibilityDescription: "Agent 用量")
            image?.isTemplate = true
            button.image = image
            button.toolTip = "Agent 用量"
        }
        let menu = NSMenu()
        let summary = NSMenuItem(title: "Agent 用量", action: nil, keyEquivalent: "")
        summary.isEnabled = false
        menu.addItem(summary)
        summaryItem = summary
        menu.addItem(.separator())

        let showItem = NSMenuItem(title: "显示主窗口", action: #selector(menuShowWindow), keyEquivalent: "")
        showItem.target = self
        menu.addItem(showItem)

        let refreshItem = NSMenuItem(title: "立即刷新", action: #selector(menuRefresh), keyEquivalent: "r")
        refreshItem.target = self
        menu.addItem(refreshItem)

        let themeMenu = NSMenu()
        for option in AppTheme.allCases {
            let entry = NSMenuItem(title: option.title, action: #selector(menuSelectTheme(_:)), keyEquivalent: "")
            entry.target = self
            entry.representedObject = option.rawValue
            entry.state = option == ThemePreferences.shared.mode ? .on : .off
            themeMenu.addItem(entry)
            themeItems[option] = entry
        }
        let themeRoot = NSMenuItem(title: "外观", action: nil, keyEquivalent: "")
        themeRoot.submenu = themeMenu
        menu.addItem(themeRoot)

        menu.addItem(.separator())
        let quitItem = NSMenuItem(title: "退出 Agent 用量", action: #selector(menuQuit), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        item.menu = menu
        statusItem = item
    }

    @objc private func menuShowWindow() { showMainWindow() }
    @objc private func menuRefresh() { onRefresh?() }
    @objc private func menuSelectTheme(_ sender: NSMenuItem) {
        guard let raw = sender.representedObject as? String, let option = AppTheme(rawValue: raw) else { return }
        ThemePreferences.shared.select(option)
    }
    @objc private func menuQuit() {
        isQuitting = true
        NSApp.terminate(nil)
    }
}

private struct MainWindowBinder: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        DispatchQueue.main.async {
            if let window = view.window { AppDelegate.shared?.attachMainWindow(window) }
        }
        return view
    }
    func updateNSView(_ view: NSView, context: Context) {
        DispatchQueue.main.async {
            if let window = view.window { AppDelegate.shared?.attachMainWindow(window) }
        }
    }
}

private struct RefreshButtonLabel: View {
    let busy: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var angle: Double = 0
    var body: some View {
        Image(systemName: "arrow.clockwise")
            .rotationEffect(.degrees(angle))
            .foregroundStyle(busy ? Color.accentColor : Color.primary)
            .onChange(of: busy, initial: true) { _, spinning in
                guard !reduceMotion else { angle = 0; return }
                if spinning {
                    angle = 0
                    withAnimation(.linear(duration: 0.9).repeatForever(autoreverses: false)) {
                        angle = 360
                    }
                } else {
                    withAnimation(.easeOut(duration: 0.25)) {
                        angle = 0
                    }
                }
            }
    }
}

struct MainWindow: View {
    @State private var quotaLink: URL?
    @State private var showDevices = false
    @State private var usage = UsagePanelState()
    @StateObject private var store=Store()
    @ObservedObject private var theme = ThemePreferences.shared
    @Environment(\.openSettings) private var openSettings
    private let minute=Timer.publish(every:60,on:.main,in:.common).autoconnect()
    private let poll=Timer.publish(every:4,on:.main,in:.common).autoconnect()
    private var refreshHelp: String {
        if store.busy { return "正在刷新…" }
        var parts = ["立即刷新 (⌘R)"]
        if let updated = store.data?.updated {
            parts.append("最近更新 " + Calendar8.formatter("HH:mm:ss").string(from: Date(timeIntervalSince1970: updated)))
        }
        if let elapsed = store.lastRefreshDuration {
            parts.append(String(format: "耗时 %.1fs", elapsed))
        }
        return parts.joined(separator: " · ")
    }
    var body:some View {
        let now=Date(), selected=store.chosen ?? now
        VStack(alignment:.leading,spacing:14) {
            HStack {
                Text("Agent 用量").font(.system(size:16,weight:.bold))
                Spacer()
                if let hourly=store.hourly, !hourly {
                    Button("启用后台更新"){store.retryService()}.help("请先将 App 移到应用程序，然后重试；在系统设置的登录项中允许后台运行。")
                }
                if let snapshot = store.data {
                    SharePosterControls(layout: .toolbar) {
                        PosterReport(snapshot: snapshot, selectedDay: Calendar8.key(selected))
                    }
                }
                SettingsLink { Label("数据来源", systemImage: "gearshape") }.help("查看已发现的 Agent，设置数据位置或导入用量")
                DeviceScopeMenu(state: store.devices, select: store.selectDevice) { showDevices = true }
                Button("排行榜"){store.showBoard=true}.sheet(isPresented:$store.showBoard){Leaderboard{store.refresh()}}
                Button {store.read();store.showPhone.toggle()} label:{Image(systemName:"iphone")}
                    .accessibilityLabel("iPhone 同步").help("iPhone 小组件同步").popover(isPresented:$store.showPhone) {
                        VStack(alignment:.leading,spacing:9) {
                            Text("iPhone 小组件").font(.headline)
                            Text("Mac 每小时发布汇总。iPhone 会自动读取专属 iCloud 容器，也可以从云盘中的「Agent用量」文件夹读取。")
                            if let date=store.nativePublished {
                                Text("专属 iCloud 最近写入 "+Calendar8.formatter("MM-dd HH:mm").string(from:date)).monospacedDigit()
                            }
                            if let date=store.folderPublished ?? (store.nativePublished == nil ? store.phonePublished : nil) {
                                Text("同步文件夹最近写入 "+Calendar8.formatter("MM-dd HH:mm").string(from:date)).monospacedDigit()
                            }
                            if let issue=store.phoneIssue {Text(issue).foregroundStyle(Ink.warm)}
                            Button("立即更新到 iCloud"){store.refresh(forcePhone:true)}.disabled(store.busy)
                        }.font(.callout).frame(width:265,alignment:.leading).padding()
                    }
                Toggle("副屏卡片",isOn:Binding(get:{store.desktopEnabled},set:{store.setDesktop($0)}))
                    .toggleStyle(.switch).controlSize(.small).disabled(store.desktopBusy)
                    .help("在副屏固定用量卡片。右键卡片可切换始终置顶。")
                if store.desktopFailed { Button("重试固定"){store.setDesktop(true)} }
                Button {store.showInfo.toggle()} label:{Image(systemName:"info.circle")}.buttonStyle(.plain)
                    .accessibilityLabel("统计与桌面小组件说明").popover(isPresented:$store.showInfo){
                        VStack(alignment:.leading,spacing:10) {
                            Text("桌面小组件").font(.headline)
                            Text("右键点桌面 → 编辑小组件 → 搜索「Agent 用量」→ 选特大号。")
                            DisclosureGroup("每日用量分级") { UsageRarityLegend() }
                            Text("本机按 UTC+8 归日，总量包含来源已记录的缓存用量。每个色块代表一天，每根柱代表各来源当天的合计。点色块或柱子可切换日期。环形图显示各工具的用量占比。在 App 里悬停，或在桌面小组件里点按扇区或工具名，即可查看对应模型的 Token 数。点累计消耗可查看输入、缓存和输出。未标注模型的用量也计入合计。")
                            if store.data?.detectedSources.contains(.codex) == true {
                                Text("Codex 用量来自本机会话和有精确计量的后台调用。GPT Work 云端会话只有活动记录时，卡片会提示「GPT Work 用量未计入」。")
                            }
                            Text("Mac 约每分钟采集本机用量，有变化时请求刷新桌面小组件。点小组件右下角的用量时间可读取最近采样。macOS 决定自动显示的时机。后台每小时查询官方额度并同步 iPhone，每 6 小时校验历史索引。")
                            if let ts=store.data?.reportAt { Text("Anti-Gravity 日报截至 "+Calendar8.formatter("MM-dd HH:mm").string(from:Date(timeIntervalSince1970:ts))+"，后续用量从 App 与 CLI 记录补入。") }
                        }.font(.callout).frame(width:310).padding()
                    }
                Menu {
                    ForEach(AppTheme.allCases) { option in
                        Button { theme.select(option) } label: {
                            if theme.mode == option { Label(option.title, systemImage: "checkmark") } else { Text(option.title) }
                        }
                    }
                } label: { Image(systemName: theme.mode.icon) }
                    .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                    .accessibilityLabel("外观：\(theme.mode.title)").help("外观：\(theme.mode.title)")
                Button { store.refresh(forcePhone: true, forceQuotas: true, wait: true) } label: { RefreshButtonLabel(busy: store.busy) }
                    .accessibilityLabel(store.busy ? "正在刷新" : "立即刷新").help(refreshHelp).keyboardShortcut("r")
            }
            if let s=store.data {
                Dashboard(snapshot:s,now:now,selected:selected,wide:true,pick:{store.chosen=Calendar8.clock.isDate($0,inSameDayAs:now) ? nil : $0},agent:store.agent,focus:{store.agent=$0},quotaStyle:store.quotaStyle,refreshQuotas:{store.refresh(forceQuotas:true,wait:true)},checkingQuotas:store.checkingQuotas,refreshing:store.busy,usage:$usage)
                    .padding(19).background(Ink.bg,in:RoundedRectangle(cornerRadius:18))
                    .overlay(RoundedRectangle(cornerRadius:18).strokeBorder(Ink.hairline))

                HStack {
                    Text(Calendar8.key(selected)).foregroundStyle(Ink.mute)
                    if usage.page != .sources {
                        ForEach(s.sources(on:selected),id:\.self){ platform in
                            Button(platform.name){store.agent=platform}.buttonStyle(.plain).help(s.amount(platform,on:selected).formatted()+" Token")
                        }
                    }
                    Spacer()
                    Text("合计 "+s.total(selected).formatted()).bold()
                    if store.chosen != nil {Button("今天"){store.chosen=nil}}
                }.font(.system(size:11,design:.monospaced)).textSelection(.enabled)
            } else {
                VStack(spacing:12) { ProgressView();Text("正在读取本机会话记录…");Text("首次建立历史索引需要几分钟。").foregroundStyle(.secondary) }.frame(maxWidth:.infinity,maxHeight:.infinity)
            }
            if store.error { Text("本次采集失败，可点右上角刷新重试。").foregroundStyle(Ink.warm).font(.caption) }
            if let issue = store.deviceError { Text(issue).foregroundStyle(Ink.warm).font(.caption) }
        }.padding(18).frame(minWidth:690,minHeight:425).preferredColorScheme(theme.mode.colorScheme)
            .background(MainWindowBinder())
            .onAppear {
                store.start()
                AppDelegate.shared?.onRefresh = { [weak store] in
                    store?.refresh(forcePhone: true, forceQuotas: true, wait: true)
                }
                AppDelegate.shared?.updateSummary(store.data)
            }
            .onReceive(minute){_ in store.autoRefresh()}
            .onReceive(DistributedNotificationCenter.default().publisher(for:QuotaStyle.changed).receive(on:RunLoop.main)){_ in store.read()}
            .onReceive(DistributedNotificationCenter.default().publisher(for: DeviceSync.changed).receive(on: RunLoop.main)) { _ in store.read() }
            .onReceive(NotificationCenter.default.publisher(for: .NSUbiquityIdentityDidChange).receive(on: RunLoop.main)) { _ in store.cloudAccountChanged() }
            .onReceive(poll){_ in store.read()}
            .sheet(isPresented: $showDevices) { DeviceSyncSettings(state: store.devices, reload: store.read) }
            .sheet(isPresented:Binding(get:{quotaLink != nil},set:{if !$0 {quotaLink=nil}})) {
                if let link=quotaLink, let snapshot=store.data {
                    let query=URLComponents(url:link,resolvingAgainstBaseURL:false)?.queryItems ?? []
                    VStack(alignment:.trailing) {
                        Button("完成"){quotaLink=nil}.keyboardShortcut(.cancelAction)
                        if link.host == "quota-history", let id=query.first(where:{$0.name=="id"})?.value,
                           let row=((snapshot.balances ?? [])+(snapshot.expiredBalances ?? [])).first(where:{$0.id==id}) {
                            QuotaHistoryView(title:row.displayTitle,tracks:snapshot.detailSnapshot.quotaTracks?[id] ?? [],primary:row.primaryWindow).frame(width:320)

                        }
                    }.padding()
                }
            }
            .onOpenURL{url in
                if url.host == "insights" {
                    let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
                    let day = items.first { $0.name == "day" }?.value
                    let page = items.first { $0.name == "page" }?.value.flatMap(UsagePage.init(rawValue:)) ?? .parts
                    let selectedDate = items.first { $0.name == "date" }?.value ?? day
                    store.chosen = selectedDate.flatMap(Calendar8.iso.date(from:))
                    store.agent = items.first { $0.name == "agent" }?.value.flatMap(PlatformID.init(rawValue:))
                    usage.select(page)
                    usage.setCumulative(page != .sources && day == "all")
                    if page == .sessions { usage.session = items.first { $0.name == "session" }?.value }
                    quotaLink = nil
                    store.read()
                    NSApp.activate(ignoringOtherApps: true)
                    AppDelegate.shared?.showMainWindow()
                    return
                }
                if url.host=="quota-history" {store.read();quotaLink=url;AppDelegate.shared?.showMainWindow();return}
                if url.host=="quota-refresh" {store.refresh(forceQuotas:true,wait:true);return}
                if url.host=="settings" {NSApp.activate(ignoringOtherApps:true);openSettings();return}
                if url.host == "devices" { store.read(); showDevices = true; AppDelegate.shared?.showMainWindow(); return }
                if url.host=="leaderboard" {store.showBoard=true}
                usage.setCumulative(false)
                store.chosen = url.host=="day" ? Calendar8.iso.date(from:url.lastPathComponent) : nil
                store.agent = URLComponents(url:url,resolvingAgainstBaseURL:false)?.queryItems?.first(where:{$0.name=="agent"})?.value.flatMap(PlatformID.init(rawValue:))
                store.read();AppDelegate.shared?.showMainWindow()
            }
    }
}
struct HostApp:App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    var body:some Scene {
        Window("Agent 用量",id:"usage") { MainWindow() }.defaultSize(width:785,height:475)
        Settings {SourcesSettingsWindow()}
    }
}
@main enum Start {
    @MainActor static func main() {
        let quota = CommandLine.arguments.contains("--refresh-quotas")
        let sync = CommandLine.arguments.contains("--sync-phone")
        let hourly = CommandLine.arguments.contains("--hourly-refresh")
        if CommandLine.arguments.contains("--reload-widget") {
            WidgetCenter.shared.reloadTimelines(ofKind: TokenAtlasIdentity.widgetKind)
            RunLoop.current.run(until: Date().addingTimeInterval(0.8))
            return
        }
        if CommandLine.arguments.contains("--install-refresh-agents") {
            exit(Service.installRefreshAgents() ? 0 : 1)
        }
        if CommandLine.arguments.contains("--widget-refresh") {
            guard Service.refreshWidget() else { exit(1) }
            RunLoop.current.run(until: Date().addingTimeInterval(0.8))
        } else if quota || sync || hourly {
            guard Service.collect(forcePhone:sync,forceQuotas:quota,wait:hourly) else {exit(1)}
            if hourly {
                let finished = DispatchSemaphore(value: 0)
                Task.detached(priority: .utility) {
                    _ = try? await DeviceSync.sync(Snapshot.read())
                    finished.signal()
                }
                _ = finished.wait(timeout: .now() + 14)
            }
            RunLoop.current.run(until:Date().addingTimeInterval(0.8))
        } else { HostApp.main() }
    }
}
