import Foundation
import AppKit

@main enum AwardChecks {
    static func main() throws {
        let until = Calendar8.iso.date(from:"2025-03-15")!.timeIntervalSince1970
        func day(_ key: String, _ value: Int64, _ source: String = "codex", names: [String] = ["A"]) -> PhoneDay {
            PhoneDay(day: key, level: 0, sources: [
                PhoneSource(provider: source, name: source, tokens: value, models: names.map { PhoneModel(name: $0, tokens: 1) })
            ])
        }
        func book(_ data: [PhoneDay]) -> AwardBook { AwardBook(days: data, updated: until, complete: true) }
        func series(_ key: String, _ count: Int) -> [PhoneDay] {
            let date = Calendar8.iso.date(from:key)!
            return (0..<count).map { day(Calendar8.key(Calendar8.day(date,$0)), 1_000_000_000) }
        }
        for radiant in [false, true] {
            let color = GoldDay.tileRGB(radiant: radiant)
            precondition(color >> 16 == 255 && color & 255 == 0)
            precondition((color >> 8) & 255 == (radiant ? 230 : 215))
        }
        precondition(UsageRarity.mythic.opacity == 0.70)
        let empty = book([])
        precondition(empty.earned.isEmpty && empty.medals.count == 20 && Set(empty.medals.map(\.id)).count == 20)
        for medal in Medal.catalog {
            precondition(NSImage(systemSymbolName:medal.symbol, accessibilityDescription:nil) != nil, "Missing symbol " + medal.symbol)
        }
        let key = "2024-03-31", exact = day(key,2_000_000_000), plus = day(key,2_000_000_001)
        let gold = day(key,1_500_000_000), almost = day(key,1_999_999_999)
        precondition(!day(key,1_499_999_999).isGold && gold.isGold && !gold.radiant)
        precondition(almost.isGold && !almost.radiant && exact.radiant && plus.radiant)
        precondition(book([gold,gold]).dates["radiant"] == nil && book([gold]).dates["gold"] == key)
        precondition(book([exact,plus]).dates["radiant"] == key)
        precondition(book([exact,plus,day("2024-02-30",3_000_000_000),day("2025-03-16",3_000_000_000)]).active == 1)
        let leap = series("2024-02-01",29)
        precondition(book(Array(leap.dropLast())).dates["month"] == nil)
        precondition(book(leap.reversed()).dates["month"] == "2024-02-29")
        precondition(book(series("2024-01-15",30)).dates["month"] == nil)
        let gap = series("2024-12-28",5)+[day("2025-01-02",0)]+series("2025-01-03",5)
        precondition(book(gap).bestStreak == 5 && book(gap).dates["week"] == nil)
        let data = series("2024-12-28",10)
        let first = book(data)
        precondition(first.dates["week"] == "2025-01-03" && first.dates["peakX"] == "2025-01-06")
        precondition(first.dates["total100"] == "2025-01-06")
        precondition(book(data + data).dates == first.dates && book(data + data).active == 10)
        let unknowns = day(key,100,names:["a","A","未标注","unknown","B","C","D","Codex Auto Review"])
        precondition(book([unknowns]).dates["daily5"] == nil)
        var all = series("2024-01-01",180)
        for i in 0..<10 {
            let s = day(all[i].day,1_000_000_001,"anti",names:(0..<5).map { "M-\(i)-\($0)" })
            all[i] = PhoneDay(day: s.day, level: 1, sources: s.sources + all[i].sources)
        }
        all.append(day("2024-09-09",50,"cursor"))
        precondition(book(all).earned.count == 20 && book(all).dates["streak180"] == "2024-06-28")
        let native = Snapshot(updated:until,reportAt:nil,remaining:0,issues:[],codexAvailable:true,
            antiLive:true,antiAvailable:true,leaderboardRank:nil,leaderboardDay:nil,balances:nil,
            extraDays:["cursor":[key:["name":1]]],models:nil,days:[key:[1_500_000_000,500_000_000]],
            workDays:[key:1_500_000_000])
        precondition(AwardBook(local:native).peak == GoldDay.radiant + 1)
        let chart = native.chart(ending: Calendar8.iso.date(from:key)!, weeks:52)
        precondition(chart.goldIndices == [chart.todayIndex])
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at:url,withIntermediateDirectories:true)
        defer { try? FileManager.default.removeItem(at:url) }
        try AwardBook.refresh(native,in:url)
        let file = url.appendingPathComponent("achievements-v1.json")
        let original = try Data(contentsOf:file)
        try AwardBook.refresh(native,in:url)
        try AwardBook.refresh(native.applying(.output,relative:false,index:nil), in:url)
        let retained = try Data(contentsOf:file)
        precondition(original == retained)
        print("PASS • 20 awards, all symbols, both gold thresholds, month boundaries, leap year, day gaps, duplicate dates, Work, extra sources, scope isolation, replay")
    }
}
