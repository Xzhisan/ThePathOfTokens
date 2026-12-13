"""Optional offline verification using the installed app's unmodified *copy*.
Usage: python3 -B tests/bridge.py /path/to/App.app /path/to/herdr-api.json
No calls to the live agent, its sessions or the user's TPT databases.
"""
from pathlib import Path
from datetime import timedelta
import sys, tempfile, json, shutil, plistlib, os, subprocess, hashlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from sample import *
from herdr_lab import *

def fixture_check(api, sample):
    definitions=api['schemas']['success_response']['$defs']
    def validate(name,obj):
        spec=definitions[name]
        assert not (set(spec['required'])-set(obj)), name
        assert not (set(obj)-set(spec["properties"])), name
        for key,val in obj.items():
            rule=spec['properties'][key]
            if 'type' in rule:
                kind=rule["type"]
                table={str:"string",int:"integer",list:"array",dict:"object",bool:"boolean",type(None):"null"}
                assert table[type(val)] in (kind if isinstance(kind,list) else [kind]),(key,val)
            if key=="agent_status":assert val in definitions["AgentStatus"]["enum"]
            if key=="kind":assert val in definitions["AgentSessionRefKind"]["enum"]
    snap=sample["snapshot"]
    assert snap["protocol"]==api["protocol"]==22
    validate('SessionSnapshot',snap)
    for row in snap["workspaces"]:validate("WorkspaceInfo",row)
    for row in snap["tabs"]:validate("TabInfo",row)
    for row in snap["panes"]:
        validate("PaneInfo",row);validate("AgentSessionInfo",row['agent_session'])

def main(bundle,api):
    root=bundle.resolve()/"Contents"
    info=plistlib.loads((root/"Info.plist").read_bytes())
    version=(info.get("CFBundleShortVersionString"),str(info.get("CFBundleVersion")))
    if version not in {("1.17.1","51"),("1.17.3","53")}:
        raise ValueError("Use the verified v1.17.1 Mac release or the compatible 1.17.3 development build")
    print("Testing collector",version[0],version[1])
    with tempfile.TemporaryDirectory(prefix="offline-fixture-",dir=Path(__file__).resolve().parents[1]) as work:
        temp=Path(work)
        res=temp/"Resources";res.mkdir()
        for file in (root/"Resources").glob("*.py"):
            shutil.copyfile(file,res/file.name)
        scanner=temp/"MacOS/token-scan"
        scanner.parent.mkdir()
        shutil.copy2(root/"MacOS/token-scan",scanner)
        (temp/"Frameworks").mkdir()
        shutil.copy2(root/"Frameworks/libzstd.1.dylib",temp/"Frameworks/libzstd.1.dylib")
        home=temp/"house";home.mkdir()
        state=temp/"state"
        env=dict(HOME=str(home),TMPDIR=str(temp),PATH=str(temp/"empty-bin"),
                 PYTHONDONTWRITEBYTECODE="1",PYTHONPATH=str(temp),
                 SCANNER=str(scanner),VIOLATION=str(temp/"violation"))
        (temp/'sitecustomize.py').write_text('''
import os,sys
def audit(event,args):
    if event in ('socket.connect','socket.getaddrinfo','os.system','subprocess.Popen'):
        if event=='subprocess.Popen' and args[0]==os.environ["SCANNER"]:return
        open(os.environ["VIOLATION"],"a").write(event+"\\n")
        raise RuntimeError("Offline fixture only")
sys.addaudithook(audit)
''')
        # Do not rely on any directory guessed from the developer's system.
        def write(path,records):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(''.join(json.dumps(r)+'\n' for r in records))
        base=ANCHOR-timedelta(days=2)
        start=int(base.timestamp()*1000)
        def time(delta):return (base+timedelta(seconds=delta)).isoformat()
        def native(delta,total,increment):
            return dict(type="event_msg",timestamp=time(delta),payload=dict(type="token_count",
              info={"total_token_usage":{"total_tokens":total},"last_token_usage":{"total_tokens":increment}}))
        def rollout(num):return home/".codex/sessions"/("rollout-"+base.strftime("%Y-%m-%dT%H-00-00")+"-"+sid(num)+".jsonl")
        c=rollout(1)
        write(c,[dict(type="turn_context",payload=dict(model="fixture")),
                 native(1,10000,100),native(12,10200,200),native(12,10200,200),native(20,10500,300)])
        write(rollout(4),[native(25,65,65)])
        a=home/".gemini/antigravity-cli/brain"/sid(2)/"transcript.jsonl"
        write(a,[dict(type="PLANNER_RESPONSE",created_at=time(15),model="demo",
                     input_tokens=220,cache_read_tokens=10,output_tokens=70)])
        cl=home/".claude/projects/test"/(sid(3)+".jsonl")
        reply=dict(type="assistant",timestamp=time(24),sessionId=sid(3),requestId="message-replay",
              message=dict(id="reply",role="assistant",model="fixture",
              usage=dict(input_tokens=10,cache_read_input_tokens=20,output_tokens=10)))
        write(cl,[reply,reply])
        seen=[]
        for _ in range(2):
            subprocess.run([sys.executable,"-B",str(res/"collect.py"),"--state",str(state),"--local-only"],
                           cwd=home,env=env,check=True,timeout=30)
            assert not (temp/"violation").exists()
            raw=json.loads((state/"summary.json").read_bytes())
            assert not raw.get('issues') and not raw.get('adapterIssues') and raw['remaining']==0
            day=day_key(start)
            cx,ag=raw['days'][day]
            claude=sum(raw['extraDays']['claude'][day].values())
            seen.append(dict(codex=cx,anti=ag,claude=claude))
        assert seen[0]==seen[1]==dict(codex=665,anti=300,claude=40),seen
        print("PASS two isolated native scans, no network or live CLIs. Native total",sum(seen[0].values()))
        # Observe the native meter boundary in THIS process only, against synthetic data.
        os.environ['HOME']=str(home);sys.path.insert(0,str(res))
        import collect,atlas_insights,local_usage
        events=[]
        original=atlas_insights.meter
        def replay(key,origin,path):
            number=0
            def capture(row,instant,model,n,detail):
                nonlocal number
                number+=1
                events.append(Meter(f"{key}.{number}",origin,sid(key),int(instant.timestamp()*1000),n))
                original(row,instant,model,n,detail)
            with patch.object(atlas_insights,'meter',capture):
                if origin=='codex':collect.codex(path,0,{},scanner)
                else:collect.anti(path,0,{})
        replay(1,"codex",c);replay(4,"codex",rollout(4));replay(2,"cli",a)
        for line in cl.read_text().splitlines():
            item=json.loads(line)
            key,_,_,n=local_usage.claude_event(item)
            events.append(Meter(key.hex(),"claude",item["sessionId"],int(datetime.fromisoformat(item["timestamp"]).timestamp()*1000),n))
        panes=[pane(),pane(2,'cli',2),pane(3,'claude',3)]
        obs=[frame(start+5000,panes),frame(start+55000,panes)]
        fixture_check(api,obs[0])
        print("PASS Herdr protocol 22 fixture, field names, required fields, simple field types and status values")
        fingerprint=hashlib.sha256((state/'summary.json').read_bytes()).hexdigest()
        projection=project(obs,events+events,{day:seen[0]},NAMES)
        row=projection['days'][0]
        assert projection['invalid']==0
        assert row['total']==1005 and {r["pane"]:r["tokens"] for r in row["linked"]}=={'P1':500,'P2':300,'P3':40},row
        assert row['flags']=={'outside':1,'unmatched':1}
        assert fingerprint==hashlib.sha256((state/'summary.json').read_bytes()).hexdigest()
        print("PASS 1005 native = 840 linked (P1 500 + P2 300 + P3 40) + 165 other (100 prior + 65 unmatched)")
        print("PASS event replay x2, duplicate Claude rows, Codex carried history, immutable original summary")
if __name__=="__main__":
    main(Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_text()))
