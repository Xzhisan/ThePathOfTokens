import SwiftUI
#if !USAGE_WIDGET
import Combine
import WidgetKit
private final class HeatHover: ObservableObject { @Published var index: Int? }
#endif

#if !USAGE_WIDGET
@MainActor final class HeatmapPreferences: ObservableObject {
    static let shared = HeatmapPreferences()
    @Published private(set) var range = HeatmapRange.read()
    @Published var saveError: String?
    private let changed = Notification.Name(TokenAtlasIdentity.base + ".heatmapRangeChanged")
    private var subscription: AnyCancellable?

    private init() {
        subscription = DistributedNotificationCenter.default().publisher(for: changed)
            .receive(on: RunLoop.main).sink { [weak self] _ in
                let saved = HeatmapRange.read()
                if self?.range != saved { self?.range = saved }
            }
    }

    func select(_ new: HeatmapRange) {
        guard new != range else { return }
        do {
            try new.write()
            range = new
            saveError = nil
            DistributedNotificationCenter.default().postNotificationName(changed, object: nil, userInfo: nil, deliverImmediately: true)
            WidgetCenter.shared.reloadTimelines(ofKind: TokenAtlasIdentity.widgetKind)
        } catch {
            saveError = error.localizedDescription
        }
    }
}

@MainActor final class ThemePreferences: ObservableObject {
    static let shared = ThemePreferences()
    @Published private(set) var mode = AppTheme.read()
    private var subscription: AnyCancellable?

    private init() {
        subscription = DistributedNotificationCenter.default().publisher(for: AppTheme.changed)
            .receive(on: RunLoop.main).sink { [weak self] _ in
                let saved = AppTheme.read()
                if self?.mode != saved { self?.mode = saved }
            }
    }

    func select(_ new: AppTheme) {
        guard new != mode else { return }
        mode = new
        try? new.write()
        DistributedNotificationCenter.default().postNotificationName(AppTheme.changed, object: nil, userInfo: nil, deliverImmediately: true)
        WidgetCenter.shared.reloadTimelines(ofKind: TokenAtlasIdentity.widgetKind)
    }
}
#endif

private struct HeatGrid {
    static let left: CGFloat = 16, top: CGFloat = 13
    let width: CGFloat, height: CGFloat, weeks: Int
    var column: CGFloat { Self.columnWidth(width, weeks: weeks) }
    var row: CGFloat { max(1,(height-Self.top)/7) }

    private static func columnWidth(_ width: CGFloat, weeks: Int) -> CGFloat {
        max(1, (width - left) / CGFloat(weeks))
    }

    static func compactHeight(width: CGFloat, weeks: Int) -> CGFloat {
        let rowPitch = min(13, max(9, columnWidth(width, weeks: weeks) * 0.9))
        let headerAndSpacing: CGFloat = 22
        return headerAndSpacing + top + 7 * rowPitch
    }

    func slot(_ index: Int) -> CGRect {
        CGRect(x:Self.left+CGFloat(index/7)*column,y:Self.top+CGFloat(index%7)*row,width:column,height:row)
    }
    func tile(_ index: Int) -> CGRect {
        let rect=slot(index)
        let w=max(1,column-min(2.6,column*0.14))
        let h=max(1,min(row-min(2.3,row*0.16),w*0.78))
        return CGRect(x:rect.midX-w/2,y:rect.midY-h/2,width:w,height:h)
    }
    func index(at p:CGPoint) -> Int? {
        guard p.x>=Self.left,p.x<width,p.y>=Self.top,p.y<height else{return nil}
        let week=Int((p.x-Self.left)/column), weekday=Int((p.y-Self.top)/row)
        return week<weeks && weekday<7 ? week*7+weekday : nil
    }
}

private struct Heatmap: View {
    let chart: UsageChart, now: Date, selected: Date, range: HeatmapRange, width: CGFloat
    let dailyChart: UsageChart
    var widgetFocus: Date? = nil
    var pick: ((Date) -> Void)?
    @Environment(\.colorScheme) private var colorScheme
    #if !USAGE_WIDGET
    @ObservedObject private var preferences = HeatmapPreferences.shared
    @StateObject private var hover = HeatHover()
    @State private var browsing: Date?
    #endif

    init(chart: UsageChart, now: Date, selected: Date, range: HeatmapRange, width: CGFloat,
         dailyChart: UsageChart, widgetFocus: Date?, pick: ((Date) -> Void)?) {
        self.chart = chart
        self.now = now
        self.selected = selected
        self.range = range
        self.width = width
        self.dailyChart = dailyChart
        self.widgetFocus = widgetFocus
        self.pick = pick
    }

    private var rangeSelector: some View {
        #if USAGE_WIDGET
        Text(range.title).foregroundStyle(Ink.mute)
        #else
        Menu {
            Picker("热力图范围", selection: Binding(get: { range }, set: preferences.select)) {
                ForEach(HeatmapRange.allCases, id: \.self) { option in
                    Text("\(option.title)（\(option.rawValue) 周）").tag(option)
                }
            }
        } label: {
            HStack(spacing: 3) { Text(range.title); Image(systemName: "chevron.down").font(.system(size: 7)) }
        }
        .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
        .accessibilityLabel("热力图范围，\(range.title)，\(range.rawValue) 周")
        .help("选择近半年、近一年或近两年，三个 Mac 界面共用此设置")
        #endif
    }

    private var legend: some View {
        HStack(spacing: 2.5) {
            Text("无")
            RoundedRectangle(cornerRadius: 1.5).fill(UsageRarity.none.color).frame(width: 8, height: 5)
            Text("未达").padding(.leading, 2)
            RoundedRectangle(cornerRadius: 1.5).fill(UsageRarity.below.color).frame(width: 8, height: 5)
            Text("少").padding(.leading, 2)
            ForEach(UsageRarity.positive) { tier in
                RoundedRectangle(cornerRadius: 1.5).fill(tier.color).frame(width: 8, height: 5)
            }
            GoldDayMark(radius: 1.5, animated: false).frame(width: 8, height: 5)
            GoldDayMark(radius: 1.5, radiant: true, animated: false).frame(width: 8, height: 5)
            Text("多")
        }.fixedSize().foregroundStyle(Ink.mute)
            .accessibilityElement(children: .ignore)
            .help((chart.relative ? "个人强度 · 个人七档之上保留全日金色标记" : UsageRarity.legendText) + "\n金光 · " + GoldDay.label)
            .accessibilityLabel("每日用量等级。" + UsageRarity.legendText + "。金光，" + GoldDay.label)
    }

    private func pageButton(_ viewport: HeatmapViewport, step: Int) -> some View {
        let index = viewport.dayIndex(onPage: viewport.page + step, todayIndex: chart.todayIndex)
        let label = step < 0 ? "上一页，查看较早日期" : "下一页，查看较近日期"
        let icon = Image(systemName: step < 0 ? "chevron.left" : "chevron.right")
            .frame(width: 17, height: 16).contentShape(Rectangle())
        return Group {
            if let index {
                #if USAGE_WIDGET
                Button(intent: SelectUsage(value: range.pageOption(for: chart.keys[index]))) { icon }
                #else
                Button {
                    browsing = chart.dates[index]
                    hover.index = nil
                } label: { icon }
                #endif
            } else {
                icon.opacity(0.25).accessibilityHidden(true)
            }
        }.buttonStyle(.plain).accessibilityLabel(label).help(label)
    }

    var body: some View {
        let selectedIndex = chart.index(of: selected)
        #if USAGE_WIDGET
        let focus = widgetFocus
        let hovered: Int? = nil
        #else
        let focus = browsing
        let hovered = hover.index
        #endif
        let viewport = HeatmapViewport(range: range, plotWidth: width - HeatGrid.left,
                                       focusIndex: focus.flatMap(chart.index(of:)) ?? selectedIndex)
        let lastDay = min(viewport.days.upperBound - 1, chart.todayIndex)
        let firstKey = chart.keys[viewport.dayOffset], lastKey = chart.keys[lastDay]
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) {
                Text(chart.relative ? "个人强度" : "每日用量").font(.system(size: 11, weight: .semibold)).fixedSize()
                rangeSelector
                if viewport.pageCount > 1 {
                    HStack(spacing: 1) {
                        pageButton(viewport, step: -1)
                        Text("\(viewport.page + 1)/\(viewport.pageCount)").fixedSize()
                            .accessibilityLabel("第 \(viewport.page + 1) 页，共 \(viewport.pageCount) 页")
                        pageButton(viewport, step: 1)
                    }.foregroundStyle(Ink.text)
                }
                if let i = hovered, viewport.days.contains(i) {
                    let total = dailyChart.heatTotals[i]
                    let gold = GoldDay.qualifies(total)
                    let level = total >= GoldDay.radiant ? "✦ 流光金边" : gold ? "✦ 金色光晕" : chart.rarities[i].name
                    Text(chart.keys[i] + " · " + compact(chart.heatTotals[i]) + " " + chart.metric.unit + " · " + level)
                        .lineLimit(1).minimumScaleFactor(0.8).foregroundStyle(gold ? GoldDay.light : Ink.text)
                        .help(gold ? GoldDay.label : chart.rarities[i].name).accessibilityHidden(true)
                } else if width >= 350 || viewport.pageCount > 1 {
                    Text(firstKey.prefix(7) + " – " + lastKey.prefix(7)).lineLimit(1)
                        .foregroundStyle(Ink.mute)
                        .help(firstKey + " 至 " + lastKey + "，UTC+8")
                }
                Spacer(minLength: 0)
                if width >= 380 || (width >= 235 && hovered == nil && viewport.pageCount == 1) { legend }
            }.font(.system(size: 9, weight: .medium, design: .monospaced))
            GeometryReader { geo in
                let grid = HeatGrid(width: geo.size.width, height: geo.size.height, weeks: viewport.weeksPerPage)
                let plot = Canvas { g, _ in
                    let _ = colorScheme
                    for i in viewport.days {
                        let local = i - viewport.dayOffset
                        let week = i / 7, weekday = i % 7, rect = grid.tile(local)
                        if weekday == 0, let label = chart.monthLabels[week], local / 7 < viewport.weeksPerPage - 1 {
                            g.draw(Text(label).font(.system(size: 9)).foregroundStyle(Ink.mute),
                                   at: CGPoint(x: rect.minX, y: 5), anchor: .leading)
                        }
                        if local < 7, let label = [0: "一", 3: "四", 6: "日"][weekday] {
                            g.draw(Text(label).font(.system(size: 9)).foregroundStyle(Ink.mute), at: CGPoint(x: 5, y: rect.midY))
                        }
                        guard i <= chart.todayIndex else { continue }
                        let radius = min(2.8, rect.height * 0.23)
                        let shape = Path(roundedRect: rect, cornerRadius: radius)
                        g.fill(shape, with: .color(chart.rarities[i].color))
                        let selectedDay = i == selectedIndex
                        if selectedDay || hovered == i {
                            let inner = rect.insetBy(dx: 1, dy: 1)
                            if selectedDay { g.stroke(shape, with: .color(Ink.bg), lineWidth: 1.8) }
                            g.stroke(Path(roundedRect: inner, cornerRadius: max(1, radius - 0.6)),
                                     with: .color(Ink.selectionStroke.opacity(selectedDay ? 1 : 0.72)), lineWidth: selectedDay ? 1.8 : 1)
                        }
                    }
                }.overlay(alignment: .topLeading) {
                    ForEach(dailyChart.goldIndices.filter { viewport.days.contains($0) }, id: \.self) { i in
                        let cell = grid.tile(i - viewport.dayOffset)
                        GoldDayMark(radius: min(2.8, cell.height * 0.23), radiant: dailyChart.heatTotals[i] >= GoldDay.radiant,
                                    animated: pick != nil,
                                    selected: i == selectedIndex || hovered == i)
                            .frame(width: cell.width, height: cell.height)
                            .position(x: cell.midX, y: cell.midY)
                    }
                }
                #if USAGE_WIDGET
                plot.overlay(alignment: .topLeading) {
                    HStack(spacing: 0) {
                        ForEach(0..<viewport.weeksPerPage, id: \.self) { week in
                            VStack(spacing: 0) {
                                ForEach(0..<7, id: \.self) { weekday in
                                    let i = viewport.dayOffset + week * 7 + weekday
                                    DayTarget(day: chart.dates[i], now: now, formattedKey: chart.keys[i])
                                        .frame(width: grid.column, height: grid.row)
                                }
                            }
                        }
                    }.padding(.top, HeatGrid.top).padding(.leading, HeatGrid.left)
                }
                #else
                plot.contentShape(Rectangle())
                    .gesture(SpatialTapGesture().onEnded { tap in
                        if let local = grid.index(at: tap.location) {
                            let index = viewport.dayOffset + local
                            if index <= chart.todayIndex { pick?(chart.dates[index]) }
                        }
                    })
                    .onContinuousHover { phase in
                        var target: Int?
                        if case let .active(point) = phase, let local = grid.index(at: point) {
                            let index = viewport.dayOffset + local
                            if index <= chart.todayIndex { target = index }
                        }
                        if hover.index != target { hover.index = target }
                    }
                #endif
            }
        }.accessibilityLabel("每日用量热力图，\(range.rawValue) 周，当前显示 \(firstKey) 至 \(lastKey)")
        #if !USAGE_WIDGET
        .onChange(of: range) { _, _ in browsing = nil; hover.index = nil }
        .onChange(of: Calendar8.clock.startOfDay(for: selected)) { _, _ in browsing = nil; hover.index = nil }
        .alert("未能保存热力图范围", isPresented: Binding(get: { preferences.saveError != nil }, set: {
            if !$0 { preferences.saveError = nil }
        })) { Button("好") { preferences.saveError = nil } } message: { Text(preferences.saveError ?? "") }
        #endif
    }
}

private struct Bars: View {
    let chart: UsageChart, now: Date, selected: Date
    var pick: ((Date) -> Void)?
    @Environment(\.colorScheme) private var colorScheme
    var body: some View {
        let bars = chart.bars, peak = max(1, chart.peak)
        let selectedDay = Calendar8.clock.startOfDay(for: selected)
        GeometryReader { geo in
            let dx=geo.size.width/14, h=max(8,geo.size.height-15)
            let plot = Canvas { g,_ in
                let _ = colorScheme
                for j in 0...2 {
                    let y=1+(h-2)*CGFloat(j)/2
                    var p=Path(); p.move(to: CGPoint(x:0,y:y)); p.addLine(to:CGPoint(x:geo.size.width,y:y))
                    g.stroke(p,with:.color(Ink.gridLine),style:StrokeStyle(lineWidth:0.65,dash:j==2 ? [] : [2,3]))
                }
                for (i, barDay) in bars.enumerated() {
                    let v=barDay.total, x=dx*(CGFloat(i)+0.5), w=min(24,dx*0.6)
                    let height=max(1.7,(h-2)*CGFloat(v)/CGFloat(peak))
                    let highlight = selectedDay == barDay.day
                    let r=CGRect(x:x-w/2,y:h-height,width:w,height:height)
                    let bar=Path(roundedRect:r,cornerRadius:min(3,height/2))
                    g.drawLayer { layer in
                        layer.clip(to:bar)
                        layer.fill(bar,with:.color(Ink.levels[0]))
                        if v>0 {
                            var bottom=r.maxY
                            for (source, used) in zip(PlatformID.allCases, barDay.amounts) {
                                guard used>0 else{continue}
                                let segment=height*CGFloat(used)/CGFloat(v)
                                bottom-=segment
                                layer.fill(Path(CGRect(x:r.minX,y:bottom,width:w,height:segment)),with:.color(source.tint))
                            }
                        }
                    }
                    if highlight {
                        g.stroke(bar,with:.color(Ink.text),lineWidth:1.2)
                    }
                    if let label = barDay.label {
                        g.draw(Text(label).font(.system(size:9,design:.monospaced)).foregroundStyle(i==13 ? Ink.warm : Ink.mute),at:CGPoint(x:i == 0 ? 0 : i == 13 ? geo.size.width : x,y:h+8),
                                   anchor:i == 0 ? .leading : i == 13 ? .trailing : .center)
                    }
                }
            }
            if let pick {
                plot.contentShape(Rectangle()).gesture(SpatialTapGesture().onEnded { tap in
                    pick(bars[min(13,max(0,Int(tap.location.x/dx)))].day)
                })
            } else {
                #if USAGE_WIDGET
                plot.overlay {
                    HStack(spacing: 0) {
                        ForEach(bars.indices, id: \.self) { i in
                            DayTarget(day: bars[i].day, now: now, formattedKey: bars[i].key)
                                .frame(width: dx, height: geo.size.height)
                        }
                    }
                }
                #else
                plot
                #endif
            }
        }.accessibilityLabel("近十四天每日合计，最高\(compact(peak)) Token")
    }
}
func quotaURL(_ id: String) -> URL {
    var link = URLComponents()
    link.scheme = "tokenatlas"; link.host = "quota-history"
    link.queryItems = [URLQueryItem(name:"id",value:id)]
    return link.url!
}

struct Dashboard: View {
    let snapshot: Snapshot, now: Date, selected: Date, wide: Bool
    var pick: ((Date) -> Void)? = nil
    var agent:PlatformID?=nil
    var focus:((PlatformID?)->Void)?=nil
    var quotaPage=0
    var quotaStyle:QuotaStyle = .sectors
    var refreshQuotas: (() -> Void)? = nil
    var checkingQuotas = false
    var refreshing = false
    var footerAccessory: (() -> AnyView)? = nil
    #if USAGE_WIDGET
    var heatRange: HeatmapRange = .year
    var widgetHeatFocus: Date? = nil
    #else
    @ObservedObject var heatPreferences = HeatmapPreferences.shared
    private var heatRange: HeatmapRange { heatPreferences.range }
    private var widgetHeatFocus: Date? { nil }
    #endif
    @Binding var usage: UsagePanelState
    #if ATLAS_LAB
    @AppStorage("atlas.measure") private var measure = AtlasMetric.all
    @AppStorage("atlas.relative") private var relative = false
    @State private var derived: Snapshot?
    @State private var showingLab = false
    @State private var showingAwards = false
    private var display: Snapshot {
        guard let derived, derived.updated == snapshot.updated, derived.metric == measure,
              derived.relative == relative else { return snapshot }
        return derived
    }
    #else
    private var display: Snapshot { snapshot }
    #endif
    private var dayPick: ((Date) -> Void)? {
        guard let pick else { return nil }
        return { date in usage.setCumulative(false); pick(date) }
    }
    private var today:Bool {Calendar8.clock.isDate(now,inSameDayAs:selected)}

    private var coverageNotice: (title: String, detail: String)? {
        let work = snapshot.unmeteredWorkTime(on: selected)
        let codex = snapshot.unmeteredCodexTime(on: selected)
        guard work != nil || codex != nil else { return nil }
        var detail = [String]()
        let included = snapshot.workDays?[Calendar8.key(selected)] ?? 0
        if included>0 { detail.append("Codex 已包含本机 Work 的 " + included.formatted() + " Token。") }
        if let work {
            detail.append(Calendar8.hm.string(from: work) + " 观察到 GPT Work 会话活动，本机没有对应的云端 Token 明细。")
        }
        if let codex {
            detail.append(Calendar8.hm.string(from: codex) + " 的本地 Codex 调用缺少精确 Token 数。")
        }
        detail.append("时间为 UTC+8。当日和累计只合计可核实的用量。")
        let title = work != nil && codex != nil ? "Work 云端待核实 · Codex 明细有缺" : work != nil ? "Work 云端用量待核实" : "Codex 有活动 · Token 明细缺失"
        return (title, detail.joined(separator: "\n"))
    }

    private func noticeLabel(_ notice: (title: String, detail: String)) -> some View {
        Text(notice.title)
            .font(.system(size: 9, weight: .medium))
            .foregroundStyle(Ink.warm)
            .lineLimit(1)
            .help(notice.detail)
            .accessibilityHint(notice.detail)
    }

    private var lifetimeValue:some View {
        let total = snapshot.lifetime
        return VStack(spacing:1) {
            Text("累计消耗 · Token").font(.system(size:10,weight:.medium)).foregroundStyle(Ink.mute)
            Text(compact(total)).font(.system(size:wide ? 29 : 22,weight:.bold,design:.rounded))
                .lineLimit(1).minimumScaleFactor(0.8).monospacedDigit().foregroundStyle(Ink.text)
                .help(total.formatted()+" Token · 点按查看输入、缓存和输出").accessibilityLabel("累计消耗 "+total.formatted()+" Token")
        }
    }
    private var lifetime: some View {
        UsageControl(option: "lifetime", action: {
            usage.select(.parts)
            usage.setCumulative(true)
            focus?(nil)
        }) { lifetimeValue }
        .accessibilityHint("查看普通输入、缓存读取和输出，可切换当日或累计")
    }

    private func recentBars(_ chart: UsageChart) -> some View {
        let peak = chart.peak
        return VStack(alignment: .leading, spacing: 3) {
            HStack {
                Text(display.metric == .all ? "近 14 天" : "14 天 · "+display.metric.rawValue).lineLimit(1).minimumScaleFactor(0.75).font(.system(size: 11, weight: .semibold))
                Spacer(minLength: 2)
                #if ATLAS_LAB
                Menu {
                    Picker("统计口径",selection:$measure) {
                        ForEach(AtlasMetric.allCases) { m in Text(m.rawValue).tag(m).disabled(snapshot.projectedScope && m == .events) }
                    }
                    Divider()
                    Toggle("个人相对强度",isOn:$relative).disabled(measure == .events)
                    Text("仅统计有明细的记录。计量次数按正增量事件计，自动使用相对色阶。")
                } label: { Image(systemName:"slider.horizontal.3").foregroundStyle(Color.mint) }
                .menuStyle(.borderlessButton).fixedSize().help("更改热力图、柱状图和来源占比的统计口径")
                #endif
                Text("峰值 " + compact(peak)).lineLimit(1).minimumScaleFactor(0.7)
                    .font(.system(size: 9, design: .monospaced)).foregroundStyle(Ink.mute).lineLimit(1)
            }
            Bars(chart: chart, now: now, selected: selected, pick: dayPick)
        }
    }

    private var daySummary:some View {
        let title=today ? "当日汇总" : Calendar8.md.string(from:selected)+" 汇总"
        let total=display.total(selected)
        return VStack(alignment:.leading,spacing:2) {
            HStack(spacing:4) {
                Text(title+(display.metric == .all ? (snapshot.partial(selected) ? " · 已统计" : "") : " · "+display.metric.rawValue)).lineLimit(1)
                if !today {
                    #if USAGE_WIDGET
                    Button(intent:SelectUsage(value:"today")){Text("今天")}.buttonStyle(.plain).foregroundStyle(Ink.levels[3])
                    #else
                    if let dayPick {Button("今天"){dayPick(now)}.buttonStyle(.plain).foregroundStyle(Ink.levels[3])}
                    #endif
                }
            }.font(.system(size:10,weight:.medium)).foregroundStyle(Ink.mute)
            Text(compact(total)).font(.system(size:wide ? 22 : 16,weight:.semibold,design:.rounded))
                .monospacedDigit().lineLimit(1).accessibilityLabel(title+" "+total.formatted()+" "+display.metric.unit)
        }
    }
    private var sources:some View {
        let active = display.sources(on: selected)
        let layout = wide ? AnyLayout(VStackLayout(alignment: .trailing, spacing: 3))
                          : AnyLayout(HStackLayout(spacing: 9))
        return layout {
            ForEach(active.prefix(2),id:\.self){p in
                HStack(spacing:5) {
                    RoundedRectangle(cornerRadius:1.5).fill(p.tint).frame(width:6,height:6)
                    Text(p.name).foregroundStyle(Ink.mute)
                    Text(compact(display.amount(p,on:selected))).monospacedDigit()
                }
            }
            if active.count>2 {Text("另有 "+String(active.count-2)+" 个来源").font(.caption2).foregroundStyle(Ink.mute)}
        }.font(.system(size:wide ? 11 : 9,weight:.medium)).lineLimit(1)
    }

    var body:some View {
        if snapshot.remaining == 0 && snapshot.detectedSources.isEmpty && snapshot.lifetime == 0 {
            VStack(spacing: 8) {
                Image(systemName: "folder.badge.questionmark").foregroundStyle(Ink.mute)
                Text("尚未发现用量来源").font(.headline)
                Text(snapshot.coverageIssues.first ?? snapshot.relevantAdapterIssues.first ?? "添加本机 Agent 的数据位置，或导入已有用量。")
                    .font(.caption).foregroundStyle(Ink.mute)
                Link("设置数据来源", destination: URL(string: "tokenatlas://settings")!)
                    .font(.callout).foregroundStyle(Ink.warm)
            }.frame(maxWidth: .infinity, maxHeight: .infinity).foregroundStyle(Ink.text)
        } else {
            populated
        }
    }

    private var populated: some View {
        VStack(spacing:wide ? 7 : 4) {
            HStack(spacing:6) {
                daySummary.frame(maxWidth:.infinity,alignment:.leading)
                lifetime
                if wide { sources.frame(maxWidth:.infinity,alignment:.trailing) }
            }
            if !wide { sources.frame(maxWidth:.infinity,alignment:.trailing) }
            Divider().overlay(Ink.hairline)
            HStack(spacing:wide ? 12 : 6) {
                let recentExpired = (snapshot.expiredBalances ?? []).filter { item in
                    guard let end=item.reset else {return false}
                    return end <= now.timeIntervalSince1970 && now.timeIntervalSince1970-end < 86400
                }
                let meters=((snapshot.balances ?? []) + recentExpired).compactMap { item in
                    item.current(at:now) ?? (item.unit == "%" && now.timeIntervalSince1970 - (item.reset ?? item.observed) < 86400 ? item : nil)
                }
                if !meters.isEmpty {BalanceRail(items:snapshot.balancesByUsage(meters),asOf:now,refreshQuotas:refreshQuotas,checkingQuotas:checkingQuotas,page:quotaPage,style:quotaStyle,tracks:snapshot.quotaTracks ?? [:]);Divider().overlay(Ink.hairline)}
                GeometryReader { geo in
                    let chart = display.chart(ending: now, weeks: heatRange.rawValue)
                    let columns = geo.size.width >= 400
                    let reserve: CGFloat = 138
                    let minimumHeatHeight: CGFloat = 64
                    let panelWidth = min(365, floor(geo.size.width * 0.53))
                    let availableHeatHeight = columns ? min(179, max(minimumHeatHeight, geo.size.height - reserve))
                                                      : min(110, max(52, geo.size.height - 201))
                    let visibleWeeks = HeatmapViewport(range: heatRange, plotWidth: geo.size.width - HeatGrid.left,
                                                       focusIndex: nil).weeksPerPage
                    let heatHeight = heatRange == .halfYear ? availableHeatHeight
                        : min(availableHeatHeight, HeatGrid.compactHeight(width: geo.size.width, weeks: visibleWeeks))
                    let panel = UsagePanel(snapshot: usage.page == .sources ? display : snapshot, day: selected, agent: agent, focus: focus, state: $usage)
                    VStack(alignment: .leading, spacing: columns ? 5 : 3) {
                        Heatmap(chart: chart, now: now, selected: selected, range: heatRange,
                                width: geo.size.width, dailyChart: snapshot.chart(ending: now, weeks: heatRange.rawValue),
                                widgetFocus: widgetHeatFocus, pick: dayPick)
                            .frame(height: heatHeight)
                        Divider().overlay(Ink.hairline)
                        if columns {
                            HStack(alignment: .top, spacing: 9) {
                                recentBars(chart)
                                Divider().overlay(Ink.hairline)
                                panel.frame(width: panelWidth)
                            }.frame(maxHeight: .infinity)
                        } else {
                            recentBars(chart).frame(height: 36)
                            Divider().overlay(Ink.hairline)
                            panel
                        }
                        let notice = coverageNotice
                        let quotaIssues = snapshot.relevantAdapterIssues.filter { $0.contains(" 额度 · ") }
                        let showRank = snapshot.leaderboardRank != nil && snapshot.leaderboardDay == Calendar8.key(now)
                        let ownLine = geo.size.width < 320 || snapshot.remaining > 0 || !snapshot.coverageIssues.isEmpty || !quotaIssues.isEmpty || showRank
                        if let notice, ownLine { noticeLabel(notice) }
                        HStack(spacing:4) {
                            Circle().fill(snapshot.partial(selected) ? Ink.orange : Ink.levels[3]).frame(width:4,height:4)
                            if let notice, !ownLine {
                                noticeLabel(notice)
                            } else {
                                Text(snapshot.remaining>0 ? "正在补齐历史 · 剩余 \(snapshot.remaining) 份" : !snapshot.coverageIssues.isEmpty ? snapshot.coverageIssues.joined(separator:" · ") : "本机用量 · UTC+8").lineLimit(1)
                            }
                            Spacer(minLength:3)
                            if let rank = snapshot.leaderboardRank, showRank {
                                Link("今日榜 #"+String(rank),destination:URL(string:"tokenatlas://leaderboard")!).foregroundStyle(Ink.warm)
                            }
                            if let first = quotaIssues.first {
                                Text(first).foregroundStyle(Ink.orange).lineLimit(1)
                                    .help(quotaIssues.joined(separator: "\n"))
                            }
                            let last=Date(timeIntervalSince1970:snapshot.updated)
                            let stamp = refreshing ? "正在刷新…" : "用量 " + (Calendar8.clock.isDate(now,inSameDayAs:last) ? "" : Calendar8.md.string(from:last)+" ") + Calendar8.hm.string(from:last)
                            #if USAGE_WIDGET
                            Link("交互看板", destination: usage.interactiveURL(day: selected, agent: agent))
                                .foregroundStyle(Ink.warm).fixedSize()
                                .help("在 Mac 看板中悬停扇区查看模型和 Token")
                            Button(intent: RefreshUsageWidget()) {
                                HStack(spacing: 3) { Text(stamp); Image(systemName: "arrow.clockwise") }
                            }.buttonStyle(.plain).accessibilityLabel("刷新看板，" + stamp)
                             .help("读取本机最近一次采集的用量")
                            #else
                            #if ATLAS_LAB
                            Button { showingAwards = true } label: {
                                Label("成就", systemImage: "medal.fill").foregroundStyle(GoldDay.amber).fixedSize()
                            }.buttonStyle(.plain).help("成就奖章 · 查看首次获得日期和下一枚进度")
                            .popover(isPresented: $showingAwards, arrowEdge: .bottom) {
                                MacAwardGallery(snapshot: snapshot)
                            }
                            Button { showingLab = true } label: {
                                Label("洞察",systemImage:"waveform.path.ecg").foregroundStyle(Color.mint)
                            }.buttonStyle(.plain).help("用量异常、项目、时段、额度和数据健康")
                            .popover(isPresented:$showingLab,arrowEdge:.bottom) {
                                AtlasLab(snapshot:snapshot,day:selected)
                            }
                            #endif
                            if let footerAccessory { footerAccessory().fixedSize() }
                            Text(stamp)
                            #endif
                        }.font(.system(size:9,design:.monospaced)).foregroundStyle(Ink.mute).lineLimit(1)
                    }
                }
            }
        }.foregroundStyle(Ink.text)
        #if USAGE_WIDGET
        .contentTransition(.identity)
        .animation(nil, value: Calendar8.key(selected))
        #else
        .overlayPreferenceValue(QuotaTipKey.self){ tip in
            if let tip {
                GeometryReader { geo in
                    let a=geo[tip.anchor]
                    QuotaDetails(item:tip.item,tracks:snapshot.quotaTracks?[tip.item.id] ?? []).fixedSize(horizontal:false,vertical:true)
                        .offset(x:min(a.maxX+7,max(0,geo.size.width-250)),
                                y:max(0,min(a.minY,geo.size.height-CGFloat(52+42*(tip.item.accounts?.count ?? 1)))))
                        .allowsHitTesting(false)
                }
            }
        }
        .shareInspectionOverlay()
        #if ATLAS_LAB
        .task(id:"\(ObjectIdentifier(snapshot.projections))_\(measure.rawValue)_\(relative)") {
            let raw = snapshot, metric = snapshot.projectedScope && measure == .events ? AtlasMetric.all : measure, adaptive = relative
            if metric == .all && !adaptive { derived = nil; return }
            let next = await Task.detached(priority:.userInitiated) {
                let extra = metric == .all || raw.projectedScope ? nil : AtlasIndex.read(for:raw.updated)
                return raw.applying(metric,relative:adaptive,index:extra)
            }.value
            if !Task.isCancelled { derived = next }
        }
        .onChange(of:measure) { _,_ in usage.select(.sources); focus?(nil) }
        #endif
        #endif
    }
}
struct Waiting: View {
    var body: some View {
        VStack(alignment:.leading,spacing:10) {
            Image(systemName:"chart.dots.scatter").font(.title).foregroundStyle(Ink.warm)
            Text("Agent 用量").font(.title2.bold())
            Text("打开 App，读取本机的首次统计。").font(.callout).foregroundStyle(Ink.mute)
        }.frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.center).foregroundStyle(Ink.text)
    }
}
