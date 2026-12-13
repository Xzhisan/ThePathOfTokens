import Foundation

// In-memory prototype. No persistence, app group, TPT model, or cloud access.
enum HerdrTool: String, Codable, Hashable, CaseIterable {
    case codex, anti, claude
    var title: String {
        switch self {
        case .codex: return "Codex"
        case .anti: return "Antigravity"
        case .claude: return "Claude Code"
        }
    }
}

struct HerdrSeat: Hashable {
    let space: String
    let pane: String
}

struct HerdrRow: Identifiable {
    let id: HerdrSeat
    var usage: [HerdrTool: Int64] = [:]
    var tokens: Int64 { usage.values.reduce(0,+) }
}

struct HerdrSummary {
    var total: Int64 = 0
    var dayCount = 0
    var ranking: [HerdrRow] = []
    var linked: Int64 { ranking.reduce(0) { $0 + $1.tokens } }
    var ratio: Double? { total > 0 ? Double(linked)/Double(total) : nil }
}

struct HerdrProjection: Decodable {
    struct Entry: Decodable {
        let space: String
        let pane: String
        let tool: HerdrTool
        let tokens: Int64
        var seat: HerdrSeat { .init(space:space,pane:pane) }
    }
    struct Day: Decodable {
        let day: String
        let total: Int64
        let linked: [Entry]
    }
    let schema: Int
    let zone: String
    let days: [Day]
    enum Invalid: Error { case generation, day, units, pairing, period }
    private enum CodingKeys: String, CodingKey { case schema,zone,days }
    private static var clock: Calendar {
        var c = Calendar(identifier:.gregorian)
        c.timeZone = TimeZone(secondsFromGMT:28800)!
        return c
    }
    private static func date(_ raw: String) -> Date? {
        guard raw.utf8.count==10, raw.utf8.allSatisfy({ $0==45 || (48...57).contains($0) }) else {return nil}
        let parts=raw.split(separator:"-",omittingEmptySubsequences:false)
        guard parts.map(\.count)==[4,2,2],let y=Int(parts[0]),let m=Int(parts[1]),let d=Int(parts[2]),
              (2000...2099).contains(y), let result=clock.date(from:DateComponents(year:y,month:m,day:d))
        else {return nil}
        let p=clock.dateComponents([.year,.month,.day],from:result)
        return p.year==y && p.month==m && p.day==d ? result:nil
    }
    init(from decoder: Decoder) throws {
        let data=try decoder.container(keyedBy:CodingKeys.self)
        schema=try data.decode(Int.self,forKey:.schema)
        zone=try data.decode(String.self,forKey:.zone)
        guard schema==1, zone=="UTC+8" else {throw Invalid.generation}
        days=try data.decode([Day].self,forKey:.days)
        var seen=Set<String>()
        var budget: Int64 = 9_007_199_254_740_991
        for item in days {
            guard Self.date(item.day) != nil, seen.insert(item.day).inserted else { throw Invalid.day }
            guard item.total>=0, item.total<=budget else {throw Invalid.units}
            budget-=item.total
            var available=item.total
            var sources=[HerdrSeat:Set<HerdrTool>]()
            for entry in item.linked {
                guard entry.tokens>0,entry.tokens<=available else {throw Invalid.units}
                available-=entry.tokens
                guard entry.space.range(of:"^[\\u3400-\\u9fffA-Za-z0-9 ·_-]{1,32}\\z",options:.regularExpression) != nil,
                      entry.space.trimmingCharacters(in:.whitespaces)==entry.space,
                      entry.pane.range(of:"^P[1-9][0-9]{0,4}\\z",options:.regularExpression) != nil,
                      sources[entry.seat,default:[]].insert(entry.tool).inserted else {throw Invalid.pairing}
            }
        }
    }
    var aliases: [String] { Set(days.flatMap { $0.linked.map(\.space) }).sorted() }
    func summary(through end: String, span: Int, space: String?=nil) throws -> HerdrSummary {
        guard [1,7,30].contains(span),let to=Self.date(end),
              let from=Self.clock.date(byAdding:.day,value:1-span,to:to) else {throw Invalid.period}
        var result=HerdrSummary()
        var amounts=[HerdrSeat:HerdrRow]()
        for day in days {
            guard let d=Self.date(day.day),from<=d,d<=to else {continue}
            result.total+=day.total
            result.dayCount+=1
            for e in day.linked where space==nil || e.space==space {
                amounts[e.seat,default:HerdrRow(id:e.seat)].usage[e.tool,default:0]+=e.tokens
            }
        }
        result.ranking=amounts.values.sorted {
            if $0.tokens != $1.tokens {return $0.tokens>$1.tokens}
            if $0.id.space != $1.id.space {return $0.id.space<$1.id.space}
            return $0.id.pane.compare($1.id.pane,options:.numeric) == .orderedAscending
        }
        return result
    }
}

struct HerdrSamples: Decodable {
    let anchor: String
    let cases: [String:HerdrProjection]
}
