import AppKit
import WebKit
import Foundation

// Uses non-persistent WebKit and the self-contained mock page only.
@MainActor final class WebCheck: NSObject, WKNavigationDelegate {
    private var page: WKWebView?
    private var sizeIndex=0
    private let sizes=[(375,812),(466,678),(669,951),(951,669),(1100,850)]
    func run() throws {
        let (w,h)=sizes[sizeIndex]
        let config=WKWebViewConfiguration()
        config.websiteDataStore=WKWebsiteDataStore.nonPersistent()
        let view=WKWebView(frame:NSRect(x:0,y:0,width:w,height:h),configuration:config)
        page=view
        view.navigationDelegate=self
        let html=try String(contentsOf:URL(fileURLWithPath:"build/Herdr.html"),encoding:.utf8)
        view.loadHTMLString(html,baseURL:nil)
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let probe=#"""
        (()=>{
            const get=id=>document.getElementById(id), fail=[];
            const test=(flag,note)=>{if(!flag)fail.push(note)};
            const overflow=()=>document.documentElement.scrollWidth>innerWidth+1;
            test(!overflow(),"horizontal overflow");
            test(get("rank").querySelectorAll(".row").length===8,"ranking");
            test(get("exact").textContent==="39,828,898 Token","quantity");
            if(innerWidth===951||innerWidth===669)
                test(get("rank").lastElementChild.getBoundingClientRect().bottom<=innerHeight,"last seat");
            document.querySelectorAll(".row")[0].click();
            test(get("detail").open && get("dialog-title").textContent.includes("P1"),"pane details");
            get("dismiss").click();
            get("space").value="工程工作室";
            get("space").dispatchEvent(new Event("change"));
            test(get("rank").querySelectorAll(".row").length===3 && !overflow(),"workspace");
            get("case").value="handoff";get("case").dispatchEvent(new Event("change"));
            test(get("pct").textContent==="40.0%" && !overflow(),"handoff");
            get("audit").click();test(document.querySelectorAll(".breakdown").length===6,"audit");
            return [innerWidth,innerHeight,fail.join(",")].join("|")
        })()
        """#
        webView.evaluateJavaScript(probe) { [self] value, err in
            guard let result=value as? String,err==nil else {
                print("WebKit JS error",err?.localizedDescription ?? "unknown");exit(1)
            }
            let (w,h)=sizes[sizeIndex]
            print("WebKit",result)
            guard result=="\(w)|\(h)|" else {exit(2)}
            sizeIndex+=1
            if sizeIndex>=sizes.count { print("PASS 5 offline WebKit sizes");exit(0) }
            do {try run()} catch {print(error);exit(1)}
        }
    }
}

@main struct RunWebKit {
    @MainActor static func main() throws {
        NSApplication.shared.setActivationPolicy(.prohibited)
        let test=WebCheck()
        try test.run()
        withExtendedLifetime(test) {
            RunLoop.current.run(until:Date(timeIntervalSinceNow:35))
        }
        print("WebKit time limit reached")
        exit(3)
    }
}
