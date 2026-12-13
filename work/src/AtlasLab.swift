import SwiftUI

private enum LabPage: String, CaseIterable, Identifiable {
    case day = "单日", projects = "项目", clock = "时段", quota = "续航", value = "估值", health = "数据健康"
    var id: Self { self }
}

struct ProjectRules: Codable {
    var aliases: [String:String] = [:]
    var hidden: Set<String> = []
    static var file: URL { Snapshot.base.appendingPathComponent("project-rules.json") }
    static func read() -> Self {
        guard let data = try? Data(contentsOf:file), let saved = try? JSONDecoder().decode(Self.self, from:data) else { return .init() }
        return saved
    }
    struct Row: Identifiable {
        let id: String, title: String
        var all: Int64 = 0, recent: Int64 = 0, selected: Int64 = 0
        var models = [String:Int64]()
    }
    func rows(_ source: [String:AtlasIndex.Project], today:String, since:String, on:String) -> [Row] {
        var groups = [String:Row]()
        for (key,item) in source where !hidden.contains(key) {
            let alias = aliases[key]?.trimmingCharacters(in:.whitespacesAndNewlines) ?? ""
            let id = alias.isEmpty ? key : "alias/" + alias
            var row = groups[id] ?? Row(id:id,title:alias.isEmpty ? item.name : alias)
            for (d,tokens) in item.days where d<=today {
                row.all += tokens
                if d>=since { row.recent += tokens }
                if d==on { row.selected += tokens }
            }
            for (name,n) in item.models { row.models[name,default:0] += n }
            groups[id]=row
        }
        return groups.values.sorted { $0.all == $1.all ? $0.id<$1.id : $0.all>$1.all }
    }
}

struct APIPrice: Codable {
    var input = "", cache = "", output = ""
    func cost(_ counts: [Int64]) -> (Double, Int64) {
        guard counts.count>=3 else { return (0,0) }
        var price = 0.0, covered:Int64 = 0
        for (text,n) in zip([input,cache,output],counts) {
            if let rate = Double(text), rate.isFinite, rate>=0, rate<=1_000_000, n>0 {
                price += rate*Double(n)/1_000_000
                covered += n
            }
        }
        return (price,covered)
    }
    static var file: URL { Snapshot.base.appendingPathComponent("model-prices.json") }
    static func read() -> [String:Self] {
        guard let data = try? Data(contentsOf:file) else { return [:] }
        return (try? JSONDecoder().decode([String:Self].self,from:data)) ?? [:]
    }
}

struct AtlasLab: View {
    let snapshot: Snapshot, day: Date
    @State private var tab = LabPage.day
    @State private var ledger: AtlasIndex?
    @State private var full: Snapshot?
    @State private var rules = ProjectRules.read()
    @State private var editing = false
    @State private var prices = APIPrice.read()
    @State private var warning = ""
    @State private var sort = 0
    private var key: String { Calendar8.key(day) }
    private var today: Date { Date(timeIntervalSince1970:snapshot.updated) }
    private var amount: Int64 { snapshot.total(day) }

    private func save<T:Encodable>(_ value:T, to file:URL) {
        do {
            try JSONEncoder().encode(value).write(to:file,options:.atomic)
            warning = ""
        } catch { warning = "设置保存失败，请检查统计目录的写入权限。" }
    }

    var body: some View {
        VStack(alignment:.leading,spacing:13) {
            HStack {
                Image(systemName:"waveform.path.ecg").foregroundStyle(.mint)
                Text("用量洞察").font(.title3.bold())
                Spacer()
                Text(key + "   /   UTC+8").font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            Picker("分析维度",selection:$tab) {
                ForEach(LabPage.allCases) { page in Text(page.rawValue).tag(page) }
            }.pickerStyle(.segmented).labelsHidden()
            if !warning.isEmpty { Text(warning).foregroundStyle(.orange) }
            ScrollView {
                VStack(alignment:.leading,spacing:12) {
                    if snapshot.projectedScope && [.projects,.clock,.value,.health].contains(tab) {
                        note("当前为跨设备视图。请切换到本机查看详细归因。")
                    } else {
                        switch tab {
                        case .day: daily
                        case .projects: projects
                        case .clock:
                            ActivityMap(grid:ActivityGrid(ledger?.hours ?? [:]),all:snapshot.lifetime)
                            note("按历史累计 Token 着色。手指拖动或悬停查看每小时的用量。没有时间戳的导入账单不参与分配。")
                        case .quota: forecast
                        case .value: estimate
                        case .health: health
                        }
                    }
                }.frame(maxWidth:.infinity,alignment:.leading).padding(.trailing,5)
            }
        }.padding(18).frame(width:486,height:424)
        .background(Color.primary.opacity(0.025))
        .task(id:snapshot.updated) {
            let s=snapshot
            let details = await Task.detached(priority:.userInitiated) {
                (s.detailSnapshot,s.projectedScope ? nil : AtlasIndex.read(for:s.updated))
            }.value
            if !Task.isCancelled { full=details.0; ledger=details.1 }
        }
        .onChange(of:rules.aliases) { _,_ in save(rules,to:ProjectRules.file) }
        .onChange(of:rules.hidden) { _,_ in save(rules,to:ProjectRules.file) }
    }

    private func note(_ text:String) -> some View {
        Text(text).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
    }
    private func pair(_ name:String, _ value:String, tint:Color = .primary) -> some View {
        HStack(alignment:.firstTextBaseline) {
            Text(name).lineLimit(1).truncationMode(.middle)
            Spacer(minLength:6)
            Text(value).fontWeight(.medium).monospacedDigit().foregroundStyle(tint)
        }
    }
    private var daily: some View {
        let history = (1...14).compactMap { i -> Int64? in
            let d = Calendar8.day(day,-i)
            return snapshot.unmeteredCodexTime(on:d) == nil ? snapshot.total(d) : nil
        }
        let base = UsageBaseline(current:amount,previous:history)
        let rows = UsageSession.top(full?.sessionRanks?[key],provider:nil)
        let cache = snapshot.tokenMix(day:day,provider:nil).counts[1]
        return VStack(alignment:.leading,spacing:10) {
            HStack(alignment:.firstTextBaseline) {
                Text(compact(amount)).font(.system(size:29,weight:.semibold,design:.rounded))
                Text("Token").foregroundStyle(.secondary)
                Spacer()
                if let base {
                    Text(String(format:"%.1f ×",base.multiple)).font(.title2.bold())
                        .foregroundStyle(base.multiple>=2 ? Color.orange : Color.mint)
                }
            }
            if let base {
                note((key==Calendar8.key(today) ? "今日截至当前，" : "") + "对比此前 14 天中 \(base.samples) 个有记录日的中位数 \(compact(Int64(base.median)))。不含已知缺失本机计量的日期。")
            } else { note("最近 14 天内至少需要 7 个有效用量日才能比较。") }
            if let p = snapshot.sources(on:day).first {
                let n = snapshot.amount(p,on:day)
                pair("主要来源 · "+p.name,compact(n)+"  ·  "+percent(n,amount),tint:p.tint)
            }
            if let n=snapshot.workDays?[key], n>0 { pair("其中本机 Work · 已含在 Codex",compact(n),tint:.mint) }
            pair("缓存读取占全部",percent(cache,amount))
            let mix = snapshot.tokenMix(day:day,provider:nil).counts
            note("同一上下文被反复使用会多次计入缓存。仅看非缓存输入与输出，这一天为 "+compact(mix[0]+mix[2])+" Token。")
            if mix[3]>0 { note("另有 "+compact(mix[3])+" Token 缺少输入输出明细，分项视图不计。") }
            if snapshot.unmeteredWorkTime(on:day) != nil { note("另有云端 Work 会话活动，没有可核实的云端明细，未追加估算。") }
            if !rows.isEmpty {
                Divider()
                Text("消耗最高的会话").font(.headline)
                ForEach(rows,id:\.identity) { row in
                    DisclosureGroup {
                        Text(row.title ?? "未命名会话").textSelection(.enabled)
                        note(row.source+" · "+row.tokens.formatted()+" Token")
                    } label: { pair(row.title ?? row.source,compact(row.tokens)+"  ·  "+percent(row.tokens,amount)) }
                }
            }
        }
    }

    @ViewBuilder private var projects: some View {
        if let data = ledger?.projects, !data.isEmpty {
            let rows = rules.rows(data,today:Calendar8.key(today),since:Calendar8.key(Calendar8.day(today,-6)),on:key)
            let weekTotal = (0..<7).reduce(Int64(0)) { $0+snapshot.total(Calendar8.day(today,-$1)) }
            let ordered = sort == 0 ? rows : rows.sorted { sort==1 ? $0.recent>$1.recent : $0.selected>$1.selected }
            let covered = data.values.reduce(Int64(0)) { $0+$1.days.values.reduce(0,+) }
            HStack {
                Picker("排序",selection:$sort) {
                    Text("累计").tag(0); Text("近 7 天").tag(1); Text("所选日").tag(2)
                }.labelsHidden().pickerStyle(.segmented)
                Button(editing ? "完成" : "分组与隐藏") { editing.toggle() }
            }
            if editing {
                note("同名别名自动合并。取消勾选即可隐藏，隐藏不会减少总量。仅保存在这台 Mac。")
                LazyVStack(spacing:9) {
                    ForEach(data.keys.sorted(),id:\.self) { id in
                        HStack {
                            Toggle("",isOn:Binding(get:{ !rules.hidden.contains(id) },set:{ value in
                                if value { rules.hidden.remove(id) } else { rules.hidden.insert(id) }
                            })).labelsHidden()
                            Text((data[id]?.name ?? "")+" · "+id.prefix(4)).lineLimit(1).truncationMode(.middle).frame(width:180,alignment:.leading)
                            TextField("项目别名",text:Binding(get:{ rules.aliases[id] ?? "" },set:{rules.aliases[id]=String($0.prefix(60))}))
                        }
                    }
                }
            } else {
                note("已归类 "+percent(covered,snapshot.lifetime)+"　·　未分类 "+compact(max(0,snapshot.lifetime-covered))+" Token")
                LazyVStack(alignment:.leading,spacing:12) {
                    ForEach(ordered) { row in
                        let n = sort == 0 ? row.all : sort == 1 ? row.recent : row.selected
                        if n>0 {
                            let names = row.models.sorted { $0.value>$1.value }.prefix(3).map { $0.key=="unknown" ? "未标注" : $0.key }
                            VStack(alignment:.leading,spacing:4) {
                                pair(row.title,compact(n))
                                ProgressView(value:Double(n),total:Double(max(n,sort==2 ? amount : sort==1 ? weekTotal : snapshot.lifetime))).tint(.mint)
                                note("历史模型  "+names.joined(separator:" · "))
                            }
                        }
                    }
                }
            }
        } else { note("尚无可以归类的工作目录。未识别的记录保留在总数中。") }
    }


    @ViewBuilder private var forecast: some View {
        let items = (full?.balances ?? []).filter { $0.unit=="%" }
        note("仅使用本机读数，按账号和重置周期分别计算。最近 6 小时内至少需要 3 个连续样本，跨度至少 30 分钟。")
        if items.isEmpty { note("暂无可用于预测的百分比额度。") }
        if snapshot.projectedScope { note("即使选择了其他设备，这里也只显示本机额度。") }
        ForEach(items,id:\.id) { item in
            let tracks = full?.quotaTracks?[item.id] ?? []
            Text(item.displayTitle).font(.headline)
            let options = tracks.filter { $0.slot>0 && ($0.label == item.primaryWindow || item.primaryWindow==nil) }
            let ready = options.filter { QuotaOutlook($0,now:Date())?.atRisk == false }
            if Set(options.map(\.slot)).count>1, let best=ready.max(by:{ ($0.points.last?.value ?? 0)<($1.points.last?.value ?? 0) }) {
                note("同一周期内，账号 \(best.slot) 预计可撑到重置，剩余比例较高。")
            }
            if tracks.isEmpty { note("正在积累样本") }
            ForEach(tracks) { track in
                let prefix = track.slot>0 ? "账号 \(track.slot) · " : ""
                let prediction = QuotaOutlook(track,now:Date())
                pair(prefix+track.label,prediction?.caption ?? "暂无可靠预测",
                     tint: prediction == nil ? .secondary : prediction?.atRisk == true ? .orange : .mint)
                if let last=track.points.last, let reset=last.reset {
                    note(String(format:"剩余 %.1f%%",last.value)+"  ·  "+Calendar8.formatter("MM-dd HH:mm").string(from:Date(timeIntervalSince1970:reset))+" 重置")
                }
            }
            Divider()
        }
    }

    private var modelParts: [String:[Int64]] {
        var result = [String:[Int64]]()
        for day in ledger?.models.values ?? [:].values {
            for (source,rows) in day {
                for (model,counts) in rows where counts.count>=3 && model != "unknown" {
                    for i in 0..<3 { result[source+" · "+model,default:[0,0,0]][i]+=counts[i] }
                }
            }
        }
        return result
    }
    private func field(_ key:String, _ path:WritableKeyPath<APIPrice,String>) -> some View {
        TextField("未设置",text:Binding(get:{ prices[key]?[keyPath:path] ?? "" },set:{ value in
            prices[key,default:APIPrice()][keyPath:path]=String(value.prefix(15))
            save(prices,to:APIPrice.file)
        })).frame(maxWidth:.infinity)
    }
    @ViewBuilder private var estimate: some View {
        let parts = modelParts
        let subtotal = parts.map { (prices[$0.key] ?? APIPrice()).cost($0.value) }
        let usd = subtotal.reduce(0.0) { $0+$1.0 }
        let tokens = subtotal.reduce(Int64(0)) { $0+$1.1 }
        pair("历史 API 等值估算",tokens==0 ? "待填写单价" : String(format:"US$ %.2f",usd),tint:.mint)
        note("按所填美元单价 / 百万 Token 估算，覆盖 "+percent(tokens,snapshot.lifetime)+"。空白单价及未拆分记录不计入。未考虑阶梯价、折扣和订阅费。")
        if parts.isEmpty { note("尚无可分模型估算的输入、缓存和输出记录。") }
        ForEach(parts.keys.sorted(by:{(parts[$0]?.reduce(0,+) ?? 0) > (parts[$1]?.reduce(0,+) ?? 0)}),id:\.self) { name in
            VStack(alignment:.leading,spacing:5) {
                pair(name,compact(parts[name]?.reduce(0,+) ?? 0))
                HStack {
                    VStack { note("普通输入"); field(name,\.input) }
                    VStack { note("缓存读取"); field(name,\.cache) }
                    VStack { note("输出"); field(name,\.output) }
                }
            }
        }
    }
    @ViewBuilder private var health: some View {
        let work = snapshot.workDays?.values.reduce(0,+) ?? 0
        pair("本机 Work · 已含在 Codex 里",compact(work)+" Token",tint:.mint)
        note("最近采集 "+Calendar8.formatter("MM-dd HH:mm").string(from:today)
             + "  ·  有云端更新的日期 \(snapshot.workActivityWithoutTokens?.count ?? 0) 天，无法据此推算漏计数量。")
        if snapshot.remaining>0 { note("还有 \(snapshot.remaining) 份记录待处理") }
        ForEach(Array(Set(snapshot.coverageIssues+snapshot.relevantAdapterIssues)).sorted(),id:\.self) { issue in
            Text(issue).font(.caption).foregroundStyle(.orange)
        }
        ForEach(snapshot.detectedSources,id:\.self) { provider in
            let id=provider.rawValue
            let source=snapshot.sourceDiscovery?[id]
            let hasUsage=snapshot.lifetimeSources.contains(provider)
            let mark=hasUsage ? "已采集" : source?.hasBalance==true ? "仅额度" : "仅检测到"
            let stamp=snapshot.meterTimes?[id].map { Calendar8.formatter("yyyy-MM-dd HH:mm").string(from:Date(timeIntervalSince1970:$0)) }
            let imports=snapshot.importMarks?[id]?.count ?? 0
            Divider()
            pair(provider.name,mark,tint:hasUsage ? .mint : .orange)
            note("已定位 \(source?.paths.count ?? 0) 个位置  ·  最近"+(stamp == nil ? "活动 " : "计量 ")+(stamp ?? snapshot.lastActivityDays?[id] ?? "未知"))
            if imports>0 { note("\(imports) 天使用导入账单。相同账单按日去重，部分重叠的导出仍有风险。") }
            if provider == .codex, let n=snapshot.codexUnmeteredActivity?.count, n>0 {
                note("有 \(n) 天发现本机调用缺少 Token 明细。")
            }
            if let paths = source?.paths, !paths.isEmpty {
                DisclosureGroup("查看本机数据位置") {
                    ForEach(paths,id:\.self) { Text($0).textSelection(.enabled).font(.caption.monospaced()) }
                }.font(.caption)
            }
        }
    }
}


extension AtlasIndex {
    // Only amounts are eligible for the private phone archive and public report.
    // Directory names, aliases, model rates, source paths and project IDs stay local.
    func highlights() -> [String:AtlasHighlights] {
        let rules = ProjectRules.read(), prices = APIPrice.read()
        func periods(_ day:String) -> [String] { ["all", String(day.prefix(4)),String(day.prefix(7))] }
        var output = [String:AtlasHighlights]()
        var groups = [String:[String:Int64]]()
        for (id,project) in projects where !rules.hidden.contains(id) {
            let alias = rules.aliases[id]?.trimmingCharacters(in:.whitespacesAndNewlines) ?? ""
            let group = alias.isEmpty ? id : "alias/"+alias
            for (day,n) in project.days {
                for period in periods(day) { groups[period,default:[:]][group,default:0]+=n }
            }
        }
        for (period,amounts) in groups { output[period,default:AtlasHighlights()].leadProject = amounts.values.max() ?? 0 }
        for (day,values) in hours where values.count==24 {
            for period in periods(day) {
                output[period,default:AtlasHighlights()].timed += values.reduce(0,+)
                output[period,default:AtlasHighlights()].late += values.prefix(6).reduce(0,+)
            }
        }
        for (day,rows) in models where !prices.isEmpty {
            for (provider,byModel) in rows {
                for (model,values) in byModel {
                    guard let price = prices[provider+" · "+model] else { continue }
                    let (usd,covered) = price.cost(values)
                    for period in periods(day) {
                        output[period,default:AtlasHighlights()].priced += covered
                        output[period,default:AtlasHighlights()].usd += usd
                    }
                }
            }
        }
        return output
    }
}
