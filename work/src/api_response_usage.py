"""Index usage fields from explicitly selected official API response files."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from local_usage import ZONE, anchor, count, digest, identifier, model_name

LABELS = {'deepseek': 'DeepSeek API', 'hunyuan': '腾讯混元 API'}
SUFFIXES = ('.json', '.jsonl', '.ndjson')


def event(provider, row):
    if not isinstance(row, dict):
        return None
    if provider == 'hunyuan':
        response = row.get('Response', row)
        if not isinstance(response, dict) or response.get('Error') or response.get('ErrorMsg'):
            return None
        usage = response.get('Usage')
        key = response.get('Id') or response.get('RequestId')
        stamp = response.get('Created')
        model = response.get('Model')
        total = count(usage.get('TotalTokens')) if isinstance(usage, dict) else 0
    else:
        if row.get('type') in ('response.completed', 'response.incomplete'):
            row = row.get('response')
            if not isinstance(row, dict):
                return None
        kind = row.get('object')
        if kind not in ('chat.completion', 'chat.completion.chunk', 'response') or row.get('error'):
            return None
        if kind == 'response' and row.get('status') not in ('completed', 'incomplete'):
            return None
        key = row.get('id')
        stamp = row.get('created_at') if kind == 'response' else row.get('created')
        model = row.get('model')
        if not isinstance(model, str) or not model.lower().startswith('deepseek-'):
            return None
        usage = row.get('usage')
        total = count(usage.get('total_tokens')) if isinstance(usage, dict) else 0
    key = identifier(key)
    if not total or not key or type(stamp) is not int:
        return None
    try:
        day = datetime.fromtimestamp(stamp, ZONE).date().isoformat()
    except (OSError, OverflowError, ValueError):
        return None
    if not '2000-01-01' <= day <= datetime.now(ZONE).date().isoformat():
        return None
    return digest(key), day, model_name(model), total


def records(stream, appendable, offset):
    if not appendable:
        contents = json.load(stream)
        values = contents if isinstance(contents, list) else [contents]
        yield from ((offset, value) for value in values)
        return
    stream.seek(offset)
    for line in stream:
        end = stream.tell()
        if not line.endswith(b'\n'):
            break
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            continue
        yield end, value


def import_file(db, provider, path):
    key = digest(provider, str(path))
    appendable = path.suffix.lower() != '.json'
    with path.open('rb') as stream:
        def version():
            s = os.fstat(stream.fileno())
            return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns

        first = version()
        old = db.execute('SELECT device,inode,size,mtime,offset,anchor,measured FROM files WHERE id=?',
                         (key,)).fetchone()
        if old and old[:4] == first:
            return bool(old[6])
        end = 0
        if (appendable and old and old[:2] == first[:2] and first[2] >= old[2]
                and old[4] and anchor(stream, old[4]) == old[5]):
            end = old[4]
        if not appendable and first[2] > 100 * 1024 * 1024:
            raise ValueError('JSON response file is too large')
        measured = bool(end and old[6])
        for end, row in records(stream, appendable, end):
            item = event(provider, row)
            if not item:
                continue
            db.execute('''INSERT INTO events VALUES(?,?,?,?,?) ON CONFLICT(provider,id) DO UPDATE
                          SET day=excluded.day, model=excluded.model, tokens=excluded.tokens
                          WHERE excluded.tokens > events.tokens OR
                                (excluded.tokens=events.tokens AND events.model='未注明模型')''', (provider, *item))
            measured = True
        if version() != first:
            raise OSError('response file changed')
        mark = anchor(stream, end) if appendable else None
        db.execute('INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?)', (key, *first, end, mark, measured))
        return measured


def collect(home, state, custom_roots=None, *, activity_days=None):
    custom = custom_roots or {}
    files = [(provider, path) for provider in LABELS for path in custom.get(provider, ())
             if path.suffix.lower() in SUFFIXES and path.is_file()]
    cache = state/'api-response-usage.sqlite'
    paths, totals, issues = {}, {}, set()
    if not files and not cache.is_file():
        return totals, paths, []
    try:
        cache.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(cache, timeout=5)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS files(id BLOB PRIMARY KEY,device INTEGER,inode INTEGER,
                          size INTEGER,mtime INTEGER,offset INTEGER,anchor BLOB,measured INTEGER)''')
            db.execute('''CREATE TABLE IF NOT EXISTS events(provider TEXT,id BLOB,day TEXT,model TEXT,
                          tokens INTEGER,PRIMARY KEY(provider,id)) WITHOUT ROWID''')
            for provider, path in files:
                try:
                    with db:
                        if import_file(db, provider, path):
                            paths.setdefault(provider, []).append(str(path))
                except (OSError, ValueError, OverflowError, RecursionError):
                    issues.add(LABELS[provider] + ' · 部分用量记录暂时无法读取')
            for provider, day, model, tokens in db.execute(
                    'SELECT provider,day,model,SUM(tokens) FROM events GROUP BY provider,day,model'):
                totals.setdefault(provider, {}).setdefault(day, {})[model] = tokens
    except (OSError, sqlite3.Error):
        issues.add('API 用量索引暂时无法读取')
    return totals, paths, sorted(issues)
