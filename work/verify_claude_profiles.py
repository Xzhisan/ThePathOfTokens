"""Offline regression tests for opt-in Claude profiles, attribution and old caches."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent/'src'))
import claude_profiles
import local_usage

DAY = '2026-03-07'
SECRET = 'fixture-internal-only-do-not-retain'


def message(mid, parts=(9, 1, 6, 4), model='claude-test'):
    i, create, cached, out = parts
    return dict(type='assistant',timestamp='2026-03-06T16:01:00Z',
                message=dict(role='assistant',id=mid,model=model,content=SECRET,
                             usage=dict(input_tokens=i,cache_creation_input_tokens=create,
                                        cache_read_input_tokens=cached,output_tokens=out)))


def write(path,*rows,append=False):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a' if append else 'w') as f:
        for data in rows:
            f.write(json.dumps(data)+'\n')


class Profiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        clear = patch.dict(os.environ,{},clear=True)
        clear.start()
        self.addCleanup(clear.stop)
        self.home = Path(temp.name).resolve()/'user'
        self.state = self.home/'state'
        self.primary = self.home/'.claude/projects/demo/session.jsonl'
        self.other = self.home/'.claude-max/projects/demo/session.jsonl'
        self.registry = self.home/'.config/claude-multiprofile/profiles.json'
        self.roots = {'claude':[self.other.parents[1]]}
        self.db = self.state/local_usage.CACHE

    def collect(self, roots=None, *, clean=True):
        self.detail = {}
        native,paths,issues = local_usage.collect(self.home,self.state,roots,claude=self.detail)
        if clean:
            self.assertFalse(issues)
        self.rows = {item['name']:item for item in self.detail['locations']}
        n = sum(sum(counts.values()) for counts in native.get('claude',{}).values())
        self.assertEqual(sum(item['total'] for item in self.detail['locations']),n)
        for day,parts in self.detail['parts'].items():
            self.assertLessEqual(sum(parts),sum(native['claude'][day].values()))
            self.assertGreaterEqual(min(parts),0)
        return n

    def test_candidate_requires_activation_and_no_body_reads(self):
        write(self.primary,message('one'))
        write(self.other,message('two',(10,3,14,3)))
        write(self.registry,dict(profiles=[dict(name='max',code=dict(configDir='~/.claude-max'))]))
        # No enumeration or stat of this transcript before opt-in.
        original_walk, original_stat = os.walk, Path.stat
        def walk(path,*args,**kwargs):
            self.assertNotEqual(path,self.other.parents[1])
            return original_walk(path,*args,**kwargs)
        def stat(path,*args,**kwargs):
            self.assertNotEqual(path,self.other)
            return original_stat(path,*args,**kwargs)
        with patch.object(os,'walk',walk), patch.object(Path,'stat',stat):
            self.assertEqual(self.collect(),20)
        self.assertFalse(self.rows['max']['enabled'])
        self.assertEqual(self.rows['max']['files'],0)
        self.assertEqual(self.detail['parts'][DAY],[10,6,4])
        self.assertEqual(self.collect(self.roots),50)
        self.assertEqual(self.rows['max']['parts'],[10,3,14,3])
        self.assertEqual(self.rows['max']['indexed'],1)
        self.assertEqual(self.rows['max']['lastDay'],DAY)
        self.assertEqual(self.detail['parts'][DAY],[23,20,7])
        with patch.object(local_usage,'update_file',side_effect=AssertionError('unexpected replay')):
            self.assertEqual(self.collect(self.roots),50)
        raw=self.db.read_bytes()
        for forbidden in [str(self.home),SECRET,'session.jsonl','claude-max']:
            self.assertNotIn(forbidden.encode(), raw)
        write(self.other,message('new'),append=True)
        self.assertEqual(self.collect(),50)
        self.assertFalse(self.rows['max']['enabled'])
        self.assertEqual(self.collect(self.roots),70)

    def test_shared_root_and_mirrored_message(self):
        write(self.primary,message('one'),message('shared'))
        write(self.other,message('shared'),message('two',(10,3,14,3)))
        write(self.other.parent/'copy.jsonl',message('two',(10,3,14,3)))
        self.assertEqual(self.collect(self.roots),70)
        self.assertEqual(self.rows['默认配置']['total'],20)
        self.assertEqual(self.rows['max']['total'],30)
        self.assertEqual(self.rows['共享或来源未确认']['total'],20)
        self.assertEqual(self.detail['parts'][DAY],[33,26,11])
        write(self.other,message('two',(10,3,14,6)),append=True)
        self.assertEqual(self.collect(self.roots),73)
        self.assertEqual(self.rows['max']['parts'],[10,3,14,6])
        self.assertEqual(self.collect(self.roots),73)
        write(self.registry,dict(profiles=[dict(name='max',code=dict(configDir='~/.claude'))]))
        self.assertEqual(self.collect(self.roots),73)
        self.assertEqual(len({a['path'] for a in self.detail['locations'] if 'path' in a}),2)

    def test_registry_custom_xdg_and_invalid_locations(self):
        xdg=self.home/'config'
        registry=xdg/'claude-multiprofile/profiles.json'
        custom=self.home/'team A/projects'
        custom.mkdir(parents=True)
        outside=self.home.parent/'elsewhere/projects'
        outside.mkdir(parents=True)
        (self.home/'.claude-link').symlink_to(outside.parent)
        cloud=self.home/'Library/CloudStorage/account/projects'
        cloud.mkdir(parents=True)
        values=[str(outside.parent),'~/.claude-link','~','~/../elsewhere',str(cloud.parent),
                'relative', None, 'bad\0path',3, '~/.claude-link/../team A']
        rows=[dict(name='unsafe',code=dict(configDir=x)) for x in values]
        rows += [dict(name='desktop-only'),None,{},dict(name='work',code=dict(configDir='~/team A'))]
        write(registry,dict(profiles=rows))
        with patch.dict(os.environ,{'XDG_CONFIG_HOME':str(xdg)}):
            self.assertEqual(claude_profiles.suggestions(self.home),{custom:'work'})
            self.assertEqual(self.collect(),0)
            self.assertFalse(self.rows['work']['enabled'])
            self.assertFalse(self.db.exists())
            registry.write_text('{')
            self.assertEqual(claude_profiles.suggestions(self.home),{})
            registry.write_bytes(b' '*600000)
            self.assertEqual(claude_profiles.suggestions(self.home),{})
            registry.unlink()
            write(self.home/'other.json',dict(profiles=rows))
            registry.symlink_to(self.home/'other.json')
            self.assertEqual(claude_profiles.suggestions(self.home),{})

    def test_backfill_and_legacy_retention(self):
        write(self.primary,message('one'),message('two'))
        archived=self.primary.parent/'past.jsonl'
        write(archived,message('old-only'))
        self.assertEqual(self.collect(),60)
        with sqlite3.connect(self.db) as db:
            for table in ('claude_daily','claude_scanned','claude_parts'):
                db.execute('DROP TABLE '+table)
        archived.unlink()
        self.assertEqual(self.collect(),60)
        self.assertEqual(self.detail['parts'][DAY],[20,12,8])
        self.assertEqual(self.rows['共享或来源未确认']['total'],20)
        self.assertEqual(sum(self.rows['共享或来源未确认']['parts']),0)
        with patch.object(local_usage,'update_file',side_effect=AssertionError('second replay')):
            self.assertEqual(self.collect(),60)
        write(archived,message('old-only'))
        self.assertEqual(self.collect(),60)
        self.assertEqual(self.detail['parts'][DAY],[30,18,12])
        self.assertNotIn('共享或来源未确认',self.rows)

    def test_failure_rolls_back_file_parts_and_cursor(self):
        write(self.primary,message('first'))
        self.assertEqual(self.collect(),20)
        write(self.primary,message('next'),append=True)
        original=claude_profiles.record
        def fail(*args):
            original(*args)
            raise OSError('fixture interruption')
        with patch.object(claude_profiles,'record',side_effect=fail):
            self.assertEqual(self.collect(clean=False),20)
            self.assertEqual(self.detail['parts'][DAY],[10,6,4])
            self.assertEqual(self.rows['默认配置']['indexed'],0)
        self.assertEqual(self.collect(),40)
        self.assertEqual(self.detail['parts'][DAY],[20,12,8])
        self.assertEqual(self.collect(),40)

    def test_directory_and_cache_creation_buckets(self):
        item=message('buckets')
        usage=item['message']['usage']
        del usage['cache_creation_input_tokens']
        usage['cache_creation']=dict(ephemeral_5m_input_tokens=3,ephemeral_1h_input_tokens=4)
        write(self.primary,item)
        app=self.home/'Library/Application Support/claude-multiprofile/apps/Claude max.app'
        write(app/'unrelated.jsonl',message('unrelated'))
        self.assertEqual(self.collect({'claude':[app]}),26)
        self.assertEqual(self.rows['默认配置']['parts'],[9,7,6,4])
        usage['cache_creation_input_tokens']=7
        write(self.primary,item,append=True)
        self.assertEqual(self.collect(),26)
        self.assertEqual(self.detail['parts'][DAY],[16,6,4])


if __name__ == '__main__':
    unittest.main()
