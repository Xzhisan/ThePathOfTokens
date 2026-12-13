import Foundation

enum MedalGroup: String, CaseIterable, Sendable {
    case distance = "累计里程", peak = "单日突破", streak = "持续使用", explore = "多元探索"
}

struct Medal: Identifiable, Sendable {
    enum Measure: Sendable {
        case lifetime, peak, billionDays, streak, month, simultaneous, sources, dailyModels, models, duetDays
    }
    let id: String, group: MedalGroup, name: String, symbol: String, rule: String
    let measure: Measure, target: Int64
    init(_ id: String, _ group: MedalGroup, _ name: String, _ symbol: String, _ rule: String,
         _ measure: Measure, _ target: Int64) {
        self.id = id; self.group = group; self.name = name; self.symbol = symbol
        self.rule = rule; self.measure = measure; self.target = target
    }
    static let catalog = [
        Medal("total1", .distance, "初见星光", "sparkle", "累计使用 1 亿 Token", .lifetime, 100_000_000),
        Medal("total10", .distance, "进入轨道", "paperplane.fill", "累计使用 10 亿 Token", .lifetime, 1_000_000_000),
        Medal("total100", .distance, "百亿航程", "moon.stars.fill", "累计使用 100 亿 Token", .lifetime, 10_000_000_000),
        Medal("total500", .distance, "穿越星河", "globe.asia.australia.fill", "累计使用 500 亿 Token", .lifetime, 50_000_000_000),
        Medal("total1000", .distance, "千亿宇宙", "sparkles", "累计使用 1,000 亿 Token", .lifetime, 100_000_000_000),
        Medal("peak5", .peak, "加速", "hare.fill", "单日达到 5 亿 Token", .peak, 500_000_000),
        Medal("peak10", .peak, "破壁", "bolt.fill", "单日达到 10 亿 Token", .peak, 1_000_000_000),
        Medal("gold", .peak, "金色一天", "sun.max.fill", "单日达到 15 亿 Token", .peak, GoldDay.minimum),
        Medal("peakX", .peak, "十次登顶", "mountain.2.fill", "累计 10 天单日达到 10 亿 Token", .billionDays, 10),
        Medal("radiant", .peak, "流光溢彩", "crown.fill", "单日达到 20 亿 Token", .peak, GoldDay.radiant),
        Medal("week", .streak, "一周不落", "7.circle.fill", "连续 7 天有用量", .streak, 7),
        Medal("month", .streak, "完美月份", "calendar.badge.checkmark", "同一自然月每天都有用量", .month, 1),
        Medal("streak30", .streak, "三十而立", "30.circle.fill", "连续 30 天有用量", .streak, 30),
        Medal("streak100", .streak, "百日同行", "infinity", "连续 100 天有用量", .streak, 100),
        Medal("streak180", .streak, "长跑健将", "figure.run", "连续 180 天有用量", .streak, 180),
        Medal("duet", .explore, "双重奏", "square.on.square.fill", "同一天使用 2 个不同来源", .simultaneous, 2),
        Medal("daily5", .explore, "五重奏", "hifispeaker.2.fill", "同一天使用 5 种已知模型", .dailyModels, 5),
        Medal("duet10", .explore, "协作常客", "person.2.fill", "累计 10 天同时使用至少 2 个来源", .duetDays, 10),
        Medal("models20", .explore, "模型收藏家", "square.grid.3x3.fill", "累计使用 20 种已知模型", .models, 20),
        Medal("sources3", .explore, "三方会师", "triangle.fill", "累计使用 3 个不同来源", .sources, 3)
    ]
}

struct MedalStatus: Identifiable, Sendable {
    let medal: Medal, value: Int64, goal: Int64, date: String?
    var id: String { medal.id }
    var unlocked: Bool { date != nil }
    var fraction: Double { unlocked ? 1 : min(0.999, Double(value) / Double(goal)) }
    var progress: String {
        switch medal.measure {
        case .lifetime, .peak:
            let target = String(goal / 100_000_000)
            if !unlocked && goal - value < 1_000_000 {
                return "还差 " + (goal-value).formatted() + " Token"
            }
            let used = String(format:"%.2f", min(Double(goal) / 100_000_000 - 0.01, Double(value) / 100_000_000))
            return used + " / " + target + " 亿"
        default: return "\(value) / \(goal)"
        }
    }
    var detail: String {
        if let date { return date + "  首次获得" }
        switch medal.measure {
        case .lifetime, .peak: return "还差 " + (goal - value).formatted() + " Token"
        case .month: return "最佳月份已记录 " + progress + " 天"
        case .streak: return "最长连续 " + progress + " 天"
        case .billionDays, .duetDays: return "已达标 " + progress + " 天"
        default: return "已记录 " + progress
        }
    }
}

/// Deterministic replay. Only measured, positive rows participate. No estimates,
/// extra Work subtotal, selected metric, visible range or local time zone.
struct AwardBook: Sendable {
    let medals: [MedalStatus], active: Int, bestStreak: Int64, peak: Int64, complete: Bool
    let through: String
    var earned: [MedalStatus] { medals.filter(\.unlocked) }
    var dates: [String:String] { Dictionary(uniqueKeysWithValues: earned.compactMap { m in m.date.map { (m.id, $0) } }) }
    var latest: MedalStatus? { earned.max { ($0.date ?? "") < ($1.date ?? "") } }
    var next: MedalStatus? { medals.filter { !$0.unlocked }.max { $0.fraction < $1.fraction } }

    init(days: [PhoneDay], updated: Double, complete: Bool) {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 8 * 3600)!
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.calendar = calendar; fmt.timeZone = calendar.timeZone; fmt.dateFormat = "yyyy-MM-dd"
        let end = fmt.string(from: min(Date(), Date(timeIntervalSince1970: updated)))
        through = end; self.complete = complete
        var first = [String:String]()
        var stats = [Medal.Measure:Int64]()
        var knownSources = Set<String>(), knownModels = Set<String>()
        var last: Date?, run: Int64 = 0, count = 0, monthCount: Int64 = 0
        var bestMonthSize: Int64 = 31
        // Duplicates are alternate snapshots of a day. Do not add them together.
        var daily = [String: PhoneDay]()
        for item in days where item.day <= end && item.day.utf8.count == 10 && !item.sources.isEmpty {
            if let previous = daily[item.day], previous.dailyTotal >= item.dailyTotal { continue }
            daily[item.day] = item
        }
        for key in daily.keys.sorted() {
            guard let current = daily[key], current.dailyTotal > 0,
                  let date = fmt.date(from:key), fmt.string(from:date) == key else { continue }
            let total = current.dailyTotal
            let positive = current.sources.filter { $0.tokens > 0 }
            let providers = Set(positive.map(\.provider)).subtracting(["", "unknown"])
            var models = Set<String>()
            for source in positive {
                for model in source.models where model.tokens > 0 {
                    let name = model.name.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                    if !["", "unknown", "未标注", "未知", "其他", "other", "codex auto review", "codex-auto-review"].contains(name) {
                        models.insert(name)
                    }
                }
            }
            knownSources.formUnion(providers); knownModels.formUnion(models)
            run = last?.addingTimeInterval(86_400) == date ? run + 1 : 1
            monthCount = last.map { calendar.isDate($0, equalTo: date, toGranularity: .month) } == true ? monthCount + 1 : 1
            let monthSize = Int64(calendar.range(of: .day, in: .month, for: date)!.count)
            if monthCount * bestMonthSize > stats[.month,default:0] * monthSize {
                stats[.month] = monthCount; bestMonthSize = monthSize
            }
            count += 1; last = date
            stats[.lifetime, default: 0] += total
            stats[.peak] = max(stats[.peak] ?? 0, total)
            if total >= 1_000_000_000 { stats[.billionDays, default: 0] += 1 }
            stats[.streak] = max(stats[.streak] ?? 0, run)
            stats[.simultaneous] = max(stats[.simultaneous] ?? 0, Int64(providers.count))
            stats[.sources] = Int64(knownSources.count)
            stats[.dailyModels] = max(stats[.dailyModels] ?? 0, Int64(models.count))
            stats[.models] = Int64(knownModels.count)
            if providers.count >= 2 { stats[.duetDays, default: 0] += 1 }
            for medal in Medal.catalog where first[medal.id] == nil {
                let goal = medal.measure == .month ? bestMonthSize : medal.target
                if stats[medal.measure, default: 0] >= goal { first[medal.id] = key }
            }
        }
        active = count; bestStreak = stats[.streak, default: 0]; peak = stats[.peak, default: 0]
        medals = Medal.catalog.map {
            MedalStatus(medal: $0, value: stats[$0.measure, default: 0],
                        goal: $0.measure == .month ? bestMonthSize : $0.target, date: first[$0.id])
        }
    }
}

#if os(macOS)
extension AwardBook {
    init(local: Snapshot) {
        let end = Calendar8.key(Date(timeIntervalSince1970: local.updated))
        let dates = local.recordedDays.filter { Calendar8.validDay($0, through: end) }.compactMap(Calendar8.iso.date(from:))
        self.init(days: PhoneSnapshot.dayRows(local, dates: dates), updated: local.updated, complete: local.remaining == 0)
    }

    // Persist just the first dates, never a second copy of the user's activity.
    // Replaying the history corrects dates after imports and deduplication.
    static func refresh(_ snapshot: Snapshot, in root: URL = Snapshot.base) throws {
        guard !snapshot.projectedScope, snapshot.metric == .all, snapshot.remaining == 0 else { return }
        let file = root.appendingPathComponent("achievements-v1.json")
        let encoder = JSONEncoder(); encoder.outputFormatting = [.sortedKeys]
        let data = try encoder.encode(AwardBook(local: snapshot).dates)
        if (try? Data(contentsOf: file)) != data { try data.write(to: file, options: .atomic) }
    }
}
#endif
