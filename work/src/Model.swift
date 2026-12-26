import SwiftUI
import Darwin
#if canImport(AppKit)
import AppKit
#endif

enum AppTheme: String, Codable, CaseIterable, Identifiable {
    case system, light, dark
    var id: Self { self }
    var title: String {
        switch self {
        case .system: return "跟随系统"
        case .light: return "浅色"
        case .dark: return "深色"
        }
    }
    var icon: String {
        switch self {
        case .system: return "circle.lefthalf.filled"
        case .light: return "sun.max"
        case .dark: return "moon.stars"
        }
    }
    var colorScheme: ColorScheme? {
        switch self {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }
    #if canImport(AppKit)
    var nsAppearance: NSAppearance? {
        switch self {
        case .system: return nil
        case .light: return NSAppearance(named: .aqua)
        case .dark: return NSAppearance(named: .darkAqua)
        }
    }
    #endif
    static let changed = Notification.Name(TokenAtlasIdentity.base + ".themeChanged")
    static var file: URL { Snapshot.base.appendingPathComponent("theme-appearance.json") }
    static func read(at url: URL = file) -> Self {
        guard let data = try? Data(contentsOf: url),
              let mode = try? JSONDecoder().decode(Self.self, from: data) else { return .dark }
        return mode
    }
    func write(to url: URL = Self.file) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONEncoder().encode(self).write(to: url, options: .atomic)
    }
}

enum TokenAtlasIdentity {
    static let base = Bundle.main.object(forInfoDictionaryKey: "TokenAtlasBundlePrefix") as? String
        ?? ProcessInfo.processInfo.environment["TOKENATLAS_BUNDLE_PREFIX"]
        ?? "org.example.TokenAtlas"
    static let widgetKind = Bundle.main.object(forInfoDictionaryKey: "TokenAtlasWidgetKind") as? String ?? base + ".dailyUsage"
}

enum Calendar8 {
    static let zone = TimeZone(secondsFromGMT: 8*3600)!
    static let clock: Calendar = { var c = Calendar(identifier: .gregorian); c.timeZone = zone; return c }()
    static func formatter(_ pattern: String) -> DateFormatter {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.timeZone = zone; f.dateFormat = pattern
        return f
    }
    static let iso = formatter("yyyy-MM-dd"), hm = formatter("HH:mm"), md = formatter("MM.dd")
    static func day(_ date: Date, _ offset: Int = 0) -> Date { clock.date(byAdding: .day, value: offset, to: clock.startOfDay(for: date))! }
    static func key(_ date: Date) -> String { iso.string(from: date) }
    static func validDay(_ key: String, through today: String) -> Bool {
        guard key.utf8.count == 10, key <= today else { return false }
        let fields = key.utf8.split(separator: 45)
        guard fields.count == 3, fields[0].count == 4, fields[1].count == 2, fields[2].count == 2,
              fields.allSatisfy({ $0.allSatisfy { (48...57).contains($0) } }) else { return false }
        let numbers = fields.map { $0.reduce(0) { $0 * 10 + Int($1 - 48) } }
        let year = numbers[0], month = numbers[1], day = numbers[2]
        guard year > 0, (1...12).contains(month), day > 0 else { return false }
        switch month {
        case 2: return day <= 28 || (day == 29 && year.isMultiple(of: 4) && (!year.isMultiple(of: 100) || year.isMultiple(of: 400)))
        case 4, 6, 9, 11: return day <= 30
        default: return day <= 31
        }
    }
    static func weekStart(_ date: Date) -> Date { day(date, -((clock.component(.weekday, from: date)+5)%7)) }
}
enum HeatmapRange: Int, Codable, CaseIterable {
    case halfYear = 26, year = 52, twoYears = 104

    var title: String {
        switch self {
        case .halfYear: return "近半年"
        case .year: return "近一年"
        case .twoYears: return "近两年"
        }
    }

    static var file: URL { Snapshot.base.appendingPathComponent("heatmap-range.json") }

    static func read(at url: URL = file) -> Self {
        guard let data = try? Data(contentsOf: url),
              let range = try? JSONDecoder().decode(Self.self, from: data) else { return .year }
        return range
    }

    func write(to url: URL = Self.file) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONEncoder().encode(self).write(to: url, options: .atomic)
    }

    func pageOption(for day: String) -> String { "heat-\(rawValue)-\(day)" }

    func day(fromPageOption option: String?) -> Date? {
        let prefix = "heat-\(rawValue)-"
        guard let option, option.hasPrefix(prefix) else { return nil }
        let key = String(option.dropFirst(prefix.count))
        guard Calendar8.validDay(key, through: "9999-12-31") else { return nil }
        return Calendar8.iso.date(from: key)
    }
}

/// Columns start on Monday and are numbered from the oldest week. Only visible
/// weeks get hit targets; changing the range never shrinks them to 104 tiny cells.
struct HeatmapViewport {
    let weeksPerPage: Int, pageCount: Int, page: Int

    init(range: HeatmapRange, plotWidth: CGFloat, focusIndex: Int?) {
        let capacity = plotWidth >= 520 ? 52 : plotWidth >= 260 ? 26 : 13
        weeksPerPage = min(range.rawValue, capacity)
        pageCount = range.rawValue / weeksPerPage
        if let focusIndex, (0..<(range.rawValue * 7)).contains(focusIndex) {
            page = focusIndex / (weeksPerPage * 7)
        } else {
            page = pageCount - 1
        }
    }

    var startWeek: Int { page * weeksPerPage }
    var dayOffset: Int { startWeek * 7 }
    var days: Range<Int> { dayOffset..<(dayOffset + weeksPerPage * 7) }

    func dayIndex(onPage next: Int, todayIndex: Int) -> Int? {
        guard (0..<pageCount).contains(next) else { return nil }
        return min((next + 1) * weeksPerPage * 7 - 1, todayIndex)
    }
}

// A snapshot is replaced as a unit by the collector. Keep its display projections in
// memory only; different dates and WidgetKit timeline entries can share the same input.
final class SnapshotProjections {
    private let lock = NSLock()
    private var chartDay: Date?
    private var charts: [Int: UsageChart] = [:]
    private var cumulative: [PlatformID?: TokenMix]?
    private var allTime: Int64?
    private var selectedShares: (key: String, data: ShareData)?
    private var activity: (day: String, rows: [SourceActivity])?

    func sourceActivity(on day: String, build: () -> [SourceActivity]) -> [SourceActivity] {
        lock.withLock {
            if let activity, activity.day == day { return activity.rows }
            let rows = build()
            activity = (day, rows)
            return rows
        }
    }

    func shares(on key: String, build: () -> ShareData) -> ShareData {
        if let hit = lock.withLock({ selectedShares }), hit.key == key { return hit.data }
        let value = build()
        lock.withLock { selectedShares = (key, value) }
        return value
    }

    func chart(day: Date, weeks: Int, build: () -> UsageChart) -> UsageChart {
        lock.withLock {
            if chartDay != day { chartDay = day; charts.removeAll() }
            if let value = charts[weeks] { return value }
            let value = build()
            charts[weeks] = value
            return value
        }
    }

    func mixes(build: () -> [PlatformID?: TokenMix]) -> [PlatformID?: TokenMix] {
        lock.withLock {
            if let cumulative { return cumulative }
            let value = build()
            cumulative = value
            return value
        }
    }

    func lifetime(build: () -> Int64) -> Int64 {
        lock.withLock {
            if let allTime { return allTime }
            let value = build()
            allTime = value
            return value
        }
    }
}

struct UsageBar {
    let day: Date, key: String, total: Int64, amounts: [Int64]
    let label: String?
}

final class UsageChart {
    let first: Date
    let dates: [Date], keys: [String], heatTotals: [Int64], rarities: [UsageRarity]
    let relative: Bool, metric: AtlasMetric
    let goldIndices: [Int]
    let monthLabels: [Int: String]
    let bars: [UsageBar], peak: Int64
    let todayIndex: Int

    init(snapshot: Snapshot, today: Date, weeks: Int) {
        let first = Calendar8.day(Calendar8.weekStart(today), -(weeks - 1) * 7)
        self.first = first
        // UTC+8 has a fixed offset, so every local day has 86,400 seconds.
        let currentIndex = Int(today.timeIntervalSince(first) / 86400)
        todayIndex = currentIndex
        let dates = (0..<(weeks * 7)).map { first.addingTimeInterval(Double($0) * 86400) }
        self.dates = dates
        let keys = dates.map(Calendar8.key)
        self.keys = keys
        let totals = keys.enumerated().map { i, key in i <= currentIndex ? snapshot.total(on: key) : 0 }
        heatTotals = totals
        goldIndices = snapshot.metric == .all ? totals.indices.filter { GoldDay.qualifies(totals[$0]) } : []
        relative = snapshot.relative || snapshot.metric == .events
        metric = snapshot.metric
        if relative {
            let reference = snapshot.recordedDays.filter { $0 < Calendar8.key(today) }.map { snapshot.total(on:$0) }.filter { $0>0 }.sorted()
            rarities = totals.map { UsageRarity.relative($0, reference: reference) }
        } else { rarities = totals.map(UsageRarity.forTokens) }

        var months: [Int: String] = [:], last = -4
        for week in 0..<weeks {
            let date = dates[week * 7]
            if week - last >= 3, week < weeks - 1,
               week == 0 || Calendar8.clock.component(.day, from: date) <= 7 {
                months[week] = String(Calendar8.clock.component(.month, from: date)) + "月"
                last = week
            }
        }
        monthLabels = months
        let bars = (0..<14).map { index -> UsageBar in
            let day = today.addingTimeInterval(Double(index - 13) * 86400)
            let key = Calendar8.key(day)
            let amounts = PlatformID.allCases.map { snapshot.amount($0, on: key) }
            let label = index == 13 ? "今天" : index == 0 || index == 6 ? Calendar8.md.string(from: day) : nil
            return UsageBar(day: day, key: key, total: snapshot.total(on: key), amounts: amounts, label: label)
        }
        self.bars = bars
        peak = bars.map(\.total).max() ?? 0
    }

    func index(of selected: Date) -> Int? {
        let index = Int(floor(selected.timeIntervalSince(first) / 86400))
        return dates.indices.contains(index) ? index : nil
    }
}

private final class SnapshotReader {
    private struct Stamp: Equatable {
        let device: dev_t, inode: ino_t, size: off_t
        let seconds: Int, nanos: Int, changedSeconds: Int, changedNanos: Int
        init(_ info: stat) {
            device = info.st_dev; inode = info.st_ino; size = info.st_size
            seconds = info.st_mtimespec.tv_sec; nanos = info.st_mtimespec.tv_nsec
            changedSeconds = info.st_ctimespec.tv_sec; changedNanos = info.st_ctimespec.tv_nsec
        }
    }

    private let lock = NSLock()
    private var last: (Stamp, Snapshot)?

    func read(_ url: URL) -> Snapshot? {
        lock.withLock {
            guard let handle = try? FileHandle(forReadingFrom: url) else { return nil }
            defer { try? handle.close() }
            var info = stat()
            guard fstat(handle.fileDescriptor, &info) == 0 else { return nil }
            let stamp = Stamp(info)
            if let (lastStamp, value) = last, stamp == lastStamp { return value }
            guard let bytes = try? handle.readToEnd(),
                  let value = try? JSONDecoder().decode(Snapshot.self, from: bytes) else { return nil }
            last = (stamp, value)
            return value
        }
    }
}

// These settings diagnostics only describe the Mac that produced this summary.
// Neither the iPhone nor the multi-Mac payload contains SourceDiscovery.
struct ClaudeLocation: Codable, Identifiable {
    let name: String
    let path: String?
    let enabled: Bool
    let files, indexed: Int
    let total, today: Int64
    let parts: [Int64]
    let lastDay: String?
    var id: String { path ?? "unattributed" }
    var suggested: Bool { !enabled && path != nil }
    var missingParts: Int64 {
        var left = total
        guard parts.count == 4, total >= 0 else { return total }
        for value in parts {
            guard value >= 0, value <= left else { return total }
            left -= value
        }
        return left
    }
}

struct CodexCoverage: Codable {
    let homes, files, indexed: Int
}

struct SourceDiscovery: Codable {
    var claudeLocations: [ClaudeLocation]? = nil
    var codexCoverage: CodexCoverage? = nil
    let paths: [String]
    let hasUsage: Bool
    let hasBalance: Bool
}

struct SourceActivity: Identifiable, Equatable {
    enum Group: Int, CaseIterable {
        case recent, historical, unconfirmed

        var title: String {
            switch self {
            case .recent: return "近30天使用过"
            case .historical: return "历史使用过"
            case .unconfirmed: return "已检测到，暂无使用记录"
            }
        }
    }

    let provider: PlatformID
    var group: Group = .unconfirmed
    var lastUsedDay: String?
    var recentTokens: Int64 = 0
    var totalTokens: Int64 = 0
    var id: PlatformID { provider }

    static func precedes(_ lhs: Self, _ rhs: Self) -> Bool {
        if lhs.group != rhs.group { return lhs.group.rawValue < rhs.group.rawValue }
        if lhs.lastUsedDay != rhs.lastUsedDay { return (lhs.lastUsedDay ?? "") > (rhs.lastUsedDay ?? "") }
        let a = lhs.group == .recent ? lhs.recentTokens : lhs.totalTokens
        let b = rhs.group == .recent ? rhs.recentTokens : rhs.totalTokens
        return a == b ? lhs.provider.rawValue < rhs.provider.rawValue : a > b
    }
}

struct SourceMetrics: Codable {
    let cursorActiveDates: [String]?
    let cursorCostUSD: [String:Double]?

    init(from decoder: Decoder) throws {
        // Older adapters could attach arbitrary extra metrics; a malformed optional
        // Cursor field must never prevent the main token snapshot from loading.
        let fields = try? decoder.container(keyedBy: CodingKeys.self)
        cursorActiveDates = try? fields?.decode([String].self, forKey: .cursorActiveDates)
        cursorCostUSD = try? fields?.decode([String:Double].self, forKey: .cursorCostUSD)
    }
}

struct Snapshot: Codable {
    let updated: Double, reportAt: Double?, remaining: Int, issues: [String]
    let codexAvailable: Bool, antiLive: Bool, antiAvailable: Bool
    let leaderboardRank:Int?
    let leaderboardDay:String?
    var adapterIssues: [String]? = nil
    var sourceDiscovery: [String: SourceDiscovery]? = nil { didSet { projections = SnapshotProjections() } }
    var sourceMetrics: SourceMetrics? = nil { didSet { projections = SnapshotProjections() } }
    var lastActivityDays: [String: String]? = nil { didSet { projections = SnapshotProjections() } }
    var codexUnmeteredActivity: [String: Double]? = nil { didSet { projections = SnapshotProjections() } }
    var workActivityWithoutTokens: [String: Double]? = nil
    let balances:[Balance]?
    let extraDays:[String:[String:[String:Int64]]]?
    let models: [String:[[String:Int64]]]?
    let days: [String: [Int64]]
    var tokenParts: [String:[String:[Int64]]]? = nil {
        didSet { projections = SnapshotProjections() }
    }
    var quotaTracks: [String:[QuotaTrack]]? = nil
    var expiredBalances: [Balance]? = nil { didSet { projections = SnapshotProjections() } }
    var sessionRanks: SessionRanks? = nil
    var workDays: [String:Int64]? = nil
    var importMarks: [String:[String:String]]? = nil
    var damagedRows: [String:Int]? = nil
    var meterTimes: [String:Double]? = nil
    var projectedScope = false
    var metric = AtlasMetric.all
    var relative = false
    var projections = SnapshotProjections()

    private enum CodingKeys: String, CodingKey {
        case updated, reportAt, remaining, issues, codexAvailable, antiLive, antiAvailable
        case leaderboardRank, leaderboardDay, adapterIssues, sourceDiscovery, sourceMetrics, lastActivityDays, balances, extraDays, models, days
        case workDays, importMarks, damagedRows, meterTimes
        case tokenParts, quotaTracks, expiredBalances, sessionRanks, codexUnmeteredActivity, workActivityWithoutTokens
    }

    var recordedDays: [String] {
        Set(days.keys).union((extraDays ?? [:]).values.flatMap { $0.keys }).sorted()
    }

    func sourceActivity(asOf date: Date) -> [SourceActivity] {
        let today = Calendar8.key(date)
        return projections.sourceActivity(on: today) {
            let first = Calendar8.key(Calendar8.day(date, -29))
            var rows: [PlatformID: SourceActivity] = [:]
            var validDays: [String: Bool] = [:]
            func valid(_ day: String) -> Bool {
                if let result = validDays[day] { return result }
                let result = Calendar8.validDay(day, through: today)
                validDays[day] = result
                return result
            }
            func observe(_ provider: PlatformID, on day: String, tokens: Int64 = 0) {
                guard valid(day) else { return }
                var row = rows[provider] ?? SourceActivity(provider: provider)
                if day > (row.lastUsedDay ?? "") {
                    row.lastUsedDay = day
                    row.group = day >= first ? .recent : .historical
                }
                row.totalTokens += tokens
                if day >= first { row.recentTokens += tokens }
                rows[provider] = row
            }
            // Locations, account records and billing evidence establish detection only.
            var detected = Set(sourceDiscovery?.keys.compactMap(PlatformID.init(rawValue:)) ?? [])
            detected.formUnion(((balances ?? []) + (expiredBalances ?? [])).compactMap { PlatformID(rawValue: $0.provider) })
            if reportAt != nil { detected.insert(.anti) }
            if sourceMetrics?.cursorCostUSD?.isEmpty == false { detected.insert(.cursor) }
            for provider in detected { rows[provider] = SourceActivity(provider: provider) }

            for (day, counts) in days where counts.count == 2 {
                if counts[0] > 0 { observe(.codex, on: day, tokens: counts[0]) }
                if counts[1] > 0 { observe(.anti, on: day, tokens: counts[1]) }
            }
            for (id, dates) in extraDays ?? [:] {
                guard let provider = PlatformID(rawValue: id), provider != .codex, provider != .anti else { continue }
                for (day, models) in dates {
                    let tokens = models.values.reduce(0, +)
                    if tokens > 0 { observe(provider, on: day, tokens: tokens) }
                }
            }
            for (id, day) in lastActivityDays ?? [:] {
                if let provider = PlatformID(rawValue: id) { observe(provider, on: day) }
            }
            // Legacy sources supply local event dates too. The Work cloud catalog can
            // change from another device, so its timestamps cannot date local usage.
            for day in sourceMetrics?.cursorActiveDates ?? [] { observe(.cursor, on: day) }
            for (day, timestamp) in codexUnmeteredActivity ?? [:] where timestamp > 0 { observe(.codex, on: day) }
            return rows.values.sorted(by: SourceActivity.precedes)
        }
    }

    private func mixAmount(_ source: PlatformID, key: String) -> Int64 {
        if source == .codex || source == .anti {
            let row = days[key] ?? []
            return row.indices.contains(source.index) ? row[source.index] : 0
        }
        return amount(source, on: key)
    }

    private var cumulativeMixes: [PlatformID?: TokenMix] {
        projections.mixes {
            var rows = [PlatformID?: TokenMix]()
            for key in recordedDays {
                for p in PlatformID.allCases {
                    let total = mixAmount(p, key: key)
                    guard total > 0 else { continue }
                    rows[p, default: TokenMix()].add(total: total, parts: tokenParts?[key]?[p.rawValue])
                }
            }
            var all = TokenMix()
            for mix in rows.values {
                for i in all.counts.indices { all.counts[i] += mix.counts[i] }
            }
            rows[nil] = all
            return rows
        }
    }

    private func rankedSources(_ amounts: [PlatformID: Int64]) -> [PlatformID] {
        amounts.sorted { lhs, rhs in
            lhs.value == rhs.value ? lhs.key.rawValue < rhs.key.rawValue : lhs.value > rhs.value
        }.map(\.key)
    }

    var lifetimeSources: [PlatformID] {
        let mixes = cumulativeMixes
        return rankedSources(PlatformID.allCases.reduce(into: [:]) { totals, provider in
            if let mix = mixes[provider] { totals[provider] = mix.total }
        })
    }

    var detectedSources: [PlatformID] {
        var found = Set(sourceDiscovery?.keys.compactMap(PlatformID.init(rawValue:)) ?? [])
        let used = lifetimeSources
        found.formUnion(used)
        found.formUnion(((balances ?? []) + (expiredBalances ?? [])).compactMap { PlatformID(rawValue: $0.provider) })
        if sourceMetrics?.cursorActiveDates?.isEmpty == false || sourceMetrics?.cursorCostUSD?.isEmpty == false { found.insert(.cursor) }
        if reportAt != nil { found.insert(.anti) }
        if codexUnmeteredActivity?.isEmpty == false || workActivityWithoutTokens?.isEmpty == false { found.insert(.codex) }
        return used + found.subtracting(used).sorted { $0.rawValue < $1.rawValue }
    }

    func balancesByUsage(_ items: [Balance]) -> [Balance] {
        let order = Dictionary(uniqueKeysWithValues: lifetimeSources.enumerated().map { ($0.element.rawValue, $0.offset) })
        return items.sorted {
            (order[$0.provider] ?? Int.max, $0.provider, $0.id) < (order[$1.provider] ?? Int.max, $1.provider, $1.id)
        }
    }

    func tokenMix(day: Date?, provider: PlatformID?) -> TokenMix {
        guard let day else { return cumulativeMixes[provider] ?? TokenMix() }
        let key = Calendar8.key(day)
        var mix = TokenMix()
        for p in provider.map({ [$0] }) ?? PlatformID.allCases {
            mix.add(total: mixAmount(p, key: key), parts: tokenParts?[key]?[p.rawValue])
        }
        return mix
    }

    static let base: URL = {
        let home = String(cString: getpwuid(getuid()).pointee.pw_dir)
        return URL(fileURLWithPath: home).appendingPathComponent("Library/Application Support").appendingPathComponent(TokenAtlasIdentity.base)
    }()
    private static let reader = SnapshotReader()
    private static let panelReader = SnapshotReader()
    static func panel() -> Self? {
        let url = base.appendingPathComponent("panel.json")
        let summary = base.appendingPathComponent("summary.json")
        if let stamp = try? url.resourceValues(forKeys:[.contentModificationDateKey]).contentModificationDate,
           let full = try? summary.resourceValues(forKeys:[.contentModificationDateKey]).contentModificationDate,
           stamp >= full, let quick = panelReader.read(url) { return quick }
        return read()
    }
    var detailSnapshot: Self {
        guard !projectedScope, sessionRanks == nil, let full = Snapshot.read(), full.updated == updated else { return self }
        return full
    }
    static func read(_ file: URL? = nil) -> Self? {
        reader.read(file ?? base.appendingPathComponent("summary.json"))
    }

    func chart(ending date: Date, weeks: Int) -> UsageChart {
        let today = Calendar8.clock.startOfDay(for: date)
        return projections.chart(day: today, weeks: weeks) { UsageChart(snapshot: self, today: today, weeks: weeks) }
    }

    func shareData(on day: Date) -> ShareData {
        projections.shares(on: Calendar8.key(day)) { ShareData(snapshot: self, day: day) }
    }

    func parts(_ d: Date) -> (Int64, Int64) {
        guard let p = days[Calendar8.key(d)], p.count == 2 else { return (0,0) }
        return (p[0],p[1])
    }
    func amount(_ source: PlatformID, on key: String) -> Int64 {
        if source == .anti || source == .codex {
            guard let parts = days[key], parts.count == 2 else { return 0 }
            return parts[source.index]
        }
        return extraDays?[source.rawValue]?[key]?.values.reduce(0,+) ?? 0
    }
    func amount(_ source: PlatformID, on day: Date) -> Int64 {
        amount(source, on: Calendar8.key(day))
    }
    func sources(on day: Date) -> [PlatformID] {
        let key = Calendar8.key(day)
        return rankedSources(PlatformID.allCases.reduce(into: [:]) { totals, provider in
            let count = amount(provider, on: key)
            if count > 0 { totals[provider] = count }
        })
    }
    func total(on key: String) -> Int64 {
        let parts = days[key] ?? []
        let native: Int64 = parts.count == 2 ? parts[0] + parts[1] : 0
        return (extraDays ?? [:]).values.reduce(native) { $0 + ($1[key]?.values.reduce(0,+) ?? 0) }
    }
    func total(_ date: Date) -> Int64 { total(on: Calendar8.key(date)) }
    var lifetime: Int64 {
        projections.lifetime {
            let native = days.values.reduce(Int64(0)) { $0 + $1.reduce(0,+) }
            return (extraDays ?? [:]).values.reduce(native) { sum, rows in
                rows.values.reduce(sum) { $0 + $1.values.reduce(0,+) }
            }
        }
    }
    var coverageIssues: [String] {
        // Earlier collectors advertised both providers as mandatory, including a second
        // Anti-Gravity client. Specific read failures and retry notices still apply.
        issues.filter { $0 != "Codex 数据源不可用" && $0 != "Anti-Gravity 实时来源未全部就绪" }
    }

    var relevantAdapterIssues: [String] {
        let listed = adapterIssues ?? []
        guard sourceDiscovery == nil, !listed.isEmpty else { return listed }
        let found = Set(detectedSources)
        return listed.filter { issue in
            if issue.hasPrefix("Codex 额度 · ") { return found.contains(.codex) }
            if issue.hasPrefix("Antigravity 额度 · ") { return found.contains(.anti) }
            return true
        }
    }

    func partial(_ d: Date) -> Bool {
        if remaining > 0 || !coverageIssues.isEmpty || unmeteredCodexTime(on: d) != nil || unmeteredWorkTime(on: d) != nil { return true }
        // Legacy antiLive required *both* App and CLI. Only the newer contract can
        // distinguish report-only coverage from a working single client.
        guard sourceDiscovery != nil, !antiLive, let cutoff = reportAt else { return false }
        return Calendar8.key(d) >= Calendar8.key(Date(timeIntervalSince1970: cutoff))
    }

    func unmeteredCodexTime(on day: Date) -> Date? {
        codexUnmeteredActivity?[Calendar8.key(day)].map { Date(timeIntervalSince1970: $0) }
    }

    func unmeteredWorkTime(on day: Date) -> Date? {
        workActivityWithoutTokens?[Calendar8.key(day)].map { Date(timeIntervalSince1970: $0) }
    }
}
func compact(_ number: Int64) -> String {
    let v = Double(number)
    if number >= 100_000_000 { return String(format: "%.2f 亿",v/100_000_000) }
    if number >= 10_000 { return String(format: "%.1f 万",v/10_000) }
    return String(number)
}
enum Ink {
    static func adaptive(dark: (Double, Double, Double, Double), light: (Double, Double, Double, Double)) -> Color {
        #if canImport(AppKit)
        return Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            let c = isDark ? dark : light
            return NSColor(srgbRed: c.0, green: c.1, blue: c.2, alpha: c.3)
        })
        #else
        return Color(.sRGB, red: dark.0, green: dark.1, blue: dark.2, opacity: dark.3)
        #endif
    }

    static let bg = adaptive(dark: (0.065, 0.085, 0.115, 1), light: (0.969, 0.973, 0.980, 1))
    static let surface = adaptive(dark: (0.085, 0.110, 0.148, 1), light: (1.0, 1.0, 1.0, 1))
    static let text = adaptive(dark: (0.945, 0.961, 0.98, 1), light: (0.095, 0.125, 0.175, 1))
    static let mute = adaptive(dark: (0.66, 0.71, 0.77, 1), light: (0.39, 0.44, 0.51, 1))
    static let hairline = adaptive(dark: (1, 1, 1, 0.09), light: (0.095, 0.125, 0.175, 0.11))
    static let border = adaptive(dark: (1, 1, 1, 0.20), light: (0.095, 0.125, 0.175, 0.20))
    static let gridLine = adaptive(dark: (1, 1, 1, 0.12), light: (0.095, 0.125, 0.175, 0.12))
    static let selectionStroke = adaptive(dark: (1, 1, 1, 1), light: (0.095, 0.125, 0.175, 0.92))
    static let levels = [
        adaptive(dark: (0.155, 0.192, 0.24, 1), light: (0.875, 0.898, 0.925, 1)),
        adaptive(dark: (0.22, 0.38, 0.56, 1), light: (0.20, 0.42, 0.68, 1)),
        adaptive(dark: (0.15, 0.56, 0.63, 1), light: (0.10, 0.53, 0.60, 1)),
        adaptive(dark: (0.36, 0.78, 0.68, 1), light: (0.12, 0.60, 0.49, 1)),
        adaptive(dark: (0.98, 0.86, 0.57, 1), light: (0.74, 0.49, 0.04, 1))
    ]
    static let orange = adaptive(dark: (1, 0.6, 0.36, 1), light: (0.85, 0.38, 0.12, 1))
    static let warm = levels[4]
}

enum PlatformID:String,Codable,CaseIterable,Identifiable {
    case codex, anti, devin, cursor, deepseek, claude, gemini, openai, grok, kimi, qwen
    case workbuddy, codebuddy, hunyuan, tokenhub, doubao, opencode, cline, roocode, kilocode, copilot
    var id: String { rawValue }
    var tint:Color {
        switch self {
        case .codex: return Ink.adaptive(dark: (0.43, 0.70, 1, 1), light: (0.17, 0.48, 0.86, 1))
        case .anti: return Ink.adaptive(dark: (0.78, 0.62, 0.99, 1), light: (0.50, 0.31, 0.82, 1))
        case .devin: return Ink.levels[3]
        case .cursor: return Ink.adaptive(dark: (0.84, 0.84, 0.84, 1), light: (0.33, 0.37, 0.43, 1))
        case .deepseek: return Ink.adaptive(dark: (0.38, 0.55, 1, 1), light: (0.22, 0.40, 0.86, 1))
        case .claude: return Ink.orange
        case .gemini: return Ink.adaptive(dark: (0.91, 0.58, 0.78, 1), light: (0.74, 0.28, 0.56, 1))
        case .openai: return Ink.adaptive(dark: (0.38, 0.8, 0.79, 1), light: (0.08, 0.57, 0.56, 1))
        case .grok: return Ink.adaptive(dark: (0.80, 0.82, 0.90, 1), light: (0.36, 0.40, 0.52, 1))
        case .kimi: return Ink.warm
        case .qwen: return Ink.adaptive(dark: (0.63, 0.58, 0.94, 1), light: (0.42, 0.36, 0.78, 1))
        case .workbuddy: return Ink.adaptive(dark: (0.45, 0.77, 0.93, 1), light: (0.14, 0.54, 0.76, 1))
        case .codebuddy: return Ink.adaptive(dark: (0.57, 0.64, 0.97, 1), light: (0.32, 0.41, 0.82, 1))
        case .hunyuan: return Ink.adaptive(dark: (0.29, 0.70, 0.96, 1), light: (0.10, 0.50, 0.80, 1))
        case .tokenhub: return Ink.adaptive(dark: (0.24, 0.68, 0.87, 1), light: (0.08, 0.49, 0.69, 1))
        case .doubao: return Ink.adaptive(dark: (0.39, 0.81, 0.65, 1), light: (0.12, 0.58, 0.42, 1))
        case .opencode: return Ink.adaptive(dark: (0.90, 0.76, 0.64, 1), light: (0.66, 0.45, 0.28, 1))
        case .cline: return Ink.adaptive(dark: (0.50, 0.82, 0.93, 1), light: (0.14, 0.56, 0.72, 1))
        case .roocode: return Ink.adaptive(dark: (0.93, 0.67, 0.49, 1), light: (0.76, 0.41, 0.18, 1))
        case .kilocode: return Ink.adaptive(dark: (0.99, 0.84, 0.43, 1), light: (0.76, 0.54, 0.06, 1))
        case .copilot: return Ink.adaptive(dark: (0.75, 0.87, 0.99, 1), light: (0.24, 0.50, 0.78, 1))
        }
    }
    var name: String {
        switch self {
        case .anti: return "Anti-Gravity"
        case .deepseek: return "DeepSeek"
        case .openai: return "OpenAI API"
        case .workbuddy: return "WorkBuddy"
        case .codebuddy: return "CodeBuddy Code"
        case .hunyuan: return "腾讯混元 API"
        case .tokenhub: return "腾讯云 TokenHub"
        case .doubao: return "火山方舟 · 豆包"
        case .opencode: return "OpenCode"
        case .roocode: return "Roo Code"
        case .kilocode: return "Kilo Code"
        case .copilot: return "GitHub Copilot"
        default: return rawValue.capitalized
        }
    }
    var fallbackMark: String? {
        switch self {
        case .opencode, .cline, .roocode, .kilocode, .codebuddy: return "terminal"
        case .workbuddy, .copilot: return "sparkles"
        case .hunyuan, .tokenhub, .doubao: return "cloud"
        default: return nil
        }
    }
    var index:Int {self == .codex ? 0 : 1}
}

struct SourceMark: View {
    let provider: String
    var body: some View {
        if let symbol = PlatformID(rawValue: provider)?.fallbackMark {
            Image(systemName: symbol).resizable().scaledToFit().padding(2)
        } else {
            Image("mark-" + provider).resizable().interpolation(.high).scaledToFit()
        }
    }
}
struct ModelAmount: Identifiable {
    let id:String, value:Int64
    let variants:[String]
}
extension Snapshot {
    func breakdown(_ platform:PlatformID,on date:Date)->[ModelAmount] {
        let expected=amount(platform,on:date)
        let maps=models?[Calendar8.key(date)] ?? []
        var raw=(platform == .codex || platform == .anti) ? (maps.indices.contains(platform.index) ? maps[platform.index] : [:]) : (extraDays?[platform.rawValue]?[Calendar8.key(date)] ?? [:])
        let missing=expected-raw.values.reduce(0,+)
        if missing>0 { raw["unknown",default:0]+=missing }
        var amounts=[String:Int64](), variants=[String:[String]]()
        for (key,value) in raw where value>0 {
            let name=Self.modelName(key, for: platform)
            amounts[name,default:0]+=value
            variants[name,default:[]].append(key)
        }
        return amounts.map {ModelAmount(id:$0.key,value:$0.value,variants:variants[$0.key]!.sorted())}
            .sorted { $0.value == $1.value ? $0.id<$1.id : $0.value>$1.value }
    }
    static func modelName(_ raw:String, for platform:PlatformID)->String {
        if raw == "unknown" { return "未标注" }
        if raw == "codex-auto-review" { return "Codex Auto Review" }
        var parts=raw.split(separator:"-").map(String.init)
        guard !parts.isEmpty else {return raw}
        // Anti-Gravity supplies its generation model ID. Some distinct IDs include effort in the name.
        if platform != .anti, ["gemini","claude"].contains(parts[0]), let last=parts.last, ["xhigh","high","medium","low"].contains(last) { parts.removeLast() }
        if parts.first=="claude" && parts.count>=4 && parts[2...3].allSatisfy({ (1...2).contains($0.count) && Int($0) != nil }) {
            parts[2]+="."+parts[3];parts.remove(at:3)
        }
        return parts.map { part in
            switch part {
            case "gpt": return "GPT"
            case "xhigh": return "XHigh"
            default: return part.capitalized
            }
        }.joined(separator:" ")
    }
}
func percent(_ n:Int64,_ all:Int64)->String {
    guard all>0 else {return "—"}
    let p=Double(n)*100/Double(all)
    if p>0 && p<0.1 {return "<0.1%"}
    return String(format:"%.1f%%",p)
}

enum AtlasMetric: String, CaseIterable, Identifiable, Sendable {
    case all = "全部 Token", fresh = "非缓存输入＋输出", output = "仅输出", cache = "缓存读取", events = "计量次数"
    var id: Self { self }
    var unit: String { self == .events ? "次" : "Token" }
    func count(_ parts: [Int64]) -> Int64 {
        guard parts.count >= 3, parts.allSatisfy({ $0 >= 0 && $0 <= 100_000_000_000_000_000 }) else { return 0 }
        switch self {
        case .fresh: return parts[0]+parts[2]
        case .output: return parts[2]
        case .cache: return parts[1]
        case .events: return parts.count > 3 ? parts[3] : 0
        case .all: return parts[0]+parts[1]+parts[2]
        }
    }
}

struct AtlasIndex: Decodable, Sendable {
    struct Project: Decodable, Sendable {
        let name: String, days: [String:Int64], models: [String:Int64]
    }
    let updated: Double
    let hours: [String:[Int64]]
    let projects: [String:Project]
    let models: [String:[String:[String:[Int64]]]]
    static func read(for stamp: Double, at base: URL = Snapshot.base) -> Self? {
        guard let bytes = try? Data(contentsOf:base.appendingPathComponent("insights.json")),
              let ledger = try? JSONDecoder().decode(Self.self,from:bytes), ledger.updated == stamp else { return nil }
        return ledger
    }
}

extension Snapshot {
    func applying(_ lens: AtlasMetric, relative: Bool, index: AtlasIndex?) -> Snapshot {
        if lens == .all {
            var view = self
            if view.relative != relative { view.projections = SnapshotProjections(); view.relative = relative }
            return view
        }
        var values = [String:[Int64]](), names = [String:[[String:Int64]]]()
        var extra = [String:[String:[String:Int64]]]()
        for key in recordedDays {
            for p in PlatformID.allCases {
                let id = p.rawValue
                let metered = amount(p,on:key)
                guard metered>0 else { continue }
                var modelCounts = [String:Int64]()
                if !projectedScope, index?.updated == updated, let rows = index?.models[key]?[id] {
                    for (model,parts) in rows {
                        let n = lens.count(parts)
                        if n>0 { modelCounts[model] = n }
                    }
                }
                let classified = modelCounts.values.reduce(0,+)
                let split = tokenParts?[key]?[id] ?? []
                let total = lens == .events ? classified : min(metered,lens.count(split))
                guard total>0 else { continue }
                if classified > total { modelCounts = ["unknown":total] }
                else if total>classified { modelCounts["unknown",default:0] += total-classified }
                if p == .codex || p == .anti {
                    values[key,default:[0,0]][p.index] = total
                    names[key,default:[[:],[:]]][p.index] = modelCounts
                } else { extra[id,default:[:]][key] = modelCounts }
            }
        }
        return Snapshot(updated:updated,reportAt:nil,remaining:remaining,issues:issues,codexAvailable:codexAvailable,
                        antiLive:antiLive,antiAvailable:antiAvailable,leaderboardRank:nil,leaderboardDay:nil,
                        balances:nil,extraDays:extra,models:names,days:values,projectedScope:true,metric:lens,relative:relative)
    }
}
