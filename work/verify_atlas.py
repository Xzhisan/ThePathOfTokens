"""Offline accounting regressions. No network access or real accounts required."""
import json
import sys
import tempfile
import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'src'))
import collect
import atlas_insights

def usage(n):
    return {} if n is None else dict(input_tokens=n,cached_input_tokens=0,output_tokens=0,total_tokens=n)
def event(t, total, step):
    return json.dumps(dict(timestamp=t+'+08:00',type='event_msg',payload=dict(type='token_count',
        info=dict(total_token_usage=usage(total),last_token_usage=usage(step)))))+'\n'

def verify(scanner):
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'rollout-2026-12-05T00-00-00-aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa.jsonl'
        a=event('2026-12-05T23:57:30',100,100)
        b=event('2026-12-05T23:58:30',None,20)
        c=event('2026-12-06T00:02:30',150,30)
        bad='{"type":"event_msg","payload":{"type":"token_count",\n'
        for batches in [[a+b+b+bad+c],[a+b,b+bad,c],[a,b,b+bad+c]]:
            pos=0
            state={}
            path.write_text('')
            for chunk in batches:
                with path.open('a') as out:out.write(chunk)
                pos=collect.codex(path,pos,state,scanner)
                state=json.loads(json.dumps(state))
            assert state['days']=={'2026-12-05':120,'2026-12-06':30},state
            assert state['badRows']==1 and state['hours']['2026-12-06']=={'0':30}
            assert state['modelParts']['2026-12-05']['unknown']==[120,0,0,2]
        row=lambda n:json.dumps(dict(type='PLANNER_RESPONSE',created_at='2026-12-05T22:30:01+08:00',
                         input_tokens=n,cache_read_tokens=0,output_tokens=0))+'\n'
        path.write_text(row(32)+'{"type":"PLANNER_RESPONSE",\n'+row(41)+row(24)[:-1])
        state={}
        off=collect.anti(path,0,state)
        assert state['days']['2026-12-05']==73 and state['badRows']==1
        with path.open('a') as out:out.write('\n')
        collect.anti(path,off,state)
        assert state['days']['2026-12-05']==97
        ledger=atlas_insights.Ledger({'codex/1':(('alias','folder'),True)})
        ledger.add('codex/1','codex',state)
        assert ledger.work==state['days'] and ledger.projects['alias']['days']==state['days']
        assert atlas_insights.fingerprint('test','d',{'x':1,'y':2})==atlas_insights.fingerprint('test','d',{'y':2,'x':1})
    print("Passed mixed cumulative and incremental billing, replay, midnight, damaged lines, partial writes, project and Work attribution.")

if __name__ == '__main__':
    verify(Path(sys.argv[1]))
