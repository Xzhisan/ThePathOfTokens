import Foundation

enum DeviceUsageScope: Codable, Equatable, Hashable, Sendable {
    case local
    case all
    case device(UUID)
}

struct DeviceUsageCount: Codable, Equatable, Sendable {
    let total: Int64
    let models: [String: Int64]
    let parts: [Int64]?
    var statement: String? = nil
}

/// Numeric usage and a digest of imported daily totals only. No paths or conversation identifiers.
struct DeviceUsageSnapshot: Codable, Equatable, Sendable, Identifiable {
    static let maximumBytes = 900_000
    static let maximumDevices = 32
    private static let maximumTokens: Int64 = 100_000_000_000_000_000
    private static let maximumModels = 128
    private static let unknownModel = "unknown"

    let version: Int
    let accountID: Int64
    let deviceID: UUID
    let label: String
    let updated: Double
    let days: [String: [String: DeviceUsageCount]]
    var id: UUID { deviceID }

    private enum InvalidSnapshot: LocalizedError {
        case invalid
        var errorDescription: String? { "这台设备的用量快照无效或过大。" }
    }

    init?(snapshot: Snapshot, accountID: Int64, deviceID: UUID, label: String, now: Date = Date()) {
        version = 1
        self.accountID = accountID
        self.deviceID = deviceID
        self.label = Self.normalizedLabel(label)
        updated = snapshot.updated
        guard let counts = Self.counts(from: snapshot, through: Calendar8.key(now), sharing: true) else { return nil }
        days = counts
        guard isValid(accountID: accountID, now: now) else { return nil }
    }

    func encoded() throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        let data = try encoder.encode(self)
        guard data.count <= Self.maximumBytes else { throw InvalidSnapshot.invalid }
        return data
    }

    static func decode(_ data: Data, accountID: Int64, deviceID: UUID? = nil,
                       now: Date = Date()) throws -> Self {
        guard data.count <= maximumBytes, let value = try? JSONDecoder().decode(Self.self, from: data),
              deviceID == nil || value.deviceID == deviceID,
              value.isValid(accountID: accountID, now: now) else { throw InvalidSnapshot.invalid }
        return value
    }

    func hasSameUsage(as other: Self) -> Bool {
        accountID == other.accountID && deviceID == other.deviceID && label == other.label && days == other.days
    }

    static func normalizedLabel(_ value: String) -> String {
        let characters = value.filter { character in
            !character.unicodeScalars.contains { CharacterSet.controlCharacters.contains($0) ||
                CharacterSet.newlines.contains($0) }
        }.trimmingCharacters(in: .whitespacesAndNewlines)
        var result = String(characters.prefix(40))
        while result.utf8.count > 120 { result.removeLast() }
        return result.isEmpty ? "Mac" : result
    }

    private static func publicModel(_ raw: String) -> String {
        let key = raw.lowercased().replacingOccurrences(of: " ", with: "-")
        return PosterReport.publicModel(key) == "未注明模型" ? unknownModel : key
    }

    private static func validatedParts(_ parts: [Int64]?, total: Int64) -> [Int64]? {
        guard let parts, parts.count == 3 else { return nil }
        var available = total
        for count in parts {
            guard count >= 0, count <= available else { return nil }
            available -= count
        }
        return available == total ? nil : parts
    }

    private func isValid(accountID expectedAccount: Int64, now: Date) -> Bool {
        guard version == 1, accountID == expectedAccount, accountID > 0, label == Self.normalizedLabel(label),
              updated.isFinite, updated >= 1_577_836_800, updated <= now.timeIntervalSince1970 + 300,
              days.count <= 4_000 else { return false }
        let lastDay = min(Calendar8.key(now), Calendar8.key(Date(timeIntervalSince1970: updated)))
        var checkedModels = Set<String>()
        var remaining = Self.maximumTokens
        for (day, sources) in days {
            guard Calendar8.validDay(day, through: lastDay), day >= "2020-01-01", !sources.isEmpty,
                  sources.count <= PlatformID.allCases.count else { return false }
            for (name, usage) in sources {
                guard PlatformID(rawValue: name) != nil, usage.total > 0, usage.total <= remaining,
                      !usage.models.isEmpty, usage.models.count <= Self.maximumModels,
                      usage.parts == Self.validatedParts(usage.parts, total: usage.total) else { return false }
                if let mark = usage.statement, mark.utf8.count != 32 || !mark.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) { return false }
                var uncertain = usage.total
                for (model, tokens) in usage.models {
                    guard tokens > 0, tokens <= uncertain else { return false }
                    if checkedModels.insert(model).inserted, model != Self.publicModel(model) { return false }
                    uncertain -= tokens
                }
                guard uncertain == 0 else { return false }
                remaining -= usage.total
            }
        }
        return true
    }

    private static func counts(from source: Snapshot, through today: String,
                               sharing: Bool) -> [String: [String: DeviceUsageCount]]? {
        var days = [String: [String: DeviceUsageCount]]()
        var publicModels = [String: String]()
        var allowance = maximumTokens
        for day in source.recordedDays where day >= "2020-01-01" && Calendar8.validDay(day, through: today) {
            let native = source.days[day] ?? []
            for provider in PlatformID.allCases {
                let id = provider.rawValue
                let isNative = provider == .codex || provider == .anti
                let models: [String: Int64]
                let total: Int64
                if isNative {
                    models = source.models?[day]?[safe: provider.index] ?? [:]
                    total = native[safe: provider.index] ?? 0
                } else {
                    models = source.extraDays?[id]?[day] ?? [:]
                    var sum: Int64 = 0
                    for value in models.values where value > 0 {
                        guard value <= maximumTokens - sum else { return nil }
                        sum += value
                    }
                    total = sum
                }
                guard total > 0 else { continue }
                guard total <= allowance else { return nil }

                var kept = [String: Int64]()
                var remaining = total
                for (raw, value) in models.sorted(by: { $0.key < $1.key }) where value > 0 {
                    var name = raw
                    if sharing {
                        if let cleaned = publicModels[raw] { name = cleaned }
                        else {
                            name = publicModel(raw)
                            publicModels[raw] = name
                        }
                    }
                    let allowed = min(value, remaining)
                    let countAs = kept[name] != nil || kept.count < maximumModels - 1 ? name : unknownModel
                    if allowed > 0 { kept[countAs, default: 0] += allowed }
                    remaining -= allowed
                }
                if remaining > 0 { kept[unknownModel, default: 0] += remaining }
                let parts = validatedParts(source.tokenParts?[day]?[id], total: total)
                days[day, default: [:]][id] = DeviceUsageCount(total: total, models: kept, parts: parts, statement:source.importMarks?[id]?[day])
                allowance -= total
            }
        }
        return days
    }

    static func uniqueDevices(_ devices: [Self], accountID: Int64, localID: UUID,
                              now: Date = Date()) -> [Self] {
        var newest = [UUID: Self]()
        for item in devices where item.deviceID != localID && item.isValid(accountID: accountID, now: now) {
            if let current = newest[item.deviceID], current.updated >= item.updated { continue }
            newest[item.deviceID] = item
        }
        return newest.values.sorted { lhs, rhs in
            if lhs.updated != rhs.updated { return lhs.updated > rhs.updated }
            return lhs.deviceID.uuidString < rhs.deviceID.uuidString
        }.prefix(maximumDevices - 1).sorted { lhs, rhs in
            let order = lhs.label.localizedStandardCompare(rhs.label)
            if order != .orderedSame { return order == .orderedAscending }
            return lhs.deviceID.uuidString < rhs.deviceID.uuidString
        }
    }

    static func project(_ scope: DeviceUsageScope, local: Snapshot, localID: UUID, accountID: Int64,
                        devices: [Self], now: Date = Date()) -> Snapshot {
        let remote: [Self]
        let includesLocal: Bool
        switch scope {
        case .local:
            return local
        case .device(let id):
            guard id != localID, let device = uniqueDevices(devices, accountID: accountID, localID: localID,
                                                             now: now).first(where: { $0.deviceID == id }) else { return local }
            remote = [device]
            includesLocal = false
        case .all:
            remote = uniqueDevices(devices, accountID: accountID, localID: localID, now: now)
            guard !remote.isEmpty else { return local }
            includesLocal = true
        }

        // Deduplicate identical absolute exports only. Independent native counters
        // remain additive even when two devices happen to report the same number.
        var statements = Set<String>()
        var counts = [String: [String: DeviceUsageCount]]()
        if includesLocal {
            guard let localDays = Self.counts(from: local, through: Calendar8.key(now), sharing: false) else { return local }
            counts = localDays
            for (day,rows) in localDays {
                for (id,row) in rows {
                    if let value = row.statement { statements.insert(day+id+value) }
                }
            }
        }
        for device in remote {
            for (day, sources) in device.days {
                for (provider, incoming) in sources {
                    if let value = incoming.statement, !statements.insert(day+provider+value).inserted { continue }
                    guard let existing = counts[day]?[provider] else {
                        counts[day, default: [:]][provider] = incoming
                        continue
                    }
                    let models = existing.models.merging(incoming.models, uniquingKeysWith: +)
                    var mix = TokenMix()
                    mix.add(total: existing.total, parts: existing.parts)
                    mix.add(total: incoming.total, parts: incoming.parts)
                    let total = existing.total + incoming.total
                    counts[day, default: [:]][provider] = DeviceUsageCount(
                        total: total, models: models, parts: validatedParts(Array(mix.counts.prefix(3)), total: total)
                    )
                }
            }
        }

        var days = [String: [Int64]]()
        var models = [String: [[String: Int64]]]()
        var extra = [String: [String: [String: Int64]]]()
        var parts = [String: [String: [Int64]]]()
        for (day, sources) in counts {
            for (id, counts) in sources {
                guard let provider = PlatformID(rawValue: id) else { continue }
                if provider == .codex || provider == .anti {
                    days[day, default: [0, 0]][provider.index] = counts.total
                    models[day, default: [[:], [:]]][provider.index] = counts.models
                } else {
                    extra[id, default: [:]][day] = counts.models
                }
                if let split = counts.parts { parts[day, default: [:]][id] = split }
            }
        }

        return Snapshot(updated: max(includesLocal ? local.updated : 0, remote.map(\.updated).max() ?? 0),
                        reportAt: includesLocal ? local.reportAt : nil,
                        remaining: includesLocal ? local.remaining : 0,
                        issues: includesLocal ? local.issues : [],
                        codexAvailable: (includesLocal && local.codexAvailable) || days.values.contains { $0[0] > 0 },
                        antiLive: includesLocal && local.antiLive,
                        antiAvailable: (includesLocal && local.antiAvailable) || days.values.contains { $0[1] > 0 },
                        leaderboardRank: nil, leaderboardDay: nil,
                        adapterIssues: includesLocal ? local.adapterIssues : nil,
                        sourceDiscovery: includesLocal ? local.sourceDiscovery : nil,
                        sourceMetrics: includesLocal ? local.sourceMetrics : nil,
                        lastActivityDays: includesLocal ? local.lastActivityDays : nil,
                        codexUnmeteredActivity: includesLocal ? local.codexUnmeteredActivity : nil,
                        workActivityWithoutTokens: includesLocal ? local.workActivityWithoutTokens : nil,
                        balances: local.balances, extraDays: extra, models: models, days: days, tokenParts: parts,
                        quotaTracks: local.quotaTracks, expiredBalances: local.expiredBalances, projectedScope:true)
    }
}

private extension Array {
    subscript(safe index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}
