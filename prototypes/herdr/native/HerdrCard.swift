import SwiftUI

private extension HerdrTool {
    var tint: Color {
        switch self {
        case .codex: return Color(red:0.45,green:0.71,blue:0.99)
        case .anti: return Color(red:0.79,green:0.64,blue:0.99)
        case .claude: return Color(red:1,green:0.63,blue:0.4)
        }
    }
}

/// Standalone compact inspector for the existing 486 × 424 Mac layout.
/// Render in a scroll container when width, type scale, or seat count varies.
struct HerdrCard: View {
    let source: HerdrProjection
    let through: String
    var waiting = false
    var columns = 2
    @Environment(\.dynamicTypeSize) private var fontScale
    @State private var span = 7
    @State private var workspace: String?
    @State private var selected: HerdrSeat?

    private let mint = Color(red:0.4,green:0.87,blue:0.73)
    private let muted = Color(red:0.68,green:0.75,blue:0.82)
    private let inset = Color(red:0.12,green:0.16,blue:0.21)
    private func count(_ n: Int64) -> String {
        if n>=100_000_000 {return String(format:"%.2f 亿",Double(n)/100_000_000)}
        if n>=10000 {return String(format:"%.1f 万",Double(n)/10000)}
        return n.formatted()
    }
    private func percentage(_ n: Int64, _ whole: Int64) -> String {
        guard whole>0 else {return "—"}
        let value = Double(n)*100/Double(whole)
        if n==whole {return "100%"}
        if value>0 && value<0.1 {return "<0.1%"}
        if value>99.95 {return ">99.9%"}
        return String(format:"%.1f%%",value)
    }
    private func choice(_ title: String, _ active: Bool, tap: @escaping ()->Void) -> some View {
        Button(action:tap) {
            Text(title).font(.system(size:12,weight:active ? .semibold:.regular))
                .foregroundStyle(active ? .white : muted)
                .padding(.horizontal,9).frame(minHeight:27)
                .background(active ? Color.white.opacity(0.14) : .clear,in:RoundedRectangle(cornerRadius:7))
                .contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityAddTraits(active ? .isSelected:[])
    }
    private var ranges: some View {
        HStack(spacing:1) {
            ForEach([1,7,30],id:\.self) { n in
                choice(n==1 ? "今日":"近 \(n) 天",span==n) {
                    span=n; selected=nil
                }
            }
        }.padding(3).background(inset,in:RoundedRectangle(cornerRadius:10))
    }
    private var heading: some View {
        HStack(spacing:7) {
            Image(systemName:"rectangle.split.3x1.fill").foregroundStyle(.orange)
            Text("Herdr 协作").font(.system(size:18,weight:.bold))
            Text("模拟数据").font(.system(size:11)).foregroundStyle(muted)
        }.fixedSize()
    }
    private func summary(_ data: HerdrSummary) -> some View {
        let unavailable=waiting || data.dayCount==0
        return HStack(spacing:8) {
            VStack(alignment:.leading,spacing:4) {
                Text("关联用量 · Token").font(.system(size:12,weight:.medium)).foregroundStyle(muted)
                Text(unavailable ? "—":count(data.linked))
                    .font(.system(size:29,weight:.bold,design:.rounded)).foregroundStyle(mint)
                    .lineLimit(1).minimumScaleFactor(0.7)
                Text(data.dayCount>0 ? "TPT 总量  \(count(data.total))":"暂无计量记录")
                    .font(.system(size:12)).foregroundStyle(muted)
            }.frame(maxWidth:.infinity,alignment:.leading)
            if data.dayCount>0 && !waiting {
                VStack(alignment:.leading,spacing:6) {
                    Text("其余用量").font(.system(size:12)).foregroundStyle(muted)
                    Text(count(data.total-data.linked)).font(.system(size:17,weight:.semibold,design:.rounded))
                        .lineLimit(1).minimumScaleFactor(0.75)
                }.frame(minWidth:90,alignment:.leading)
            }
            ZStack {
                Circle().stroke(Color.white.opacity(0.1),lineWidth:6)
                Circle().trim(from:0,to:unavailable ? 0 : CGFloat(data.ratio ?? 0))
                    .stroke(mint,lineWidth:6).rotationEffect(.degrees(-90))
                VStack(spacing:2) {
                    Text(unavailable ? "—":percentage(data.linked,data.total))
                        .font(.system(size:14,weight:.bold,design:.rounded)).lineLimit(1).minimumScaleFactor(0.7)
                    Text("占总量").font(.system(size:10)).foregroundStyle(muted)
                }.padding(.horizontal,3)
            }.frame(width:65,height:65)
        }.padding(.horizontal,16).padding(.vertical,12).background(inset,in:RoundedRectangle(cornerRadius:14))
    }
    private func ranking(_ row: HerdrRow, peak: Int64, linked: Int64) -> some View {
        Button { selected=row.id } label:{
            VStack(spacing:7) {
                HStack(spacing:5) {
                    Text(row.id.pane).font(.system(size:13,weight:.bold)).foregroundStyle(mint)
                    Spacer(minLength:0)
                    Text(count(row.tokens)).font(.system(size:13,weight:.semibold))
                    Text(percentage(row.tokens,linked)).font(.system(size:11)).foregroundStyle(muted)
                        .frame(minWidth:42,alignment:.trailing)
                    Image(systemName:"chevron.right").font(.system(size:9,weight:.bold)).foregroundStyle(muted)
                }.lineLimit(1).minimumScaleFactor(0.72)
                GeometryReader { g in
                    HStack(spacing:0) {
                        ForEach(HerdrTool.allCases,id:\.self) { tool in
                            let n = row.usage[tool,default:0]
                            Rectangle().fill(tool.tint).frame(width:g.size.width*CGFloat(n)/CGFloat(max(peak,1)))
                        }
                    }.frame(maxWidth:.infinity,alignment:.leading).background(Color.white.opacity(0.08)).clipShape(Capsule())
                }.frame(height:5)
            }.padding(.vertical,6).padding(.horizontal,9).background(inset.opacity(0.75),in:RoundedRectangle(cornerRadius:9))
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityLabel("\(row.id.space) \(row.id.pane)，\(row.tokens) Token，\(percentage(row.tokens,linked))")
    }
    private func breakdown(_ row: HerdrRow) -> some View {
        VStack(alignment:.leading,spacing:9) {
            HStack {
                Text("\(row.id.space) · \(row.id.pane)").font(.headline)
                Spacer()
                Button("返回排行") {selected=nil}.buttonStyle(.plain).foregroundStyle(mint)
            }
            Text("\(row.tokens.formatted()) Token").font(.title2.bold()).foregroundStyle(mint)
            ForEach(HerdrTool.allCases,id:\.self) { tool in
                if let n = row.usage[tool] {
                    HStack {
                        Circle().fill(tool.tint).frame(width:8,height:8)
                        Text(tool.title); Spacer();Text(n.formatted())
                    }
                }
            }
        }.font(.system(size:13)).padding(12).background(inset,in:RoundedRectangle(cornerRadius:12))
    }
    private func contents(_ data: HerdrSummary) -> some View {
        VStack(alignment:.leading,spacing:10) {
            ViewThatFits(in:.horizontal) {
                HStack {heading;Spacer(minLength:8);ranges}.fixedSize(horizontal:false,vertical:true)
                VStack(alignment:.leading,spacing:7) {heading;ranges}
            }
            summary(data)
            if data.ranking.isEmpty && workspace==nil {
                Text(waiting ? "仅有一次观察，接入前的用量不分配给工位。" :
                    data.dayCount>0 ? "这段时间没有可关联的工位记录。":"还没有用量记录。")
                    .font(.callout).foregroundStyle(muted).padding(.vertical,14)
            } else {
                ViewThatFits(in:.horizontal) {
                    HStack(spacing:4) {
                        choice("全部工位",workspace==nil) {workspace=nil;selected=nil}
                        ForEach(source.aliases,id:\.self) { name in
                            choice(name,workspace==name) {workspace=name;selected=nil}
                        }
                    }.fixedSize()
                    Menu(workspace ?? "全部工位") {
                        Button("全部工位") {workspace=nil;selected=nil}
                        ForEach(source.aliases,id:\.self) { name in
                            Button(name) {workspace=name;selected=nil}
                        }
                    }
                }
                if let selected,let row=data.ranking.first(where:{$0.id==selected}) {
                    breakdown(row)
                } else if let peak=data.ranking.first?.tokens {
                    let col=fontScale.isAccessibilitySize ? 1 : max(1,columns)
                    let rowCount=(data.ranking.count+col-1)/col
                    HStack(alignment:.top,spacing:12) {
                        ForEach(0..<col,id:\.self) { i in
                            VStack(spacing:6) {
                                ForEach(Array(data.ranking.dropFirst(i*rowCount).prefix(rowCount))) { row in
                                    ranking(row,peak:peak,linked:data.linked)
                                }
                            }.frame(maxWidth:.infinity,alignment:.leading)
                        }
                    }
                    HStack(spacing:13) {
                        ForEach(HerdrTool.allCases,id:\.self) { tool in
                            HStack(spacing:4) {
                                Circle().fill(tool.tint).frame(width:7,height:7)
                                Text(tool.title)
                            }
                        }
                    }.font(.system(size:11)).foregroundStyle(muted)
                } else {
                    Text("这个工作室在所选时段内没有关联用量。").font(.callout)
                }
            }
        }
    }
    var body: some View {
        Group {
            if let data=try? source.summary(through:through,span:span,space:workspace) {contents(data)}
            else {Text("暂时无法核对用量记录。")}
        }.monospacedDigit().foregroundStyle(Color.white)
        .padding(14).frame(maxWidth:.infinity,alignment:.topLeading)
        .background(Color(red:0.055,green:0.076,blue:0.105))
    }
}
