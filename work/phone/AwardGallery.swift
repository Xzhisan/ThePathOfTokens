import SwiftUI
#if os(macOS)
import AppKit
private let awardBase = Color(nsColor: NSColor(name: nil) { a in
    a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(srgbRed: 0.046, green: 0.058, blue: 0.084, alpha: 1)
        : NSColor(srgbRed: 0.969, green: 0.973, blue: 0.980, alpha: 1)
})
private let awardInk = Color(nsColor: NSColor(name: nil) { a in
    a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(srgbRed: 0.96, green: 0.97, blue: 0.99, alpha: 1)
        : NSColor(srgbRed: 0.10, green: 0.13, blue: 0.18, alpha: 1)
})
private let awardMuted = Color(nsColor: NSColor(name: nil) { a in
    a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(srgbRed: 0.64, green: 0.69, blue: 0.76, alpha: 1)
        : NSColor(srgbRed: 0.40, green: 0.45, blue: 0.52, alpha: 1)
})
private let awardEmptyFill = Color(nsColor: NSColor(name: nil) { a in
    a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(white: 1, alpha: 0.055) : NSColor(white: 0, alpha: 0.05)
})
private let awardEmptyRing = Color(nsColor: NSColor(name: nil) { a in
    a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(white: 1, alpha: 0.105) : NSColor(white: 0, alpha: 0.12)
})
#else
private let awardBase = Color(red: 0.046, green: 0.058, blue: 0.084)
private let awardInk = Color.white
private let awardMuted = Color(red: 0.64, green: 0.69, blue: 0.76)
private let awardEmptyFill = Color.white.opacity(0.055)
private let awardEmptyRing = Color.white.opacity(0.105)
#endif
private extension MedalGroup {
    var color: Color {
        switch self {
        case .distance: return Color(red: 0.24, green: 0.78, blue: 1)
        case .peak: return Color(red: 1, green: 0.39, blue: 0.32)
        case .streak: return Color(red: 0.64, green: 0.92, blue: 0.22)
        case .explore: return Color(red: 0.75, green: 0.58, blue: 1)
        }
    }
    var edges: Int {
        switch self {
        case .distance: return 0
        case .peak: return 12
        case .streak: return 6
        case .explore: return 8
        }
    }
}
private struct MedalOutline: Shape {
    let group: MedalGroup
    func path(in rect: CGRect) -> Path {
        let sides = group.edges
        if sides == 0 { return Path(ellipseIn: rect) }
        var p = Path()
        let offset: Double = group == .explore ? .pi/8 : -.pi/2
        let count = group == .peak ? sides * 2 : sides
        for index in 0..<count {
            let angle = 2 * Double.pi * Double(index) / Double(count) + offset
            let r = rect.width * (group == .peak && index % 2 == 1 ? 0.438 : 0.5)
            let point = CGPoint(x: rect.midX + r*cos(angle), y: rect.midY + r*sin(angle))
            if index == 0 { p.move(to: point) } else { p.addLine(to: point) }
        }
        p.closeSubpath()
        return p
    }
}

struct MedalArt: View {
    let item: MedalStatus
    let size: CGFloat
    private var tint: Color { (item.id == "gold" || item.id == "radiant") ? GoldDay.amber : item.medal.group.color }
    private var metal: LinearGradient {
        LinearGradient(colors: [.white, tint, tint.opacity(0.54), tint, .white.opacity(0.88), tint],
                       startPoint: .topLeading, endPoint: .bottomTrailing)
    }
    var body: some View {
        let outline = MedalOutline(group: item.medal.group)
        let earned = item.unlocked
        ZStack {
            if earned {
                outline.fill(metal)
                outline.fill(awardBase).padding(size * 0.055)
                outline.fill(LinearGradient(colors: [tint.opacity(0.67), tint.opacity(0.08), tint.opacity(0.37)],
                                            startPoint: .topLeading, endPoint: .bottomTrailing)).padding(size * 0.079)
                outline.stroke(metal, style: StrokeStyle(lineWidth: size * 0.017, lineJoin: .round)).padding(size * 0.108)
                Circle().stroke(tint.opacity(0.46), style: StrokeStyle(lineWidth: size * 0.047,
                    dash: [size * 0.012, size * 0.052])).padding(size * 0.182)
            } else {
                outline.fill(awardEmptyFill).padding(size * 0.06)
                Circle().stroke(awardEmptyRing, lineWidth: size * 0.043)
                Circle().trim(from: 0, to: item.fraction)
                    .stroke(tint.opacity(0.76), style: StrokeStyle(lineWidth: size * 0.043, lineCap: .round))
                    .rotationEffect(.degrees(-90))
            }
            Image(systemName: item.medal.symbol)
                .resizable().scaledToFit().symbolRenderingMode(.monochrome)
                .foregroundStyle(earned ? awardInk : awardMuted.opacity(0.6))
                .frame(width: size * 0.41, height: size * 0.37)
                .shadow(color: earned ? tint.opacity(0.6) : .clear, radius: size * 0.06)
            if !earned {
                Image(systemName: "lock.fill").font(.system(size: size * 0.17))
                    .foregroundStyle(awardMuted).padding(size * 0.055)
                    .background(awardBase, in: Circle()).offset(x: size * 0.31, y: size * 0.31)
            }
        }.frame(width: size, height: size).accessibilityHidden(true)
    }
}

private struct AwardRings: View {
    let book: AwardBook
    var body: some View {
        ZStack {
            ForEach(Array(MedalGroup.allCases.enumerated()), id: \.offset) { i, group in
                let medals = book.medals.filter { $0.medal.group == group }
                let fraction = CGFloat(medals.filter(\.unlocked).count) / CGFloat(medals.count)
                ZStack {
                    Circle().stroke(group.color.opacity(0.18), lineWidth: 4)
                    Circle().trim(from: 0, to: fraction)
                        .stroke(group.color, style: StrokeStyle(lineWidth: 4, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                }.padding(CGFloat(i) * 5.4)
            }
        }.frame(width: 53, height: 53).accessibilityHidden(true)
    }
}

struct AwardHeading: View {
    let book: AwardBook
    var body: some View {
        HStack(spacing: 16) {
            AwardRings(book: book)
            VStack(alignment: .leading, spacing: 4) {
                Text("成就奖章").font(.title2.bold())
                Text("\(book.active) 个活跃日  ·  最长连续 \(book.bestStreak) 天")
                    .font(.caption).foregroundStyle(awardMuted)
            }
            Spacer(minLength: 2)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text("\(book.earned.count)").font(.system(size: 30, weight: .bold, design: .rounded))
                Text("/ \(book.medals.count)").foregroundStyle(awardMuted)
            }.monospacedDigit().accessibilityElement(children: .combine)
        }.foregroundStyle(awardInk)
    }
}

struct AwardRow: View {
    let group: MedalGroup, book: AwardBook, columns: Int
    let selected: String?
    let select: (MedalStatus) -> Void
    var body: some View {
        let medals = book.medals.filter { $0.medal.group == group }
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Capsule().fill(group.color).frame(width: 3, height: 12)
                Text(group.rawValue).font(.callout.bold())
                Spacer()
                Text("\(medals.filter(\.unlocked).count) / \(medals.count)").font(.caption.monospacedDigit())
            }.foregroundStyle(group.color)
            ForEach(0..<((medals.count + columns - 1) / columns), id: \.self) { row in
                HStack(spacing: 4) {
                    ForEach(0..<columns, id: \.self) { col in
                        let index = row * columns + col
                        if index < medals.count { button(medals[index]) }
                        else { Color.clear.frame(maxWidth: .infinity).frame(height: 1) }
                    }
                }
            }
        }
    }
    private func button(_ item: MedalStatus) -> some View {
        let description = item.medal.name + "，" + item.medal.rule + "，" + item.detail
        let active = selected == item.id
        return Button { select(item) } label: {
            AwardTile(item: item, selected: active)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(description)
        .accessibilityAddTraits(active ? .isSelected : [])
        .help(item.medal.rule + "\n" + item.detail)
    }
}

struct AwardTile: View {
    let item: MedalStatus
    let selected: Bool
    var size: CGFloat = 54
    var body: some View {
        VStack(spacing: 4) {
            MedalArt(item: item, size: size).padding(.bottom, 3)
            Text(item.medal.name).font(.system(size: 12, weight: .semibold))
                .foregroundStyle(item.unlocked ? awardInk : awardMuted)
            Text(item.date ?? item.progress)
                .font(.system(size: 10, weight: .medium, design: .rounded)).monospacedDigit()
                .foregroundStyle(item.unlocked ? awardMuted : item.medal.group.color)
        }.lineLimit(1).minimumScaleFactor(0.68)
            .frame(maxWidth: .infinity).padding(.vertical, 7)
            .background(item.medal.group.color.opacity(selected ? 0.11 : 0), in: RoundedRectangle(cornerRadius: 12))
            .contentShape(Rectangle())
    }
}

struct AwardGallery: View {
    let book: AwardBook
    @State private var selection: String?
    private var current: MedalStatus? {
        book.medals.first { $0.id == selection } ?? book.latest ?? book.next
    }
    private var detail: some View {
        Group {
            if let item = current {
                HStack(spacing: 12) {
                    MedalArt(item: item, size: 53).id(item.id)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(item.medal.name).font(.headline)
                        Text(item.medal.rule).font(.subheadline)
                        Text(item.detail).font(.caption.monospacedDigit()).foregroundStyle(item.medal.group.color)
                    }.fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                    if let next = book.next, next.id != item.id {
                        Button("下一枚") { selection = next.id }
                            .font(.caption).buttonStyle(.bordered).fixedSize()
                    }
                }.foregroundStyle(awardInk).padding(12)
                    .background(item.medal.group.color.opacity(0.09), in: RoundedRectangle(cornerRadius: 16))
            }
        }
    }
    var body: some View {
        VStack(spacing: 13) {
            AwardHeading(book: book)
            detail
            ScrollView {
                VStack(spacing: 15) {
                    if !book.complete {
                        Text("历史尚未补齐，奖章会随数据更新。").font(.caption).foregroundStyle(GoldDay.light)
                    }
                    ForEach(MedalGroup.allCases, id: \.self) { group in
                        #if os(iOS)
                        let columns = 3
                        #else
                        let columns = 5
                        #endif
                        AwardRow(group: group, book: book, columns: columns, selected: current?.id) { selection = $0.id }
                    }
                    Text("按 UTC+8 的每日总量计算，日期为首次达成日。模型按已标注名称去重。")
                        .font(.caption).foregroundStyle(awardMuted)
                }.padding(.vertical, 4)
            }
        }.padding(18).background(awardBase)
        #if os(iOS)
        .preferredColorScheme(.dark)
        #endif
    }
}

#if os(macOS)
struct MacAwardGallery: View {
    let snapshot: Snapshot
    @State private var book: AwardBook?
    var body: some View {
        Group {
            if let book { AwardGallery(book: book) }
            else { ProgressView("正在核对历史记录") }
        }.frame(width: 530, height: 552)
            .task(id: ObjectIdentifier(snapshot.projections)) {
                let raw = snapshot
                let next = await Task.detached(priority: .userInitiated) { AwardBook(local: raw) }.value
                if !Task.isCancelled { book = next }
            }
    }
}
#else
struct PhoneAwardGallery: View {
    let data: PhoneSnapshot
    @State private var book: AwardBook?
    var body: some View {
        Group {
            if let book { AwardGallery(book: book) }
            else { ProgressView("正在核对历史记录") }
        }.navigationBarTitleDisplayMode(.inline)
            .task(id: data.updated) {
                let raw = data
                let next = await Task.detached(priority: .userInitiated) {
                    AwardBook(days: raw.days, updated: raw.updated, complete: raw.fullHistory == true)
                }.value
                if !Task.isCancelled { book = next }
            }
    }
}
#endif
