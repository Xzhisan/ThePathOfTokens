import SwiftUI
#if os(macOS)
import AppKit
#endif

/// The same number of tokens has the same rarity on every date and device.
enum UsageRarity: Int, CaseIterable, Identifiable, Sendable {
    case none = 0, below = -1, poor = 1, common, uncommon, rare, epic, legendary, mythic

    var id: Int { rawValue }
    static let positive = allCases.filter { $0.rawValue > 0 }

    // Preserve the previous rainbow's source hues, saturations and 96% brightness
    // for chromatic tiers. Gray and white use value alone to indicate intensity.
    private var definition: (name: String, lower: Int64, hue: Double, sourceSaturation: Double, value: Double) {
        switch self {
        case .none:      return ("无用量", 0,             0,   0,    0.18)
        case .below:     return ("未达级", 1,             0,   0,    0.31)
        case .poor:      return ("粗糙",   1_000_000,     0,   0,    0.58)
        case .common:    return ("普通",   5_000_000,     0,   0,    0.96)
        case .uncommon:  return ("优秀",   10_000_000,    120, 0.67, 0.96)
        case .rare:      return ("精良",   50_000_000,    240, 0.75, 0.96)
        case .epic:      return ("史诗",   100_000_000,   280, 0.57, 0.96)
        case .legendary: return ("传说",   500_000_000,   30,  0.88, 0.96)
        case .mythic:    return ("神话",   1_000_000_000, 0,   0.87, 0.96)
        }
    }

    var minimumTokens: Int64 { definition.lower }
    var name: String { definition.name }
    var opacity: Double { 0.70 }
    // Old phone clients use zero for no activity and positive integers for active days.
    var legacyLevel: Int { self == .below ? 1 : rawValue }

    static func forTokens(_ tokens: Int64) -> UsageRarity {
        guard tokens > 0 else { return .none }
        return positive.last { tokens >= $0.minimumTokens } ?? .below
    }

    var rgb: (red: Double, green: Double, blue: Double) {
        let entry = definition
        let saturation = entry.sourceSaturation * 0.75
        // HSV to sRGB. At zero saturation every channel equals the value.
        func channel(_ offset: Double) -> Double {
            let k = (offset + entry.hue / 60).truncatingRemainder(dividingBy: 6)
            return entry.value * (1 - saturation * max(0, min(k, 4 - k, 1)))
        }
        return (channel(5), channel(3), channel(1))
    }

    var color: Color {
        let v = rgb
        #if os(macOS)
        return Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                return NSColor(srgbRed: v.red, green: v.green, blue: v.blue, alpha: self.opacity)
            }
            switch self {
            case .none: return NSColor(srgbRed: 0.89, green: 0.91, blue: 0.94, alpha: 0.85)
            case .below: return NSColor(srgbRed: 0.78, green: 0.82, blue: 0.88, alpha: 0.90)
            case .poor: return NSColor(srgbRed: 0.60, green: 0.66, blue: 0.75, alpha: 0.92)
            case .common: return NSColor(srgbRed: 0.38, green: 0.46, blue: 0.57, alpha: 0.90)
            default:
                return NSColor(srgbRed: v.red * 0.84, green: v.green * 0.84, blue: v.blue * 0.84, alpha: 0.88)
            }
        })
        #else
        return Color(.sRGB, red: v.red, green: v.green, blue: v.blue, opacity: opacity)
        #endif
    }

    var dateInk: Color {
        switch self {
        case .common, .uncommon, .epic, .legendary: return .black
        default: return .white
        }
    }

    var rangeText: String {
        func quantity(_ n: Int64) -> String {
            if n >= 100_000_000 { return "\(n / 100_000_000)亿" }
            if n >= 10_000 { return "\(n / 10_000)万" }
            return String(n)
        }
        if self == .none { return "0" }
        if self == .below { return "1 至不足" + quantity(Self.poor.minimumTokens) }
        if self == .mythic { return "10亿 至不足15亿" }
        guard let next = Self(rawValue: rawValue + 1) else { return quantity(minimumTokens) + "及以上" }
        return quantity(minimumTokens) + " 至不足" + quantity(next.minimumTokens)
    }

    static let legendText = allCases.map { $0.name + " · " + $0.rangeText + " Token" }.joined(separator: "\n")
}

struct UsageRarityLegend: View {
    var body: some View {
        ForEach([false, true], id: \.self) { radiant in
            HStack {
                GoldDayMark(radius: 2, radiant: radiant, animated: false).frame(width: 14, height: 9)
                Text(radiant ? "流光金边" : "金色光晕")
                Spacer()
                Text(radiant ? "20 亿及以上" : "15 亿至不足 20 亿")
            }.accessibilityElement(children: .combine)
        }
        ForEach(UsageRarity.allCases) { tier in
            HStack {
                RoundedRectangle(cornerRadius: 2)
                    .fill(tier.color).frame(width: 14, height: 8).accessibilityHidden(true)
                Text(tier.name)
                Spacer()
                Text(tier.rangeText + " Token").monospacedDigit()
            }
            .accessibilityElement(children: .combine)
        }
    }
}

extension UsageRarity {
    // Sorted positive observations from completed days. Equal values always share a tier.
    static func relative(_ value: Int64, reference: [Int64]) -> Self {
        guard value > 0 else { return .none }
        guard !reference.isEmpty else { return .rare }
        let lower = reference.partitioningIndexForAtlas { $0 >= value }
        let upper = reference.partitioningIndexForAtlas { $0 > value }
        let bucket = min(6, (lower + upper) * 7 / (2 * reference.count))
        return positive[bucket]
    }
}
private extension Array where Element == Int64 {
    func partitioningIndexForAtlas(_ predicate: (Int64)->Bool) -> Int {
        var a = 0, b = count
        while a < b {
            let m = a + (b-a)/2
            if predicate(self[m]) { b = m } else { a = m+1 }
        }
        return a
    }
}

/// Gold is an overlay on the seven levels. Its thresholds always use the full day.
enum GoldDay {
    static let minimum: Int64 = 1_500_000_000
    static let radiant: Int64 = 2_000_000_000
    static let label = "全日满 15 亿亮金，满 20 亿加流光金边"
    static func qualifies(_ total: Int64) -> Bool { total >= minimum }
    // Full-value, fully saturated sRGB at both gold thresholds. Only the
    // outer glow and moving specular light blend with their surroundings.
    static func tileRGB(radiant: Bool) -> UInt32 { radiant ? 0xFFE600 : 0xFFD700 }
    static func tileColor(radiant: Bool) -> Color {
        let rgb = tileRGB(radiant: radiant)
        return Color(.sRGB, red: Double(rgb >> 16) / 255, green: Double((rgb >> 8) & 255) / 255,
                     blue: Double(rgb & 255) / 255, opacity: 1)
    }
    static let amber = Color(red: 1, green: 0.73, blue: 0.19)
    static let light: Color = {
        #if os(macOS)
        return Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            return isDark ? NSColor(srgbRed: 1, green: 0.94, blue: 0.66, alpha: 1)
                          : NSColor(srgbRed: 0.68, green: 0.45, blue: 0.02, alpha: 1)
        })
        #else
        return Color(red: 1, green: 0.94, blue: 0.66)
        #endif
    }()
}

/// Only the brightest tiles run a timeline. Neither the calendar canvas nor
/// the panel has to redraw for each frame. WidgetKit uses the static finish.
struct GoldDayMark: View {
    let radius: CGFloat
    var radiant = false
    var animated = true
    var selected = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @ViewBuilder var body: some View {
        if radiant && animated && !reduceMotion {
            TimelineView(.animation(minimumInterval: 1.0/24)) { tick in
                let t = tick.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 3.2) / 3.2
                finish(phase: t)
            }.allowsHitTesting(false).accessibilityHidden(true)
        } else {
            finish(phase: nil).allowsHitTesting(false).accessibilityHidden(true)
        }
    }

    func finish(phase: Double?) -> some View {
        let tile = RoundedRectangle(cornerRadius: radius, style: .continuous)
        let pulse = phase.map { (1 - cos(2 * Double.pi * $0)) / 2 } ?? 0.65
        let gold = GoldDay.tileColor(radiant: radiant)
        return ZStack {
            tile.fill(gold)
            if radiant {
                GeometryReader { area in
                    let span = area.size.width
                    let height = area.size.height
                    let x = phase.map { (1 - cos(Double.pi * min(1, $0 * 1.6))) / 2 } ?? 0.55
                    LinearGradient(colors: [.clear, .white.opacity(0.38), .white, .white.opacity(0.38), .clear],
                                   startPoint: .leading, endPoint: .trailing)
                        .frame(width: span * 0.62, height: max(span, height) * 1.9)
                        .rotationEffect(.degrees(24))
                        .position(x: span * (2.2 * x - 0.6), y: height / 2)
                }.clipShape(tile)
                tile.strokeBorder(LinearGradient(colors: [.white, gold, .white, GoldDay.light],
                    startPoint: .topLeading, endPoint: .bottomTrailing), lineWidth: 1.35)
                tile.strokeBorder(.white.opacity(0.22 + pulse * 0.68), lineWidth: 0.85)
            }
            if selected {
                tile.strokeBorder(.white, lineWidth: 1.1)
                tile.stroke(.black.opacity(0.78), lineWidth: 0.65).padding(-0.45)
            }
        }
        .shadow(color: gold, radius: radiant ? 1.9 + pulse * 0.9 : 1.55)
    }
}
