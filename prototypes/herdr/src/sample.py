"""Deterministic, synthetic Herdr fixtures. No external inputs or agent launches."""
from datetime import datetime,timedelta
import json
from pathlib import Path
import random
from uuid import UUID
from herdr_lab import Meter, TZ, day_key, project, display_payload, ORIGINS

AGENTS={"codex":"codex","cli":"antigravity","claude":"claude"}
NAMES={"w1":"创意工作室","w2":"工程工作室"}
ANCHOR=datetime(2026,12,14,13,0,tzinfo=TZ)
T=int(ANCHOR.timestamp()*1000)

def sid(k):
    return str(UUID(int=k+10000,version=4))

def pane(n=1, origin="codex", session=1, workspace="w1", terminal=None):
    agent=AGENTS.get(origin,origin)
    return dict(pane_id=f"p{n}",terminal_id=terminal or f"term-{n}",workspace_id=workspace,
                tab_id='t'+workspace[1:],focused=False,agent_status="working",revision=1,
                agent=agent,agent_session=dict(kind="id",agent=agent,value=sid(session),source="hook"))

def frame(t, rows, run="local-1"):
    workspaces=[]; tabs=[]
    for number,w in enumerate(sorted({seat["workspace_id"] for seat in rows}),1):
        count=sum(seat['workspace_id']==w for seat in rows)
        ws=dict(workspace_id=w,number=number,label="Lab "+str(number),focused=number==1,
                pane_count=count,agent_status="working")
        workspaces.append(dict(ws,tab_count=1,active_tab_id="t"+w[1:]))
        tabs.append(dict(ws,tab_id="t"+w[1:]))
    return dict(run=run,at=t,snapshot=dict(protocol=22,version="0.9.5",workspaces=workspaces,
               tabs=tabs,panes=rows,layouts=[],agents=[]))

def normal():
    rng=random.Random(738)
    totals={}; meters=[]; obs=[]
    for i in range(30):
        date=ANCHOR-timedelta(days=29-i)
        when=int(date.timestamp()*1000)
        # Only the 60-second observation pair brackets measured sample events.
        # Labels and magnitudes are deliberately fictional.
        volumes=[148,114,91,41,26,76,39,21]
        origins=["codex","cli","claude","codex" if i%3 else "cli","codex",
                 "cli","claude" if i%4 else "codex","codex"]
        factor=[84,70,115,134,92,56,110,99,100,131,63,43,116,124,81,79,112,
                134,160,98,65,118,127,83,125,102,157,69,117,84][i]
        sums={"codex":rng.randrange(1010,1710)*1000,"anti":rng.randrange(520,1120)*1000,
              "claude":rng.randrange(90,720)*1000,"cursor":rng.randrange(324,520)*1000}
        panes=[]
        for n,(v,origin) in enumerate(zip(volumes,origins),1):
            workspace="w1" if n<6 else "w2"
            session=i*10+n
            panes.append(pane(n,origin,session,workspace))
            amount=v*factor*rng.randrange(65,138)
            if i%6==0 and n in (4,8):
                continue
            sums[ORIGINS[origin]]+=amount
            meters.append(Meter(f"m{i}-{n}",origin,sid(session),when+1000*n,amount))
        obs.extend([frame(when,panes),frame(when+60000,panes)])
        totals[day_key(when)]=sums
    return project(obs,meters,totals,NAMES)

def tricky():
    # 10,000 historical + 20,000 P1 + 30,000 overlapping + 40,000 P2
    # + 50,000 gap + 60,000 P3 + 90,000 from unrelated tools.
    # P1's delivery is repeated. Both native and Herdr totals count it only once.
    a=pane(1); b=pane(2,session=1); c=pane(3,'claude',3)
    snapshots=[(0,[a,c]),(60,[a,c]),(120,[a,b,c]),(180,[b,c]),
               (240,[b,c]),(600,[b,c])]
    stream=[frame(T+delta*1000,rows) for delta,rows in snapshots]
    meter=[Meter("h"+str(i),"codex",sid(1),T+sec*1000,v*10000)
           for i,(sec,v) in enumerate([(-30,1),(30,2),(90,3),(210,4),(270,5)])]
    meter.extend([meter[1],Meter("other","claude",sid(3),T+160000,60000)])
    return project(stream,meter,{day_key(T):{"codex":150000,"claude":60000,"cursor":90000}},NAMES)

def first():
    return project([frame(T,[pane()])],[Meter("old","codex",sid(1),T-1000,450000)],
                   {day_key(T):{"codex":450000}},NAMES)

def make():
    return {"anchor":day_key(T),"cases":{k:display_payload(v) for k,v in [
        ("daily",normal()),("handoff",tricky()),("first",first()),
        ("empty",project([],[],{},NAMES))]}}

if __name__=="__main__":
    obj=make()
    dest=Path(__file__).resolve().parents[1]/"fixtures"
    dest.mkdir(exist_ok=True)
    (dest/"demo.json").write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'))+'\n')
    for name,case in obj["cases"].items():
        days=case['days'][-7:]
        print(name,len(days),sum(d['total'] for d in days),sum(r['tokens'] for d in days for r in d['linked']))
