"""OpenCode and Kilo adapter regression with local synthetic stores."""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent/'src'))
import opencode_usage

TIME = int(datetime(2026, 8, 1, 15, 59, 59, tzinfo=timezone.utc).timestamp()*1000)
DAY1, DAY2 = '2026-08-01', '2026-08-02'
MODEL = 'synthetic-model'
PRIVATE = 'FIXTURE_TRANSCRIPT_NEVER_CACHED'


def write(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row))


def assistant(key, time, amount):
    return {'id':key,'role':'assistant','time':{'created':time},
            'tokens':{'input':amount,'total':999},'modelID':MODEL,'path':PRIVATE}


def step(key, uid, total):
    return {'id':uid,'messageID':key,'type':'step-finish','tokens':{'input':total}}


def first_version(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE message(id TEXT PRIMARY KEY, time_created INTEGER, data TEXT);
        CREATE TABLE part(id TEXT PRIMARY KEY, message_id TEXT, time_created INTEGER, data TEXT);
        CREATE TABLE credential(id TEXT, data TEXT);
    ''')
    db.execute('INSERT INTO credential VALUES (?,?)', ('fixture-credential',PRIVATE))
    return db


def message(db, key, millis, tokens):
    db.execute('INSERT INTO message VALUES (?,?,?)', (key, millis, json.dumps(assistant(key,millis,tokens))))


def part(db, key, uid, millis, tokens):
    db.execute('INSERT INTO part VALUES (?,?,?,?)', (uid,key,millis,json.dumps(step(key,uid,tokens))))


def second_version(db):
    db.executescript('''
        CREATE TABLE session_message(id TEXT PRIMARY KEY, time_created INTEGER, type TEXT, data TEXT);
        CREATE TABLE event(id TEXT PRIMARY KEY, aggregate_id TEXT, seq INTEGER, created INTEGER, type TEXT, data TEXT);
    ''')
    migration = {'time':{'created':TIME},'model':{'id':MODEL},'tokens':{'input':8}}
    db.execute('INSERT INTO session_message VALUES (?,?,?,?)', ('msg-migrate',TIME,'assistant',json.dumps(migration)))
    mirror = dict(migration, time={'created':TIME+2200}, tokens={'input':14})
    db.execute('INSERT INTO session_message VALUES (?,?,?,?)', ('msg-v2',TIME+2200,'assistant',json.dumps(mirror)))
    events = [
        ('session.step.started.1',{'assistantMessageID':'msg-v2','model':{'id':'another-model'}}),
        ('session.step.ended.1',{'assistantMessageID':'msg-v2','tokens':{'input':6,'reasoning':3,'cache':{'read':5}}}),
        ('session.usage.recorded.1',{'source':'title','tokens':{'input':2}}),
        ('session.compaction.ended.1',{'tokens':{'input':2}}),  # Duplicate display event.
        ('session.next.step.ended.1',{'tokens':{'input':200}}),  # Historic V1 dual-write.
        ('session.step.failed.1',{'assistantMessageID':'msg-error','tokens':{'output':1}}),
    ]
    db.executemany('INSERT INTO event VALUES (?,?,?,?,?,?)',
                   [(f'event-{i}','new-session',i,TIME+3000+i,kind,json.dumps(payload))
                    for i,(kind,payload) in enumerate(events)])


def tests():
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
        home = Path(directory)
        state = home/'index'
        assert opencode_usage.collect(home,state) == ({},{},[])
        root = home/'.local/share/opencode'
        modern = root/'opencode.db'
        kilo_path = home/'isolated/kilo-override.sqlite3'
        legacy = root/'storage/message'
        write(legacy/'ses-test/msg-migrate.json', assistant('msg-migrate',TIME,8))
        write(root/'storage/part/msg-migrate/step-older.json', step('msg-migrate','step-older',5))
        write(legacy/'ses-test/msg-legacy.json', assistant('msg-legacy',TIME,19))
        write(root/'storage/session/message/old-ses/old-msg.json', assistant('old-msg',TIME,15))
        write(root/'storage/session/part/old-ses/old-msg/old-part.json', step('old-msg','old-part',4))
        with closing(first_version(modern)) as db, closing(first_version(kilo_path)) as kilo:
            message(db, 'msg-migrate', TIME, 8)
            part(db, 'msg-migrate', 'step-older', TIME, 5)
            part(db, 'msg-migrate', 'step-newer', TIME+1500, 8)
            db.execute('INSERT INTO message VALUES (?,?,?)', ('malformed', TIME, '[oops'))
            second_version(db)
            db.commit()
            message(kilo,'kilo-1',TIME,43)
            replay = dict(assistant('imported-kilo',TIME,50), providerID='legacy', modelID='legacy')
            kilo.execute('INSERT INTO message VALUES (?,?,?)', ('imported-kilo', TIME, json.dumps(replay)))
            kilo.commit()
            configured = {'kilocode':[str(kilo_path)], 'opencode':[str(modern),str(root)]}
            activity = {}
            expect = {
                'opencode': {DAY1:{MODEL:28}, DAY2:{MODEL:8,'another-model':15,'未注明模型':2}},
                'kilocode': {DAY1:{MODEL:43}},
            }
            result, evidence, issues = opencode_usage.collect(home,state,configured,activity_days=activity)
            assert result == expect, (result,expect)
            assert not issues and len(evidence['opencode']) == 3 and len(evidence['kilocode']) == 1
            assert activity == {'opencode':DAY2, 'kilocode':DAY1}
            with patch('opencode_usage.read_database',side_effect=AssertionError('unchanged DB re-read')):
                assert opencode_usage.collect(home,state,configured)[0] == expect
            # WAL changes count a new request once, even while the app connection stays open.
            message(db,'live',TIME+5000,21)
            db.commit()
            expect['opencode'][DAY2][MODEL] += 21
            assert opencode_usage.collect(home,state,configured)[0] == expect
            assert opencode_usage.collect(home,state,configured)[0] == expect
        shutil.rmtree(root)
        kilo_path.unlink()
        totals, evidence, issues = opencode_usage.collect(home,state)
        assert totals == expect and not evidence and not issues
        index = state/opencode_usage.CACHE
        assert index.stat().st_mode & 0o077 == 0
        raw = index.read_bytes()
        for private in (PRIVATE,'fixture-credential','msg-v2',str(home)):
            assert private.encode() not in raw
    print('OpenCode + Kilo verified: V1 steps, legacy migrations, V2 durable events, UTC+8, '
          'WAL refresh, duplicate paths and mirrors, historical retention and cache privacy.')


if __name__ == '__main__':
    tests()
