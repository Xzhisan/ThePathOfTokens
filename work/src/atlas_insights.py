"""Numeric, device-local aggregates. No prompts, paths or provider account IDs in reports."""
import collections
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit
import providers


def metadata(codex_roots, roots):
    result = {}
    def put(key, cwd, is_work=False):
        project = None
        if isinstance(cwd, str) and cwd.startswith('/') and cwd not in ('/', str(Path.home())):
            directory = Path(cwd)
            if directory.name:
                digest = hashlib.blake2s(str(directory).encode(), digest_size=12).hexdigest()
                project = (digest, directory.name[:80])
        result[key] = (project, is_work)
    for root in codex_roots:
        for file in root.glob('state_*.sqlite'):
            if not file.stem[6:].isdigit():
                continue
            try:
                with closing(providers.db_read(file)) as db:
                    cols = {r[1] for r in db.execute('pragma table_info(threads)')}
                    sql = 'SELECT id,' + ('cwd' if 'cwd' in cols else 'NULL') + ',' + (
                        'originator' if 'originator' in cols else 'NULL') + ' FROM threads'
                    for sid, cwd, origin in db.execute(sql):
                        put('codex/'+str(sid), cwd, origin == 'codex_work_desktop')
            except (OSError, sqlite3.Error):
                continue
    for source, root in roots:
        if source not in ('app','cli','ide'):
            continue
        file = root.parent/'conversation_summaries.db'
        if not file.is_file():
            continue
        try:
            with closing(providers.db_read(file)) as db:
                for sid, raw in db.execute('select conversation_id,workspace_uris from conversation_summaries'):
                    try:
                        field = json.loads(raw)
                        if isinstance(field,list) and len(field) == 1 and isinstance(field[0],str):
                            uri = urlsplit(field[0])
                            if uri.scheme == 'file' and not uri.netloc:
                                put(source+'/'+str(sid),unquote(uri.path))
                    except (TypeError, ValueError, UnicodeError):
                        pass
        except (OSError, sqlite3.Error):
            pass
    return result


def meter(row, instant, name, amount, detail):
    day = instant.date().isoformat()
    hours = row.setdefault('hours',{}).setdefault(day,{})
    hour = str(instant.hour)
    hours[hour] = hours.get(hour,0) + amount
    values = row.setdefault('modelParts',{}).setdefault(day,{}).setdefault(name,[0,0,0,0])
    if detail and len(detail)==3 and min(detail)>=0 and sum(detail)==amount:
        for i,x in enumerate(detail):
            values[i] += x
    # One positive metering event. This is not necessarily one API request.
    values[3] += 1


def fingerprint(provider, day, counts):
    raw = json.dumps([provider,day,counts],sort_keys=True,separators=(',',':'))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


class Ledger:
    def __init__(self, lookup):
        self.lookup = lookup
        self.work = collections.Counter()
        self.projects = {}
        self.hours = {}
        self.models = {}
        self.errors = collections.Counter()
        self.observed = {}

    def add(self,key,provider,row):
        project, is_work = self.lookup.get(key,(None,False))
        if is_work:
            self.work.update(row['days'])
        if row.get('badRows'):
            self.errors[provider] += row['badRows']
        if row.get('meterTime'):
            self.observed[provider] = max(self.observed.get(provider,0), row['meterTime'])
        if project and row['days']:
            code,label = project
            item = self.projects.setdefault(code,{'name':label,'days':{},'models':{}})
            for day, count in row['days'].items():
                item['days'][day] = item['days'].get(day,0)+count
                for model, tokens in row.get('models',{}).get(day,{}).items():
                    item['models'][model] = item['models'].get(model,0)+tokens
        for day,buckets in row.get('hours',{}).items():
            hours = self.hours.setdefault(day, [0]*24)
            for h,n in buckets.items():
                hours[int(h)] += n
        for day,buckets in row.get('modelParts',{}).items():
            for model,counts in buckets.items():
                values = self.models.setdefault(day,{}).setdefault(provider,{}).setdefault(model,[0]*4)
                for i,n in enumerate(counts):
                    values[i] += n

    def data(self, updated):
        return dict(updated=updated,projects=self.projects,hours=self.hours,models=self.models)
