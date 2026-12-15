import Foundation

// Offline decoder and ranking checks. Only synthetic numeric data is used.
@main enum HerdrViewChecks {
    static func main() throws {
        let now = Calendar8.iso.date(from: "2026-12-14")!
        let disabled = try JSONDecoder().decode(HerdrReport.self, from: Data(#"{"enabled":false}"#.utf8))
        precondition(!disabled.enabled && disabled.ranking(days: 7, now: now).isEmpty)

        func row(_ day: String, _ n: Int64, slot: Int = 0, pane: Int = 2,
                 tool: HerdrReport.Tool = .codex) -> HerdrReport.Entry {
            .init(day: day, instance: slot, workspace: 3, pane: pane, tool: tool, tokens: n)
        }
        func report(_ rows: [HerdrReport.Entry]) -> HerdrReport {
            .init(enabled: true, phase: .ready, updated: Int64(now.timeIntervalSince1970 * 1000),
                  matched: 3, agents: 4, rows: rows)
        }
        let current = report([
            row("2026-12-14", 90), row("2026-12-14", 30, tool: .claude),
            row("2026-12-13", 80, slot: 1), row("2026-12-08", 50, pane: 10, tool: .cli),
            row("2026-12-07", 70), row("2026-11-15", 2), row("2026-11-14", 400), row("2026-12-15", 500)
        ])
        let today = current.ranking(days: 1, now: now)
        precondition(today.count == 1 && today[0].meters == [.codex: 90, .claude: 30])
        let week = current.ranking(days: 7, now: now)
        precondition(week.map(\.tokens) == [120, 80, 50])
        precondition(week[0].id != week[1].id && week[1].id.instance == 1 && week[2].id.pane == 10)
        precondition(current.ranking(days: 30, now: now).map(\.tokens) == [192, 80, 50])
        precondition(current.ranking(days: 2, now: now).isEmpty)
        precondition(current.message(at: now.addingTimeInterval(121)) != current.message(at: now))

        for invalid in [row("2026-12-14", -1), row("2026-12-14", 0), row("2026-12-14", .max),
                        row("2026-12-14", 1, pane: 0), row("2026-12-14", 1, slot: -1)] {
            precondition(report([invalid]).ranking(days: 1, now: now).isEmpty)
        }
        let unsafeSum = report([row("2026-12-14", 9_007_199_254_740_991), row("2026-12-14", 1)])
        precondition(unsafeSum.ranking(days: 1, now: now).isEmpty)
        print("Herdr disabled state, dates, distinct seats, grouping, stale data and bounds verified.")
    }
}
