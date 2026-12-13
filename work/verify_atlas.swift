import Foundation

@main enum AtlasChecks {
    static func main() throws {
        let key="2026-12-08"
        let date=Calendar8.iso.date(from:key)!
        let t=date.timeIntervalSince1970
        let s=Snapshot(updated:t,reportAt:nil,remaining:0,issues:[],codexAvailable:true,antiLive:false,antiAvailable:false,
                   leaderboardRank:nil,leaderboardDay:nil,balances:nil,extraDays:nil,
                   models:[key:[["gpt-6":100],[:]]],days:[key:[100,0]],
                   tokenParts:[key:["codex":[20,70,10]]],importMarks:["codex":[key:String(repeating:"a",count:32)]])
        let index=AtlasIndex(updated:t,hours:[key:[100]+Array(repeating:0,count:23)],
                  projects:["a":.init(name:"one",days:[key:35],models:[:]),"b":.init(name:"two",days:[key:65],models:[:])],
                  models:[key:["codex":["gpt-6":[20,70,10,3]]]])
        for (lens,n) in zip(AtlasMetric.allCases,[100,30,10,70,3]) {
            let view=s.applying(lens,relative:true,index:index)
            precondition(view.lifetime==n && view.shareData(on:date).sources[0].amount==n)
            precondition(view.chart(ending:date,weeks:52).bars.last!.total==n)
        }
        var copy=s
        let id=UUID()
        let other=DeviceUsageSnapshot(snapshot:s,accountID:1,deviceID:UUID(),label:"B",now:date)!
        func merged(_ a:Snapshot) -> Int64 {
            DeviceUsageSnapshot.project(.all,local:a,localID:id,accountID:1,devices:[other,other],now:date).lifetime
        }
        precondition(merged(copy)==100)
        copy.importMarks=nil
        precondition(merged(copy)==200)
        let grid=ActivityGrid(index.hours)
        precondition(grid.night==100 && grid.rows[1][0]==100)
        let recent=UsageBaseline(current:200,previous:[100,80,90,110,100,100,100])
        precondition(recent?.multiple==2)
        let points=(0...2).map { x in QuotaPoint(at:t-3600+Double(x)*1800,value:75-Double(x)*20,reset:t+7200) }
        var track=QuotaTrack(slot:1,label:"5h",points:points)
        precondition(QuotaOutlook(track,now:date)?.atRisk==true)
        track = QuotaTrack(slot:1,label:"5h",points:Array(points.suffix(2)))
        precondition(QuotaOutlook(track,now:date)==nil)
        let rules=ProjectRules(aliases:["a":"my project","b":"my project"])
        precondition(rules.rows(index.projects,today:key,since:key,on:key).first?.all==100)
        let priced=APIPrice(input:"1",cache:"",output:"2").cost([1_000_000,100,500_000])
        precondition(priced.0==2 && priced.1==1_500_000)
        let poster=PosterReport(snapshot:s,selectedDay:key)
        precondition(poster.period(.month)?.lifetime==100 && poster.period(.lastMonth)==nil)
        precondition(poster.period(.year)?.asOfDay==key && poster.period(.lastYear)==nil)
        precondition(UsageRarity.relative(99,reference:[1,2,3,4,5,6,7]) == .mythic)
        print("Verified five metrics, relative colors, aggregation, statements, activity, forecasts, projects, pricing and periods.")
    }
}
