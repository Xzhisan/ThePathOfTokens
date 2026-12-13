import json
import random
import sys
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from herdr_lab import *
from sample import T, sid, pane, frame, NAMES, normal, tricky, first, make

BASE=Meter("ev1","codex",sid(1),T+30000,200)
D=day_key(T)
def basic():
    return [frame(T,[pane()]),frame(T+60000,[pane()])]
def link(obs=None,events=None,totals=None,aliases=None):
    p=project(basic() if obs is None else obs,[BASE] if events is None else events,
              {D:{"codex":300}} if totals is None else totals,NAMES if aliases is None else aliases)
    return p["days"][0]
def amount(day):
    return sum(x["tokens"] for x in day["linked"])

class Association(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(link()['linked'],[dict(space="创意工作室",pane="P1",tool="codex",tokens=200)])
    def test_first_or_no_sample(self):
        for obs in ([],basic()[0:1],basic()[1:]):
            self.assertEqual(amount(link(obs)),0)
        self.assertEqual(amount(first()['days'][0]),0)
    def test_replay_stable(self):
        self.assertEqual(link(basic()[::-1]+basic(),[BASE]*12),link())
    def test_same_event_different_session(self):
        a=link(events=[BASE,replace(BASE,session=sid(2))])
        self.assertEqual((amount(a),a['flags']['disputed']),(0,1))
    def test_conflicting_redelivery_in_any_order(self):
        for events in ([BASE,replace(BASE,tokens=1)],[replace(BASE,tokens=1),BASE]):
            self.assertEqual(amount(link(events=events)),0)
    def test_shared_within_workspace(self):
        f=basic()
        f[1]=frame(T+60000,[pane(),pane(2,session=1)])
        self.assertEqual(link(f)['flags'],{'shared':1})
    def test_shared_across_workspaces(self):
        f=basic()
        f[0]=frame(T,[pane(),pane(2,session=1,workspace='w2')])
        self.assertEqual(amount(link(f)),0)
    def test_broken_second_claim_never_singles_out_first(self):
        for change in (dict(restore_error="unavailable"),dict(agent_status="unknown"),dict(agent=None)):
            second=pane(2);second.update(change)
            self.assertEqual(amount(link([basic()[0],frame(T+60000,[pane(),second])])),0)
    def test_untrusted_session_source(self):
        p=pane();del p['agent_session']['source']
        self.assertEqual(amount(link([frame(T,[p]),frame(T+60000,[p])])),0)
    def test_identically_numbered_seats_stay_separate(self):
        rows=[pane(1),pane(1,session=2,workspace="w2",terminal="second")]
        a=link([frame(T,rows),frame(T+60000,rows)],[BASE,replace(BASE,delivery='other',session=sid(2),tokens=80)])
        self.assertEqual((len(a['linked']),amount(a)),(2,280))
    def test_herdr_string_map_is_not_a_meter(self):
        p=pane();p.update(tokens={"total_tokens":"97531000"})
        frames=[frame(T,[p]),frame(T+60000,[p])]
        self.assertEqual(amount(link(frames,[])),0)
        self.assertEqual(amount(link(frames,[BASE])),200)
    def test_collision_with_backdated_delivery(self):
        a=link(events=[BASE,replace(BASE,at=T-86400000)])
        self.assertEqual(amount(a),0)
    def test_moving_pane_and_restarts(self):
        for changed in (pane(2),pane(workspace="w2"),pane(terminal="new"),pane(session=2)):
            self.assertEqual(amount(link([basic()[0],frame(T+60000,[changed])])),0)
        f=basic();f[1]['run']='local-2'
        self.assertEqual(amount(link(f)),0)
    def test_unmatched_native_session(self):
        self.assertEqual(link(events=[replace(BASE,session=sid(2))])["flags"],{"unmatched":1})
    def test_no_substring_or_display_matches(self):
        for case in (dict(kind="path",value="/x/"+sid(1)),dict(value=sid(1)+"extra"),dict(kind="title"),
                     dict(agent="claude"),dict(value="00000000-0000-0000-0000-000000000000")):
            row=pane();row["agent_session"].update(case)
            row.update(title=sid(1),cwd=sid(1),tokens={"codex":"999999999"})
            self.assertEqual(amount(link([frame(T,[row]),frame(T+60000,[row])])),0)
    def test_mixed_case_session(self):
        f=basic()
        for x in f:
            x["snapshot"]["panes"][0]["agent_session"]["value"]=sid(25).upper()
        self.assertEqual(amount(link(f,[replace(BASE,session=sid(25))])),200)
    def test_other_provider_same_uuid(self):
        self.assertEqual(amount(link(events=[replace(BASE,origin="cli")],totals={D:{"anti":500}})),0)
    def test_two_providers_match_independently(self):
        rows=[pane(),pane(2,"cli",1),pane(3,"claude",1)]
        events=[replace(BASE,origin=origin) for origin in ('codex','cli','claude')]
        a=link([frame(T,rows),frame(T+60000,rows)],events,{D:{"codex":200,"anti":200,"claude":200}})
        self.assertEqual(amount(a),600)
        self.assertEqual({x['tool'] for x in a['linked']},{"codex","anti","claude"})
    def test_repeated_pane_and_missing_pane_count(self):
        f=basic();f[0]=frame(T,[pane(),pane()])
        self.assertEqual(amount(link(f)),0)
        f=basic();f[0]['snapshot']['workspaces'][0]['pane_count']=3
        self.assertEqual(amount(link(f)),0)
    def test_bad_protocol_and_broken_midpoint(self):
        bad=frame(T+12000,[pane()]);bad["snapshot"]["protocol"]=23
        self.assertEqual(amount(link(basic()+[bad])),0)
    def test_conflicting_timestamp(self):
        self.assertEqual(amount(link(basic()+[frame(T,[pane(8)])])),0)
    def test_no_reset_after_long_gap(self):
        self.assertEqual(amount(link([frame(T,[pane()]),frame(T+120001,[pane()])])),0)
        self.assertEqual(amount(link([frame(T,[pane()]),frame(T+120000,[pane()])])),200)
    def test_interval_boundaries_no_overlap(self):
        events=[replace(BASE,delivery="ev"+str(t),tokens=1,at=T+t) for t in (-1,0,1,60000,60001,120000,120001)]
        a=link(basic()+[frame(T+120000,[pane()])],events)
        self.assertEqual((amount(a),a["flags"]["outside"]),(4,3))
    def test_midnight_and_year_rollover(self):
        cross=int(datetime(2026,12,31,16,tzinfo=timezone.utc).timestamp()*1000)
        f=[frame(cross-100,[pane()]),frame(cross+100,[pane()])]
        a=project(f,[replace(BASE,at=cross-1),replace(BASE,delivery="next",at=cross,tokens=123)],
            {"2026-12-31":{"codex":200},"2027-01-01":{"codex":123}},NAMES)
        self.assertEqual([amount(d) for d in a['days']],[200,123])
    def test_recovery_after_conflict_and_gap(self):
        a=tricky()['days'][0]
        self.assertEqual((a['total'],amount(a)),(300000,120000))
        self.assertEqual(a['flags'],{"outside":1,"gap":1,"shared":1})
        self.assertEqual([(r["pane"],r["tokens"]) for r in a['linked']],[("P1",20000),("P2",40000),("P3",60000)])
    def test_over_budget_do_not_clamp(self):
        self.assertEqual(link(totals={D:{"claude":300,"codex":120}})['flags'],{"overBudget":1})
        a=link(events=[BASE,replace(BASE,delivery='evt',session=sid(9))])
        self.assertEqual((amount(a),a['total']),(0,300))
    def test_small_budget_does_not_poison_other_tools(self):
        rows=[pane(),pane(3,'claude',1)]
        a=link([frame(T,rows),frame(T+60000,rows)],[BASE,replace(BASE,origin='claude',tokens=52)],
               {D:{"codex":60,"claude":52}})
        self.assertEqual(amount(a),52)
    def test_no_alias_no_link(self):
        self.assertEqual(link(aliases={})['flags'],{"unnamed":1})
        for aliases in ({"w1":"Bad/path"},{"w1":"a","w2":"A"},{"w1":"<studio>"},{"w1":"  "}):
            with self.assertRaises(ValueError):link(aliases=aliases)
    def test_malformed_usage_and_precision(self):
        for n in [-1, True, 1.25, MAX_TOTAL+1,"123",None]:
            self.assertEqual(amount(link(events=[replace(BASE,tokens=n)])),0)
            with self.assertRaises(ValueError):link(totals={D:{"codex":n}})
        with self.assertRaises(ValueError):link(totals={D:{"codex":MAX_TOTAL,"anti":1}})
    def test_invalid_observation_time_fails_closed(self):
        with self.assertRaises(ValueError):link(basic()+[{"at":"yesterday"}])
    def test_no_guess_on_missing_record(self):
        self.assertEqual(project([],[],{},NAMES)["days"],[])
        self.assertEqual(amount(link(totals={D:{"other":999}})),0)
    def test_native_totals_are_input_only(self):
        totals={D:{"codex":600,"anti":200,"gemini":100}}; original=deepcopy(totals)
        a=link(totals=totals)
        self.assertEqual(totals,original)
        self.assertEqual((a['total'],amount(a)),(900,200))
    def test_privacy_allowlist(self):
        frames=basic()
        for obs in frames:
            obs['snapshot']['panes'][0].update(title="secret-title",terminal_title="secret-command",cwd="/mock/secret",label="secret-alias",tokens={"text":"secret"})
            obs['snapshot']['workspaces'][0]['label']="secret-workspace"
        obj=display_payload(project(frames,[BASE],{D:{"codex":300}},NAMES))
        data=json.dumps(obj)
        for forbidden in ["secret",sid(1),"term-1","local-1","ev1","workspace_id","agent_session","cwd","flags","invalid"]:
            self.assertNotIn(forbidden,data)
        self.assertEqual(set(obj["days"][0]["linked"][0]),{"space","pane","tool","tokens"})
    def test_zero_denominator(self):
        self.assertEqual(link(events=[],totals={D:{"codex":0}}),{"day":D,"total":0,"linked":[],"flags":{}})
    def test_minimal_projection_deterministic(self):
        self.assertEqual(make(),make())
        a=normal()
        self.assertEqual(len(a["days"]),30)
        for d in a["days"]:
            self.assertGreater(amount(d),0)
            self.assertLessEqual(amount(d),d['total'])
            self.assertFalse(d['flags'])
    def test_random_permutation_and_double_replay(self):
        rng=random.Random(33)
        for _ in range(250):
            events=[replace(BASE,delivery=f'ev{i}',session=sid(rng.randrange(1,3)),tokens=rng.randrange(1,1000),
                         at=T+rng.randint(-1000,61000)) for i in range(20)]
            limits={D:{"codex":sum(e.tokens for e in events)}}
            a=link(events=events,totals=limits)
            doubled=events*2; rng.shuffle(doubled)
            self.assertEqual(a,link(events=doubled,totals=limits))
            self.assertTrue(0<=amount(a)<=a['total'])
            self.assertEqual(amount(a),sum(e.tokens for e in events if e.session==sid(1) and T<e.at<=T+60000))
if __name__=="__main__":
    unittest.main()
