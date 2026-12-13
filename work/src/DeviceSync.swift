import Foundation
import Darwin

struct DeviceSyncProfile: Codable, Equatable, Sendable {
    let revision: UUID
    let deviceID: UUID
    let identity: Data
    var label: String
}

struct DeviceSyncViewState: Equatable, Sendable {
    var profile: DeviceSyncProfile?
    var verified = false
    var scope: DeviceUsageScope = .local
    var devices: [DeviceUsageSnapshot] = []
    var synced: Date?
    var issue: String?

    var title: String {
        switch scope {
        case .local: return "本机"
        case .all: return "全部设备"
        case .device(let deviceID):
            guard let device = devices.first(where: { $0.deviceID == deviceID }) else { return "本机" }
            return deviceTitle(device)
        }
    }

    func deviceTitle(_ device: DeviceUsageSnapshot) -> String {
        if device.label != profile?.label && devices.filter({ $0.label == device.label }).count == 1 {
            return device.label
        }
        return device.label + " · " + String(device.deviceID.uuidString.prefix(4))
    }

    func project(_ local: Snapshot) -> Snapshot {
        guard verified, let profile, scope != .local else { return local }
        return DeviceUsageSnapshot.project(scope, local: local, localID: profile.deviceID,
                                           accountID: DeviceSync.accountNamespace, devices: devices)
    }
}

enum DeviceSyncError: LocalizedError {
    case busy, account, name, snapshot

    var errorDescription: String? {
        switch self {
        case .busy: return "已有同步正在进行，完成后可重试。"
        case .account: return "当前 iCloud 账号与绑定时不同，或 iCloud 云盘不可用。"
        case .name: return "设备名称应为 1–24 个字符。"
        case .snapshot: return "本机用量尚未采集完成，稍后会自动同步。"
        }
    }
}

enum DeviceSync {
    // The current user's private iCloud Drive directory is the account boundary.
    // The system identity proof stays local and is never used as a cloud filename.
    static let accountNamespace: Int64 = 1
    static let changed = Notification.Name(TokenAtlasIdentity.base + ".deviceSyncChanged")
    private static let minimumInterval: TimeInterval = 300
    private static let queue = PhoneBoundedIO.queue("AgentUsage.devices", workers: 1)
    private static let proofQueue = PhoneBoundedIO.queue("AgentUsage.deviceProof", workers: 1)

    private struct Choice: Codable {
        let revision: UUID
        let scope: DeviceUsageScope
    }

    private struct Cache: Codable, Sendable {
        let revision: UUID
        var attempted: Date?
        var synced: Date?
        var devices: [DeviceUsageSnapshot] = []
        var lastPublished: DeviceUsageSnapshot?
        var issue: String?
    }

    private static var profileFile: URL { Snapshot.base.appendingPathComponent("device-sync-profile.json") }
    private static var selectionFile: URL { Snapshot.base.appendingPathComponent("device-sync-view.json") }
    private static var cacheFile: URL { Snapshot.base.appendingPathComponent("device-sync-cache.json") }
    private static var idFile: URL { Snapshot.base.appendingPathComponent("device-sync-id.json") }
    private static let cacheReader = CacheReader()

    private final class CacheReader: @unchecked Sendable {
        private struct Stamp: Equatable {
            let inode: UInt64
            let modified: Date
            let bytes: Int
        }
        private let lock = NSLock()
        private var last: (Stamp, Cache)?

        func read() -> Cache? {
            lock.withLock {
                guard let attributes = try? FileManager.default.attributesOfItem(atPath: cacheFile.path),
                      let inode = attributes[.systemFileNumber] as? NSNumber,
                      let modified = attributes[.modificationDate] as? Date,
                      let bytes = attributes[.size] as? NSNumber,
                      (1...40_000_000).contains(bytes.intValue) else { return nil }
                let stamp = Stamp(inode: inode.uint64Value, modified: modified, bytes: bytes.intValue)
                if let last, last.0 == stamp { return last.1 }
                guard let cache = DeviceSync.read(Cache.self, from: cacheFile) else { return nil }
                last = (stamp, cache)
                return cache
            }
        }
    }

    private static func read<Value: Decodable>(_ type: Value.Type, from url: URL) -> Value? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(type, from: data)
    }

    private static func write(_ value: some Encodable, to url: URL) throws {
        try JSONEncoder().encode(value).write(to: url, options: .atomic)
    }

    private static func lock<Value>(_ action: () throws -> Value) throws -> Value {
        try FileManager.default.createDirectory(at: Snapshot.base, withIntermediateDirectories: true)
        let url = Snapshot.base.appendingPathComponent("device-sync.lock")
        let file = open(url.path, O_CREAT | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, S_IRUSR | S_IWUSR)
        guard file >= 0 else { throw CocoaError(.fileWriteUnknown) }
        defer { close(file) }
        guard flock(file, LOCK_EX | LOCK_NB) == 0 else { throw DeviceSyncError.busy }
        return try action()
    }

    private static func notify() {
        DistributedNotificationCenter.default().postNotificationName(changed, object: nil, userInfo: nil,
                                                                      deliverImmediately: true)
    }

    static func viewState() async -> DeviceSyncViewState {
        guard let profile = read(DeviceSyncProfile.self, from: profileFile) else { return DeviceSyncViewState() }
        do {
            try await PhoneBoundedIO.run(on: proofQueue, timeout: 1.5) { io in
                try DeviceCloudTransport.checkBinding(profile.identity, deviceID: profile.deviceID,
                                                      root: DeviceCloudTransport.root(createIfMissing: false))
                try io.check()
            }
        } catch {
            return DeviceSyncViewState(profile: profile, issue: error.localizedDescription)
        }
        guard read(DeviceSyncProfile.self, from: profileFile) == profile else { return DeviceSyncViewState() }
        let loaded = cacheReader.read()
        let cache = loaded?.revision == profile.revision ? loaded : nil
        let remote = cache?.devices ?? []
        let choice = read(Choice.self, from: selectionFile)
        let savedScope = choice?.revision == profile.revision ? choice?.scope ?? .local : .local
        let scope: DeviceUsageScope
        if case .device(let id) = savedScope, !remote.contains(where: { $0.deviceID == id }) {
            scope = .local
        } else {
            scope = savedScope
        }
        return DeviceSyncViewState(profile: profile, verified: true, scope: scope, devices: remote,
                                   synced: cache?.synced, issue: cache?.issue)
    }

    static func choose(_ scope: DeviceUsageScope, state: DeviceSyncViewState) throws {
        guard state.verified, let profile = state.profile else { throw DeviceSyncError.account }
        // Selection is independent of the cached files, including when sync is in progress.
        try write(Choice(revision: profile.revision, scope: scope), to: selectionFile)
        notify()
    }

    static func enable(label input: String) async throws {
        let label = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !label.isEmpty, label.count <= 24, !label.unicodeScalars.contains(where: {
            CharacterSet.controlCharacters.contains($0)
        }) else { throw DeviceSyncError.name }
        try await PhoneBoundedIO.run(on: queue, timeout: 12) { io in
            try lock {
                let root = try DeviceCloudTransport.root()
                if var profile = read(DeviceSyncProfile.self, from: profileFile),
                   (try? DeviceCloudTransport.checkBinding(profile.identity, deviceID: profile.deviceID, root: root)) != nil {
                    profile.label = label
                    try io.check()
                    try write(profile, to: profileFile)
                    return
                }
                let deviceID = read(UUID.self, from: idFile) ?? UUID()
                let identity = try DeviceCloudTransport.bind(deviceID: deviceID, root: root, io: io)
                try io.check()
                try write(deviceID, to: idFile)
                try write(DeviceSyncProfile(revision: UUID(), deviceID: deviceID, identity: identity, label: label),
                          to: profileFile)
            }
        }
        notify()
    }

    static func disable() throws {
        try lock {
            for file in [profileFile, cacheFile, selectionFile] {
                if FileManager.default.fileExists(atPath: file.path) {
                    try FileManager.default.removeItem(at: file)
                }
            }
        }
        notify()
    }

    static func sync(_ local: Snapshot?, force: Bool = false) async throws {
        guard let profile = read(DeviceSyncProfile.self, from: profileFile) else { return }
        if !force, let cache = cacheReader.read(), cache.revision == profile.revision,
           let attempted = cache.attempted, (0..<minimumInterval).contains(Date().timeIntervalSince(attempted)) { return }
        guard let local, local.remaining == 0,
              let export = DeviceUsageSnapshot(snapshot: local, accountID: accountNamespace,
                                               deviceID: profile.deviceID, label: profile.label) else {
            throw DeviceSyncError.snapshot
        }
        try await PhoneBoundedIO.run(on: queue, timeout: 12) { io in
            try lock {
                guard read(DeviceSyncProfile.self, from: profileFile) == profile else { throw DeviceSyncError.account }
                let stored = cacheReader.read()
                var cache = stored.flatMap { $0.revision == profile.revision ? $0 : nil }
                    ?? Cache(revision: profile.revision)
                let now = Date()
                if !force, let last = cache.attempted, (0..<minimumInterval).contains(now.timeIntervalSince(last)) { return }
                cache.attempted = now
                try write(cache, to: cacheFile)
                do {
                    let root = try DeviceCloudTransport.root(createIfMissing: false)
                    let published = cache.lastPublished.flatMap { cached in
                        cached.hasSameUsage(as: export) && now.timeIntervalSince1970 - cached.updated < 3600 ? cached : nil
                    } ?? export
                    let synced = try DeviceCloudTransport.synchronize(try published.encoded(), deviceID: profile.deviceID,
                                                                      root: root, io: io, expectedIdentity: profile.identity)
                    try io.check()
                    try DeviceCloudTransport.checkBinding(profile.identity, deviceID: profile.deviceID, root: root)
                    var pending = synced.unavailable
                    var devices: [DeviceUsageSnapshot] = []
                    for (id, versions) in synced.records where id != profile.deviceID {
                        let decoded = versions.compactMap {
                            try? DeviceUsageSnapshot.decode($0, accountID: accountNamespace, deviceID: id, now: now)
                        }
                        if decoded.isEmpty { pending.insert(id) }
                        devices += decoded
                    }
                    devices += cache.devices.filter { pending.contains($0.deviceID) || synced.limited }
                    cache.devices = DeviceUsageSnapshot.uniqueDevices(devices, accountID: accountNamespace,
                                                                       localID: profile.deviceID, now: now)
                    cache.lastPublished = published
                    cache.synced = now
                    cache.issue = pending.isEmpty && !synced.limited ? nil : "有设备的用量暂时无法读取，已保留上次可用数据。"
                    try io.check()
                    try DeviceCloudTransport.checkBinding(profile.identity, deviceID: profile.deviceID, root: root)
                    try write(cache, to: cacheFile)
                } catch {
                    cache.issue = error.localizedDescription
                    try? write(cache, to: cacheFile)
                    notify()
                    throw error
                }
                notify()
            }
        }
    }
}
