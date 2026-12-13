"""Read explicitly selected WorkBuddy Code CLI usage event exports."""
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from local_usage import ZONE, anchor, day_of, digest, identifier, model_name


PROVIDER = 'codebuddy'
CACHE = 'codebuddy-usage-v1.sqlite'
FILE_DAY = re.compile(r'(\d{4}-\d{2}-\d{2})(?:[-_].+)?\.jsonl\Z')
TOKEN_BUCKETS = ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')


def declared_day(path):
    match = FILE_DAY.fullmatch(path.name)
    if match:
        try:
            return date.fromisoformat(match[1]).isoformat()
        except ValueError:
            pass
    return None


def token_value(value):
    return value if type(value) is int and 0 <= value < 2**53 else None


def measured_tokens(usage):
    if not isinstance(usage, dict):
        return None
    total = token_value(usage.get('total_tokens'))
    if total is not None:
        return total
    counts = [token_value(usage.get(name)) for name in TOKEN_BUCKETS]
    if any(value is not None for value in counts):
        return sum(value or 0 for value in counts)
    return None


def observations(row, file_day):
    if not isinstance(row, dict) or row.get('type') != 'system' or row.get('subtype') != 'usage_update':
        return
    meta = row.get('_meta')
    turn = meta.get('codebuddy.ai/turnUsage') if isinstance(meta, dict) else None
    if not isinstance(turn, dict) or turn.get('version') != 1 or turn.get('scope') != 'turn':
        return
    session = identifier(row.get('session_id'))
    request = identifier(turn.get('requestId'))
    if not session or not request or (row.get('_requestId') not in (None, request)):
        return
    kind = turn.get('kind')
    if kind == 'stage':
        stages = [turn.get('stage')]
    elif kind == 'snapshot' and isinstance(turn.get('stages'), list):
        stages = turn['stages']
    else:
        return
    # Some capture tools add a real timestamp. Prefer the time on an individual
    # stage over the end of the full turn, which can cross midnight.
    explicit_day = day_of(row.get('timestamp'))
    day = explicit_day or file_day
    day_rank = (1 if kind == 'snapshot' else 2) if explicit_day else 0
    for stage in stages:
        if not isinstance(stage, dict) or stage.get('source') != 'model':
            continue
        stage_id = identifier(stage.get('id'))
        tokens = measured_tokens(stage.get('usage'))
        if stage_id and tokens is not None:
            yield (digest(session, request, stage_id), day, day_rank,
                   model_name(stage.get('model')), tokens, kind == 'snapshot')


def store(db, observed, revision):
    event, day, day_rank, model, tokens, finalized = observed
    previous = db.execute('SELECT * FROM stages WHERE event=?', (event,)).fetchone()
    if previous is not None:
        # Keep the first declared date unless an event supplies better timing.
        if day_rank <= previous['day_rank']:
            day, day_rank = previous['day'], previous['day_rank']
        # A finalized stage wins over streamed estimates. For updates at the
        # same stage of finality, use the latest file revision and byte offset.
        old_order = (previous['finalized'], previous['mtime'], previous['file'], previous['position'])
        if (finalized, *revision) < old_order:
            tokens, finalized = previous['tokens'], previous['finalized']
            model = previous['model']
            revision = old_order[1:]
        elif model == '未注明模型':
            model = previous['model']
    db.execute('INSERT OR REPLACE INTO stages VALUES (?,?,?,?,?,?,?,?,?)',
               (event, day, day_rank, model, tokens, finalized, *revision))


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def scan_file(db, key, path, stamp, old):
    file_day = declared_day(path)
    missing_date = bool(old['missing_date']) if old else False
    with path.open('rb') as stream:
        if signature(os.fstat(stream.fileno())) != stamp:
            raise OSError('Export changed before reading')
        offset = 0
        if (old and (old['device'], old['inode']) == stamp[:2] and stamp[2] > old['size']
                and old['offset'] and anchor(stream, old['offset']) == old['anchor']):
            offset = old['offset']
        else:
            missing_date = False
        stream.seek(offset)
        for line in stream:
            end = stream.tell()
            if line.endswith(b'\n'):
                offset = end
            if b'usage_update' not in line:
                continue
            try:
                row = json.loads(line)
            except (UnicodeError, ValueError, RecursionError):
                continue  # Writer may still be finishing the last line.
            for event in observations(row, file_day):
                if event[1] is None:
                    missing_date = True
                else:
                    store(db, event, (stamp[3], key, end))
        marked = anchor(stream, offset)
        if signature(os.fstat(stream.fileno())) != stamp:
            raise OSError('Export changed while reading')
    db.execute('INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?)',
               (key, *stamp, offset, marked, missing_date))
    return missing_date


def collect(home, state, custom_roots=None, *, activity_days=None):
    """Return usage, evidence and issues for user-selected JSONL exports."""
    chosen = custom_roots.get(PROVIDER, ()) if isinstance(custom_roots, dict) else ()
    if isinstance(chosen, (str, os.PathLike)):
        chosen = [chosen]
    paths = set()
    for entry in chosen if isinstance(chosen, (list, tuple, set)) else ():
        if not isinstance(entry, (str, os.PathLike)) or not entry:
            continue
        name = os.fspath(entry)
        path = Path(home)/name[2:] if name.startswith('~/') else Path(name)
        if path.is_absolute() and path.suffix.lower() == '.jsonl' and path.is_file():
            paths.add(path)
    evidence = {PROVIDER: sorted(map(str, paths))} if paths else {}
    issues = set()
    cache = Path(state)/CACHE
    if not paths and not cache.exists():
        return {}, evidence, []
    today = datetime.now(ZONE).date().isoformat()
    daily = {}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        cache.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(cache, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS stages (event BLOB PRIMARY KEY,
                          day TEXT, day_rank INTEGER, model TEXT, tokens INTEGER,
                          finalized INTEGER, mtime INTEGER, file BLOB, position INTEGER) WITHOUT ROWID''')
            db.execute('''CREATE TABLE IF NOT EXISTS files (file BLOB PRIMARY KEY, device INTEGER,
                          inode INTEGER, size INTEGER, mtime INTEGER, offset INTEGER, anchor BLOB,
                          missing_date INTEGER) WITHOUT ROWID''')
            for path in sorted(paths):
                key = digest(str(path))
                db.execute('SAVEPOINT codebuddy_file')
                try:
                    stamp = signature(path.stat())
                    old = db.execute('SELECT * FROM files WHERE file=?', (key,)).fetchone()
                    if old and tuple(old)[1:5] == stamp:
                        missing_date = old['missing_date']
                    else:
                        missing_date = scan_file(db, key, path, stamp, old)
                    if missing_date:
                        issues.add('CodeBuddy · 请为导出文件标注用量日期')
                except OSError:
                    db.execute('ROLLBACK TO codebuddy_file')
                    issues.add('CodeBuddy · 部分用量文件暂时无法读取')
                finally:
                    db.execute('RELEASE codebuddy_file')
            for day, model, tokens in db.execute('''SELECT day,model,SUM(tokens) FROM stages
                                                  WHERE tokens>0 AND day<=? GROUP BY day,model''', (today,)):
                daily.setdefault(day, {})[model] = tokens
            if activity_days is not None:
                latest = db.execute('SELECT MAX(day) FROM stages WHERE day<=?', (today,)).fetchone()[0]
                if latest:
                    activity_days[PROVIDER] = max(latest, activity_days.get(PROVIDER, ''))
    except (OSError, sqlite3.Error):
        issues.add('CodeBuddy · 暂时无法读取本机用量索引')
    return ({PROVIDER: daily} if daily else {}), evidence, sorted(issues)
