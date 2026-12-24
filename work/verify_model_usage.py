"""Offline scanner + collector regression tests. Pass a freshly compiled token-scan."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent / 'src'))
import collect
import model_usage

A = 'gpt-6.3-astra'
R = model_usage.AUTO
MID = '2026-12-12T02:00:00+08:00'


def emit(kind, stamp=MID, **payload):
    return json.dumps(dict(timestamp=stamp, type=kind, payload=payload)) + '\n'


def ctx(turn, name, root=None):
    return emit('turn_context', turn_id=turn, root_turn_id=root or turn, model=name)


def usage(n):
    return dict(input_tokens=n-1, cached_input_tokens=n-2, output_tokens=1, total_tokens=n)


def response(turn, identity, amount, model=A, root=None, stamp=MID):
    return emit('token_usage_record', stamp, response_id=identity, usage=usage(amount),
                model=model, turn_id=turn, root_turn_id=root or turn)


def legacy(amount, total):
    return emit('event_msg', type='token_count', info=dict(
        last_token_usage=usage(amount), total_token_usage=usage(total)))


class MeterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        model_usage.prepare(self.db)

    def scan(self, key, content, state=None, offset=0):
        state = state if state is not None else {}
        path = self.folder/('rollout-2026-12-12T01-30-00-' + key + '.jsonl')
        with path.open('a' if offset else 'w') as f:
            f.write(content)
        with model_usage.checkpoint(self.db, key, not offset) as claim:
            pos = collect.codex(path, offset, state, SCAN, claim=claim)
        return state, pos

    def test_partial_append_replay_and_reset(self):
        recorded = response('turn-a', 'secret-response', 15)
        state, pos = self.scan('a', ctx('turn-a', A) + recorded + legacy(15, 15)[:21])
        self.assertEqual(state['days'], {'2026-12-12': 15})
        state, pos = self.scan('a', legacy(15,15)[21:] + recorded + legacy(15,15), state, pos)
        self.assertEqual(state['days'], {'2026-12-12': 15})
        state, pos = self.scan('a', response('turn-a','second',15)+legacy(15,30),state,pos)
        self.assertEqual(state['days'], {'2026-12-12': 30})
        self.assertFalse(any(term in json.dumps(state) for term in ['secret-response','turn-a']))
        self.assertEqual(self.scan('another', ctx('turn-a',A) + recorded + legacy(15,15))[0]['days'], {})
        self.assertEqual(self.scan('a', ctx('turn-a',A)+recorded)[0]['days'], {'2026-12-12': 15})

    def test_mix_old_and_new(self):
        first = ctx('old', A)+legacy(10,110)+legacy(10,110)
        state, pos = self.scan('a',first)
        state, pos = self.scan('a',ctx('new',A)+response('new','1',18)+legacy(18,128),state,pos)
        state, pos = self.scan('a',legacy(24,152),state,pos)
        self.assertEqual(state['days'], {'2026-12-12':52})
        self.assertEqual(sum(state['tokenParts']['2026-12-12']),52)

    def test_compaction_and_review_carry(self):
        compacted = emit('compacted', replacement_history=['private-body' * 85000])
        master = ctx('root',A)+response('root','1',35)+legacy(35,35)
        master += response('root','2',19)+compacted+ctx('root',A)+legacy(35,35)
        master += response('root','3',13)+legacy(13,48)
        a,_ = self.scan('a',master)
        self.assertEqual(a['days'],{'2026-12-12':67})
        b,_ = self.scan('b',ctx('rev',R,'root')+response('rev','4',9,R,'root')+legacy(9,9))
        copied = compacted+ctx('rev',R,'root')+legacy(9,9)
        c,_ = self.scan('c',copied+emit('event_msg',type='task_started')+ctx('new',R,'root')+
                        response('new','5',13,R,'root')+legacy(13,22))
        self.assertEqual(c['days'],{'2026-12-12':13})
        d,_ = self.scan('d',ctx('other',R,'unmatched')+response('other','6',16,R,'unmatched'))
        join = model_usage.Reviews()
        for x in (b,c,d,a):join.add(x)
        self.assertEqual(join.by_day(),{'2026-12-12':{A:22}})
        self.assertEqual(sum(sum(x['days'].values()) for x in (a,b,c,d)),105)
        self.assertNotIn('private-body', json.dumps(a))
        self.assertNotIn('unmatched', json.dumps(join.by_day()))
        join.add({'turnModels':{model_usage.digest('root'):'gpt-6.2-sol'}})
        self.assertEqual(join.by_day(), {})

    def test_midnight_and_late_model(self):
        day2='2026-12-13T00:00:01+08:00'
        s,_=self.scan('s',ctx('a',A)+response('a','a',50)+legacy(50,50)+
                      ctx('b','gpt-6.2-sol')+response('b','b',22,None)+legacy(22,72))
        r,_=self.scan('r',ctx('r',R,'a')+response('r','r',10,R,'a',day2)+
                      ctx('r2',R,'b')+response('r2','r2',20,R,'b',day2))
        join=model_usage.Reviews()
        join.add(r);join.add(s)
        self.assertEqual(join.by_day(),{'2026-12-13':{A:10,'gpt-6.2-sol':20}})
        self.assertEqual(s['models']['2026-12-12'],{A:50,'gpt-6.2-sol':22})

    def test_diagnostic_reader_sees_receipt_without_double_matching_legacy(self):
        turn = '00000000-0000-4000-8000-000000000001'
        path = self.folder/'rollout-2026-12-12T01-30-00-sampling.jsonl'
        points = []
        state = {}
        path.write_text(ctx(turn,A)+response(turn,'one',35)+legacy(35,35)+response(turn,'two',19))
        offset = collect.codex(path,0,state,SCAN,on_meter=lambda t,u:points.append(u))
        self.assertEqual(points,[turn,turn])
        with path.open('a') as dst:
            dst.write(legacy(19,54)+response(turn,'three',10)+legacy(10,64))
        collect.codex(path,offset,state,SCAN,on_meter=lambda t,u:points.append(u))
        self.assertEqual(points,[turn]*3)

    def test_checkpoint_rollback(self):
        with self.assertRaises(ValueError):
            with model_usage.checkpoint(self.db,'key',True) as claim:
                self.assertTrue(claim('abcd'))
                raise ValueError('bad file')
        with model_usage.checkpoint(self.db,'key',False) as claim:
            self.assertTrue(claim('abcd'))
            self.assertFalse(claim('abcd'))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('scanner',type=Path)
    SCAN=parser.parse_args().scanner
    unittest.main(argv=[sys.argv[0]])
