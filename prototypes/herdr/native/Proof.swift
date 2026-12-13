import SwiftUI
import Foundation
import AppKit

@main
struct HerdrOfflineCheck {
    static func invalid(_ raw: String) {
        do {
            _=try JSONDecoder().decode(HerdrProjection.self,from:Data(raw.utf8))
            preconditionFailure("invalid payload accepted")
        } catch {}
    }
    @MainActor static func main() throws {
        let cwd=URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
        let data=try Data(contentsOf:cwd.appendingPathComponent("fixtures/demo.json"))
        let samples=try JSONDecoder().decode(HerdrSamples.self,from:data)
        let known: [String:[(Int64,Int64)]] = [
            "daily":[(7343268,4160268),(61089898,39828898),(258055365,169582365)],
            "handoff":Array(repeating:(300000,120000),count:3),
            "first":Array(repeating:(450000,0),count:3),
            "empty":Array(repeating:(0,0),count:3)]
        var checks=0
        for (key,sample) in samples.cases {
            for (index,span) in [1,7,30].enumerated() {
                let global=try sample.summary(through:samples.anchor,span:span)
                let expected=known[key]![index]
                precondition(global.total==expected.0 && global.linked==expected.1)
                var projected: Int64=0
                for space in sample.aliases {
                    let result=try sample.summary(through:samples.anchor,span:span,space:space)
                    precondition(result.total==global.total && result.linked<=global.linked)
                    precondition(result.ranking.allSatisfy{$0.id.space==space})
                    projected+=result.linked
                    checks+=1
                }
                precondition(projected==global.linked)
                precondition(global.ratio.map{0...1 ~= $0} ?? (global.total==0))
                checks+=1
            }
        }
        let row=#"{"day":"2026-12-14","total":10,"linked":[{"space":"Lab","pane":"P1","tool":"codex","tokens":3}]}"#
        let valid="{\"schema\":1,\"zone\":\"UTC+8\",\"days\":[\(row)]}"
        let original=try JSONDecoder().decode(HerdrProjection.self,from:Data(valid.utf8))
        let at=try original.summary(through:"2026-12-14",span:1)
        precondition(at.linked==3 && at.total==10)
        for pair in [("12-14","02-31"),("UTC+8","UTC+1"),("\"schema\":1","\"schema\":2"),("P1","P0"),
                     ("codex","unknown"),("Lab","/path"),("tokens\":3","tokens\":11"),("tokens\":3","tokens\":-1"),
                     ("total\":10","total\":9007199254740992"),(row,row+","+row)] {
            invalid(valid.replacingOccurrences(of:pair.0,with:pair.1))
        }
        precondition((try? original.summary(through:"2026-12-14",span:5))==nil)
        print("PASS native projection \(checks) cross-checks and 11 invalid input checks")
        let proofs=cwd.appendingPathComponent("proof")
        try FileManager.default.createDirectory(at:proofs,withIntermediateDirectories:true)
        for (name,width,cols) in [("daily",486,2),("handoff",486,2),("first",486,2),("empty",486,2),("daily",360,1),("daily",466,2)] {
            let body=HerdrCard(source:samples.cases[name]!,through:samples.anchor,waiting:name=="first",columns:cols)
                .frame(width:CGFloat(width)).fixedSize(horizontal:false,vertical:true)
                .environment(\.colorScheme,.dark).environment(\.locale,Locale(identifier:"zh_CN"))
            let renderer=ImageRenderer(content:body)
            renderer.scale=2
            guard let cg=renderer.cgImage else {fatalError("No rendered image")}
            let png=NSBitmapImageRep(cgImage:cg).representation(using:.png,properties:[:])!
            try png.write(to:proofs.appendingPathComponent("native-\(name)-\(width).png"))
            print("Mac SwiftUI",name,cg.width/2,cg.height/2)
            precondition(cg.width==width*2)
            if width==486 && cg.height>848 {print("FAIL height not within 424pt");exit(2)}
        }
    }
}
