import CryptoKit
import Darwin
import Foundation

enum DeviceCloudError: LocalizedError {
    case noIdentity
    case changedAccount
    case driveUnavailable
    case unsafeLocation
    case fileTooLarge
    case access
    case downloading

    var errorDescription: String? {
        switch self {
        case .noIdentity: return "请先登录 Apple 账号并启用 iCloud 云盘。"
        case .changedAccount: return "iCloud 账号已切换，请重新启用设备同步。"
        case .driveUnavailable: return "iCloud 云盘暂未就绪，请稍后再同步。"
        case .unsafeLocation: return "设备用量只能同步到私人的 iCloud 云盘文件夹。"
        case .fileTooLarge: return "设备用量文件超出同步大小。"
        case .access: return "暂时无法读取设备用量。"
        case .downloading: return "设备用量正在由 iCloud 下载。"
        }
    }
}

struct DeviceCloudSyncResult: Sendable {
    var records: [UUID: [Data]] = [:]
    var unavailable: Set<UUID> = []
    var limited = false
}

enum DeviceCloudTransport {
    static let maxBytes = 900_000
    private static let maxFileEntries = 64
    private static let maxConflictVersions = 3
    private static let folderKeys: Set<URLResourceKey> = [
        .isDirectoryKey, .isSymbolicLinkKey, .ubiquitousItemIsSharedKey
    ]
    private static let fileKeys: Set<URLResourceKey> = [
        .isRegularFileKey, .isSymbolicLinkKey, .ubiquitousItemIsSharedKey,
        .ubiquitousItemDownloadingStatusKey
    ]
    private static let identityTag: UInt8 = 1
    private static let markerTag: UInt8 = 2

    // The token is opaque and only used to recognize a change on this Mac.
    // The account's private iCloud Drive scopes access on the other Macs.
    static func identity() throws -> Data {
        guard let token = FileManager.default.ubiquityIdentityToken else { throw DeviceCloudError.noIdentity }
        let material: Data
        if let bytes = token as? Data {
            material = Data([0]) + bytes
        } else if let text = token as? String {
            material = Data([1]) + Data(text.utf8)
        } else if let secure = token as? NSSecureCoding, type(of: secure).supportsSecureCoding {
            material = Data([2]) + (try NSKeyedArchiver.archivedData(withRootObject: secure, requiringSecureCoding: true))
        } else {
            throw DeviceCloudError.noIdentity
        }
        return Data(SHA256.hash(data: material))
    }

    private static var drive: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
            "Library/Mobile Documents/com~apple~CloudDocs", isDirectory: true)
    }

    private static var privateRoot: URL {
        drive.appendingPathComponent("Agent用量/设备用量", isDirectory: true)
    }

    static func root(createIfMissing: Bool = true) throws -> URL {
        guard FileManager.default.isUbiquitousItem(at: drive) else { throw DeviceCloudError.driveUnavailable }
        if createIfMissing {
            try checkDirectory(drive)
            try createDirectory(privateRoot.deletingLastPathComponent())
            try createDirectory(privateRoot)
        } else {
            try checkScope(privateRoot)
        }
        return privateRoot
    }

    // Some Mac builds lack the iCloud capability required for the identity API.
    // An account-scoped file supplies a random pin for that case. Only explicit
    // enrollment creates it, so a different account's empty folder cannot rebind.
    static func bind(deviceID: UUID, root: URL, io: PhoneIOContext) throws -> Data {
        try io.check()
        try checkScope(root)
        if let appleIdentity = try? identity() {
            return Data([identityTag]) + appleIdentity
        }
        let pin = marker(for: deviceID, in: root)
        let material = try coordinate(io, pin, in: root, reading: false) { file in
            try checkScope(root)
            try ensureHydrated(file)
            if itemExists(file) { return try readMarker(file) }
            let value = Data(UUID().uuidString.lowercased().utf8)
            try io.check()
            try value.write(to: file, options: .atomic)
            return value
        }
        return Data([markerTag]) + Data(SHA256.hash(data: material))
    }

    static func checkBinding(_ binding: Data, deviceID: UUID, root: URL) throws {
        guard binding.count == SHA256.Digest.byteCount + 1 else { throw DeviceCloudError.changedAccount }
        try checkScope(root)
        let proof: Data
        switch binding.first {
        case identityTag:
            proof = try identity()
        case markerTag:
            let pin = marker(for: deviceID, in: root)
            try ensureHydrated(pin, requestDownload: false)
            guard itemExists(pin) else { throw DeviceCloudError.changedAccount }
            proof = Data(SHA256.hash(data: try readMarker(pin)))
        default:
            throw DeviceCloudError.changedAccount
        }
        guard proof.elementsEqual(binding.dropFirst()) else { throw DeviceCloudError.changedAccount }
    }

    static func synchronize(_ payload: Data, deviceID: UUID, root: URL, io: PhoneIOContext,
                            expectedIdentity: Data? = nil) throws -> DeviceCloudSyncResult {
        guard !payload.isEmpty, payload.count <= maxBytes else { throw DeviceCloudError.fileTooLarge }
        func checkAccount() throws {
            try io.check()
            if let expectedIdentity { try checkBinding(expectedIdentity, deviceID: deviceID, root: root) }
        }
        try io.check()
        if expectedIdentity?.first == markerTag {
            try checkScope(root)
            try ensureHydrated(marker(for: deviceID, in: root))
        }
        try checkAccount()
        try checkScope(root)
        let files = try FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)
        var result = DeviceCloudSyncResult()
        let target = root.appendingPathComponent(deviceID.uuidString.lowercased() + ".json")
        do {
            try coordinate(io, target, in: root, reading: false) { file in
                try checkAccount()
                try checkDirectory(file.deletingLastPathComponent())
                try ensureHydrated(file)
                if itemExists(file), try readFile(file) == payload { return }
                try checkAccount()
                try payload.write(to: file, options: .atomic)
            }
        } catch DeviceCloudError.downloading {
            result.unavailable.insert(deviceID)
        }

        // Include the newly published local file. A single machine can have several
        // iCloud conflict versions, so callers merge versions before summing devices.
        let paths = Set((files + [target]).map(\.path)).sorted().compactMap { path -> (String, UUID, Bool)? in
            guard let (id, placeholder) = deviceFilename(URL(fileURLWithPath: path).lastPathComponent) else {
                return nil
            }
            return (path, id, placeholder)
        }
        result.limited = paths.count > maxFileEntries
        for (path, id, placeholder) in paths.prefix(maxFileEntries) {
            let file = URL(fileURLWithPath: path)
            try checkAccount()
            if placeholder {
                let original = file.deletingLastPathComponent().appendingPathComponent(
                    String(file.lastPathComponent.dropFirst().dropLast(".icloud".count)))
                try? FileManager.default.startDownloadingUbiquitousItem(at: original)
                result.unavailable.insert(id)
                continue
            }
            do {
                let versions = try coordinate(io, file, in: root, reading: true) { url in
                    try ensureHydrated(url)
                    var versions = [try readFile(url)]
                    let conflicts = (NSFileVersion.unresolvedConflictVersionsOfItem(at: url) ?? []).sorted {
                        ($0.modificationDate ?? .distantPast) > ($1.modificationDate ?? .distantPast)
                    }
                    for conflict in conflicts.prefix(maxConflictVersions) {
                        try io.check()
                        if let data = try? readFile(conflict.url), !versions.contains(data) { versions.append(data) }
                    }
                    return versions
                }
                for version in versions where !result.records[id, default: []].contains(version) {
                    result.records[id, default: []].append(version)
                }
            } catch {
                try checkAccount()
                result.unavailable.insert(id)
            }
        }
        try checkAccount()
        return result
    }

    private static func itemExists(_ url: URL) -> Bool {
        (try? FileManager.default.attributesOfItem(atPath: url.path)) != nil
    }

    private static func checkDirectory(_ url: URL) throws {
        let fresh = URL(fileURLWithPath: url.path, isDirectory: true)
        let properties = try fresh.resourceValues(forKeys: folderKeys)
        guard properties.isDirectory == true, properties.isSymbolicLink != true,
              properties.ubiquitousItemIsShared != true else { throw DeviceCloudError.unsafeLocation }
    }

    private static func isPrivateRoot(_ url: URL) -> Bool {
        url.standardizedFileURL.path == privateRoot.standardizedFileURL.path
    }

    private static func checkScope(_ root: URL) throws {
        if isPrivateRoot(root) {
            guard FileManager.default.isUbiquitousItem(at: drive) else { throw DeviceCloudError.driveUnavailable }
            try checkDirectory(drive)
            try checkDirectory(root.deletingLastPathComponent())
        }
        try checkDirectory(root)
    }

    private static func marker(for deviceID: UUID, in root: URL) -> URL {
        root.appendingPathComponent(deviceID.uuidString.lowercased() + ".binding")
    }

    private static func readMarker(_ url: URL) throws -> Data {
        let content = try readFile(url, limit: 36)
        guard let uuid = String(data: content, encoding: .utf8), UUID(uuidString: uuid) != nil else {
            throw DeviceCloudError.changedAccount
        }
        return content
    }

    private static func createDirectory(_ url: URL) throws {
        let fm = FileManager.default
        if !itemExists(url) {
            do { try fm.createDirectory(at: url, withIntermediateDirectories: false) }
            catch CocoaError.fileWriteFileExists { /* Another local sync finished creating it. */ }
        }
        try checkDirectory(url)
    }

    private static func deviceFilename(_ name: String) -> (UUID, Bool)? {
        let placeholder = name.hasPrefix(".") && name.hasSuffix(".icloud")
        let document = placeholder ? String(name.dropFirst().dropLast(".icloud".count)) : name
        guard document.hasSuffix(".json"),
              let id = UUID(uuidString: String(document.dropLast(".json".count))) else { return nil }
        return (id, placeholder)
    }

    private static func ensureHydrated(_ url: URL, requestDownload: Bool = true) throws {
        let fm = FileManager.default
        let url = URL(fileURLWithPath: url.path)
        let properties = try? url.resourceValues(forKeys: fileKeys)
        if properties?.isSymbolicLink == true || properties?.ubiquitousItemIsShared == true {
            throw DeviceCloudError.unsafeLocation
        }
        let placeholder = url.deletingLastPathComponent().appendingPathComponent("." + url.lastPathComponent + ".icloud")
        if properties?.ubiquitousItemDownloadingStatus == .notDownloaded
            || properties?.ubiquitousItemDownloadingStatus == .downloaded || itemExists(placeholder) {
            if requestDownload { try? fm.startDownloadingUbiquitousItem(at: url) }
            throw DeviceCloudError.downloading
        }
    }

    private static func readFile(_ url: URL, limit: Int = maxBytes) throws -> Data {
        let fresh = URL(fileURLWithPath: url.path)
        let properties = try fresh.resourceValues(forKeys: fileKeys)
        guard properties.isRegularFile == true, properties.isSymbolicLink != true,
              properties.ubiquitousItemIsShared != true else { throw DeviceCloudError.unsafeLocation }
        let fd = open(fresh.path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK)
        guard fd >= 0 else { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
        let file = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        defer { try? file.close() }
        var status = stat()
        guard fstat(fd, &status) == 0, status.st_mode & S_IFMT == S_IFREG else {
            throw DeviceCloudError.unsafeLocation
        }
        guard status.st_size > 0, status.st_size <= limit else { throw DeviceCloudError.fileTooLarge }
        let data = try file.read(upToCount: limit + 1) ?? Data()
        guard !data.isEmpty, data.count <= limit else { throw DeviceCloudError.fileTooLarge }
        return data
    }

    private static func coordinate<T>(_ io: PhoneIOContext, _ url: URL, in root: URL, reading: Bool,
                                      _ action: (URL) throws -> T) throws -> T {
        try io.check()
        guard isPrivateRoot(root) else { return try action(url) }
        let coordinator = NSFileCoordinator()
        try io.hold(coordinator)
        defer { try? io.hold(nil) }
        var error: NSError?
        var result: Result<T, Error>?
        let accessor: (URL) -> Void = { item in
            result = Result { try io.check(); return try action(item) }
        }
        if reading {
            coordinator.coordinate(readingItemAt: url, options: [], error: &error, byAccessor: accessor)
        } else {
            coordinator.coordinate(writingItemAt: url, options: .forMerging, error: &error, byAccessor: accessor)
        }
        if let error { throw error }
        guard let result else { throw DeviceCloudError.access }
        return try result.get()
    }
}
