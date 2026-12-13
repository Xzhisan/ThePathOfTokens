"""Exercise a fresh download against known Mac CLI and IDE source layouts."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parent/'src'
DAY = '2025-12-01'
STAMP = DAY+'T04:00:00Z'


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value)+'\n')


def claude(mid,n):
    return {'type':'assistant','timestamp':STAMP,'message':{
        'role':'assistant','id':mid,'model':'claude-test','usage':{'output_tokens':n}}}


class DownloadTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'home'
        self.home.mkdir()
        self.state=Path(tmp.name)/'state'

    def collect(self, **variables):
        env={'HOME':str(self.home),'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1', **variables}
        subprocess.run([sys.executable,str(SRC/'collect.py'),'--local-only','--wait',
                        '--state',str(self.state),'--scanner',str(self.home/'no-scanner')],
                       check=True,env=env,capture_output=True)
        return json.loads((self.state/'summary.json').read_text())

    def test_antigravity_ide_only(self):
        sid='00000000-0000-0000-0000-000000000001'
        path=self.home/'.gemini/antigravity-ide/brain'/sid/'.system_generated/logs/transcript.jsonl'
        save(path,{'type':'PLANNER_RESPONSE','created_at':STAMP,'input_tokens':7,'output_tokens':4,
                   'cache_read_tokens':2,'model':'ide-model'})
        s=self.collect()
        self.assertEqual(s['days'][DAY],[0,13])
        self.assertTrue(s['antiLive'])
        self.assertEqual(s['models'][DAY][1],{'ide-model':13})
        self.assertEqual(s['sessionRanks'][DAY]['anti'][0]['origin'],'ide')
        self.assertEqual(set(s['sourceDiscovery']),{'anti'})
        # A previous build would have indexed this same hand-selected file as App.
        with sqlite3.connect(self.state/'index-v2.sqlite') as db:
            db.execute("UPDATE files SET source='app',key='app/'||substr(key,5) WHERE source='ide'")
        self.assertEqual(self.collect()['days'][DAY],[0,13])

    def test_xdg_and_chosen_single_logs(self):
        save(self.home/'.config/claude/projects/-a/one.jsonl',claude('one',17))
        other=self.home/'data/two.jsonl'
        save(other,claude('two',5))
        chat=self.home/'data/session-backup.json'
        save(chat,{'sessionId':'session','messages':[{'type':'gemini','id':'one','timestamp':STAMP,
             'model':'gemini-model','tokens':{'total':9}}]})
        save(self.state/'source-paths.json',{'claude':[str(other)],'gemini':[str(chat)]})
        s=self.collect()
        self.assertEqual(s['extraDays']['claude'][DAY],{'claude-test':22})
        self.assertEqual(s['extraDays']['gemini'][DAY],{'gemini-model':9})
        self.assertEqual(s['adapterIssues'],[])
        self.assertEqual(s['issues'],[])

    def test_environment_then_finder(self):
        base=self.home/'custom configuration'
        project=base/'projects/one'
        save(project/'a.jsonl',claude('one',10))
        s=self.collect(CLAUDE_CONFIG_DIR=str(base))
        self.assertEqual(s['extraDays']['claude'][DAY],{'claude-test':10})
        save(project/'b.jsonl',claude('two',8))
        self.assertEqual(self.collect()['extraDays']['claude'][DAY],{'claude-test':18})

    def test_gemini_home_and_verified_tmp_persist_after_finder_launch(self):
        for suffix in ('.gemini/tmp','tmp'):
            with self.subTest(suffix=suffix):
                profile=self.home/('enterprise' if suffix.startswith('.') else 'config-root')
                chats=profile/suffix/'project/chats'
                def message(ident,n):
                    return {'sessionId':ident,'messages':[{'type':'gemini','id':ident,'timestamp':STAMP,
                            'model':'gemini','tokens':{'total':n}}]}
                save(chats/'session-first.json',message(str(profile),7))
                first=self.collect(GEMINI_CLI_HOME=str(profile))['extraDays']['gemini'][DAY]['gemini']
                save(chats/'session-second.json',message(str(profile)+'2',4))
                self.assertEqual(self.collect()['extraDays']['gemini'][DAY]['gemini'],first+4)

    def test_export_with_native_like_filename(self):
        exported=self.home/'exports/session-invoice.json'
        save(exported,{'version':1,'provider':'gemini','days':{DAY:{'official':37}}})
        save(self.state/'source-paths.json',{'gemini':[str(exported)]})
        s=self.collect()
        self.assertEqual(s['extraDays']['gemini'][DAY],{'official':37})
        self.assertFalse(s['issues'] or s['adapterIssues'])

    def test_named_cursor_profile_and_windsurf_quota(self):
        from time import time
        root=self.home/'Library/Application Support'
        cursor=root/'Cursor/User/profiles/account/globalStorage/state.vscdb'
        cursor.parent.mkdir(parents=True)
        with sqlite3.connect(cursor) as db:
            db.execute('CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY,value TEXT)')
            db.execute('INSERT INTO cursorDiskKV VALUES(?,?)',('bubbleId:one',json.dumps({
                'type':2,'createdAt':STAMP,'modelCallId':'one','modelInfo':{'modelName':'explicit'},
                'tokenCount':{'inputTokens':10,'outputTokens':3}})))
        plan=root/'Windsurf/User/globalStorage/state.vscdb'
        plan.parent.mkdir(parents=True)
        with sqlite3.connect(plan) as db:
            db.execute('CREATE TABLE ItemTable (key TEXT PRIMARY KEY,value TEXT)')
            db.execute('INSERT INTO ItemTable VALUES(?,?)',('windsurf.reactSettings.cachedPlanInfoData:fixture',
                       json.dumps({'quota':{'weeklyRemainingPercent':70,'weeklyResetAtUnix':int(time())+3600}})))
        s=self.collect()
        self.assertEqual(s['extraDays']['cursor'][DAY],{'explicit':13})
        self.assertEqual([row['value'] for row in s['balances'] if row['provider']=='devin'],[70])
        self.assertFalse(s['sourceDiscovery']['devin']['hasUsage'])


if __name__=='__main__':
    unittest.main(verbosity=2)
