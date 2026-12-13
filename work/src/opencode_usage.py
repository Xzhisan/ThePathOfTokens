"""Read OpenCode and Kilo session usage from their local, read-only stores."""

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from local_usage import ZONE, count, digest, identifier, model_name

CACHE = 'opencode-usage-v1.sqlite'
SOURCES = {
    'opencode': ('opencode', 'OPENCODE_DB', 'OpenCode'),
    'kilocode': ('kilo', 'KILO_DB', 'Kilo Code'),
}
PART_ID = re.compile(r'prt_([0-9a-f]{12})[A-Za-z0-9]*\Z')
DATA_ERROR = (OSError, ValueError, sqlite3.Error, RecursionError)
UNKNOWN_MODEL = model_name(None)


def date_key(millis):
    if type(millis) is not int or millis <= 0:
        return None
    try:
        return datetime.fromtimestamp(millis / 1000, ZONE).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def usage_total(tokens):
    if not isinstance(tokens, dict):
        return 0
    cache = tokens.get('cache')
    cache = cache if isinstance(cache, dict) else {}
    # OpenCode and Kilo remove cache hits/writes from input, and reasoning
    # from output. Their historical provider totals may include overlaps.
    parts = sum(count(tokens.get(key)) for key in ('input', 'output', 'reasoning'))
    parts += count(cache.get('read')) + count(cache.get('write'))
    return parts or count(tokens.get('total'))


def model_from(row):
    if not isinstance(row, dict):
        return UNKNOWN_MODEL
    return model_name(row.get('modelID', row.get('id')))


def json_dict(value):
    if not isinstance(value, (str, bytes)):
        return {}
    obj = json.loads(value)
    return obj if isinstance(obj, dict) else {}


def stores(home, custom, provider):
    directory, variable, _ = SOURCES[provider]
    bases = [home / '.local/share' / directory, home / 'Library/Application Support' / directory]
    xdg = os.environ.get('XDG_DATA_HOME')
    if xdg and Path(xdg).is_absolute():
        bases.append(Path(xdg) / directory)
    override = os.environ.get(variable)
    extra = custom.get(provider, [])
    if isinstance(extra, (str, os.PathLike)):
        extra = [extra]
    extra = [Path(p).expanduser() for p in extra if isinstance(p, (str, os.PathLike)) and p] if isinstance(extra, (list, tuple, set)) else []
    databases, legacy = set(), set()
    if override and override != ':memory:':
        path = Path(override).expanduser()
        databases.update([path] if path.is_absolute() else [base/path for base in bases])
    for base in [*bases, *extra]:
        if base.is_file() and base.suffix in ('.db', '.sqlite', '.sqlite3'):
            databases.add(base)
        elif base.is_dir():
            databases.update([base/(directory + '.db'), *base.glob(directory + '-*.db')])
            legacy.update([base/'storage/message', base/'storage/session/message', base/'message'])
            if base.name == 'message':
                legacy.add(base)
    return (sorted({p.resolve() for p in databases if p.is_file()}),
            sorted({p.resolve() for p in legacy if p.is_dir()}))


def signature(*paths):
    values = []
    for path in paths:
        try:
            st = path.stat()
            values.append((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size))
        except FileNotFoundError:
            values.append(None)
    return digest(*values)


class Index:
    def __init__(self, database, provider):
        self.db = database
        self.provider = provider

    def changed(self, path, stamp):
        row = self.db.execute(
            'SELECT stamp FROM sources WHERE provider=? AND key=?',
            (self.provider, digest(path))).fetchone()
        return row != (stamp,)

    def scanned(self, path, stamp):
        self.db.execute('INSERT OR REPLACE INTO sources VALUES (?,?,?)',
                        (self.provider, digest(path), stamp))

    def observe(self, day):
        if day:
            self.db.execute('INSERT OR IGNORE INTO activity VALUES (?,?)', (self.provider, day))

    def record(self, group, event, quality, day, model, amount):
        if not day or not amount:
            return
        self.observe(day)
        self.db.execute(
            'INSERT INTO usage VALUES (?,?,?,?,?,?,?) '
            'ON CONFLICT(provider, event) DO UPDATE SET '
            ' day=excluded.day, model=excluded.model, amount=excluded.amount '
            'WHERE usage.quality <= excluded.quality',
            (self.provider, digest(group), digest(event), quality, day, model, amount))

    def message(self, key, role, millis, model, total):
        day = date_key(millis)
        if role in ('assistant', 'user'):
            self.observe(day)
        if role == 'assistant':
            self.record(key, ('message', key), 1, day, model, total)

    def part(self, key, step, started, model, total, stored=None):
        # The old JSON part schema has no time field. Native ascending IDs encode
        # the original date, which survives a legacy-to-SQLite import.
        native = PART_ID.fullmatch(step) if isinstance(step, str) else None
        reported = int(native[1],16) // 0x1000 if native else stored
        # A V1 fork copies timestamps but assigns new IDs to old parts. Keep the
        # originating date if the storage time is far outside the invocation.
        matching = type(reported) is int and type(started) is int and 0 <= reported-started < 86400000
        self.record(key, ('part', step), 2, date_key(reported if matching else started), model, total)


def has_table(db, table, required):
    if not db.execute('SELECT 1 FROM sqlite_master WHERE name=? AND type=?', (table, 'table')).fetchone():
        return False
    # Only fixed table names from this module reach the pragma.
    return required.issubset({row[1] for row in db.execute(f'PRAGMA table_info({table})')})


def projected_messages(db, index, table, role, model):
    """Project only accounting fields into Python. Prompt/response data stays in SQLite."""
    usage = "json_extract(data, '$.tokens')"
    if index.provider == 'kilocode' and table == 'message':
        # The official VS Code migration replays old conversations with a legacy
        # provider/model and zero usage. The extension's task log owns that usage.
        usage = ("CASE WHEN json_extract(data, '$.providerID')='legacy' "
                 "AND json_extract(data, '$.modelID')='legacy' THEN NULL ELSE " + usage + " END")
    sql = f'''
        SELECT id, {role}, coalesce(json_extract(data, '$.time.created'), time_created),
               {model}, {usage}
        FROM {table}
        WHERE CASE WHEN json_valid(data) THEN {role} IN ('user', 'assistant') ELSE 0 END
    '''
    for key, kind, millis, model_id, tokens in db.execute(sql):
        if identifier(key):
            index.message(key, kind, millis, model_name(model_id), usage_total(json_dict(tokens)))


def v1_parts(db, index):
    sql = '''
        SELECT m.id, p.id, coalesce(json_extract(m.data, '$.time.created'), m.time_created),
               json_extract(m.data, '$.modelID'), p.time_created,
               json_extract(p.data, '$.tokens')
        FROM part p JOIN message m ON m.id = p.message_id
        WHERE CASE WHEN json_valid(p.data) AND json_valid(m.data)
                   THEN json_extract(p.data, '$.type') = 'step-finish'
                        AND json_extract(m.data, '$.role') = 'assistant' ELSE 0 END
    '''
    for key, step, millis, model, stored, tokens in db.execute(sql):
        if identifier(key) and identifier(step):
            index.part(key, step, millis, model_name(model), usage_total(json_dict(tokens)), stored)


# Current OpenCode persists durable v2 events alongside possible V1/Migration
# projections. Older dual-written session.next events lack the same message ID
# and are skipped because their verified V1 counterparts account for the usage.
V2_TYPES = ('session.step.started', 'session.step.ended', 'session.step.failed',
            'session.usage.recorded', 'session.model.selected', 'session.created')


def v2_events(db, index):
    names = [name for kind in V2_TYPES for name in (kind, kind + '.1')]
    marks = ','.join('?' for _ in names)
    sql = f'''
        SELECT id, aggregate_id, created, type,
               json_extract(data, '$.assistantMessageID'), json_extract(data, '$.model'),
               json_extract(data, '$.tokens')
        FROM event WHERE type IN ({marks}) AND json_valid(data)
        ORDER BY aggregate_id, seq
    '''
    current, active_model = None, UNKNOWN_MODEL
    models = {}
    for event, session, created, kind, message, model_json, tokens_json in db.execute(sql, names):
        if session != current:
            current, active_model = session, UNKNOWN_MODEL
            models.clear()
        kind = kind[:-2] if kind.endswith('.1') else kind
        if kind in ('session.created', 'session.model.selected', 'session.step.started'):
            model = model_from(json_dict(model_json))
            if model != UNKNOWN_MODEL:
                active_model = model
            if kind == 'session.step.started' and identifier(message):
                index.observe(date_key(created))
                models[message] = model
            continue
        if identifier(event) and (identifier(message) or kind == 'session.usage.recorded'):
            model = models.pop(message, active_model) if message else UNKNOWN_MODEL
            index.record(message or event, ('v2', event), 3, date_key(created), model, usage_total(json_dict(tokens_json)))


def read_database(path, index):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')  # Match message metadata and step usage within one read snapshot.
        fields = {'id', 'time_created', 'data'}
        have_v1 = has_table(db, 'message', fields)
        have_v2 = has_table(db, 'session_message', fields | {'type'})
        have_events = has_table(db, 'event', {'id', 'aggregate_id', 'seq', 'created', 'type', 'data'})
        if not (have_v1 or have_v2 or have_events):
            return False
        if have_v1:
            projected_messages(db, index, 'message', "json_extract(data, '$.role')", "json_extract(data, '$.modelID')")
            if has_table(db, 'part', fields | {'message_id'}):
                v1_parts(db, index)
        if have_v2:
            projected_messages(db, index, 'session_message', 'type', "json_extract(data, '$.model.id')")
        if have_events:
            v2_events(db, index)
        return True


def parts_of(path):
    part_dir = path.parents[2]/'part'
    result = sorted((part_dir/path.stem).glob('*.json'))
    if path.parents[2].name == 'session':
        result.extend(sorted((part_dir/path.parent.name/path.stem).glob('*.json')))
    return result


def read_legacy(path, parts, index):
    message = json_dict(path.read_bytes())
    key = identifier(message.get('id'))
    role = message.get('role')
    dates = message.get('time')
    if not key or role not in ('user', 'assistant') or not isinstance(dates, dict):
        return
    millis, model = dates.get('created'), model_name(message.get('modelID'))
    index.message(key, role, millis, model, usage_total(message.get('tokens')))
    if role != 'assistant':
        return
    for entry in parts:
        part = json_dict(entry.read_bytes())
        step = identifier(part.get('id'))
        if step and part.get('type') == 'step-finish' and part.get('messageID') == key:
            index.part(key, step, millis, model, usage_total(part.get('tokens')))


def new_index(state):
    state.mkdir(parents=True, exist_ok=True)
    path = state/CACHE
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    db = sqlite3.connect(path, timeout=3)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS sources(
            provider TEXT, key BLOB, stamp BLOB, PRIMARY KEY(provider,key)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS activity(
            provider TEXT, day TEXT, PRIMARY KEY(provider,day)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS usage(
            provider TEXT, grp BLOB, event BLOB, quality INTEGER, day TEXT, model TEXT,
            amount INTEGER, PRIMARY KEY(provider,event)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS usage_group ON usage(provider,grp,quality);
    ''')
    return db


def collect(home, state, custom=None, *, activity_days=None):
    """Return per-agent models per UTC+8 day, discovered locations, and issues."""
    home, state, custom = Path(home), Path(state), custom or {}
    known, issues = {}, set()
    for provider, (_, _, title) in SOURCES.items():
        try:
            known[provider] = stores(home, custom, provider)
        except OSError:
            issues.add(title+' · 会话目录暂时无法读取')
    if not any(paths or roots for paths, roots in known.values()) and not (state/CACHE).is_file():
        return {}, {}, sorted(issues)
    usage, evidence = {}, {}
    with closing(new_index(state)) as db, db:
        for provider, (databases, roots) in known.items():
            index = Index(db, provider)
            for path in databases:
                evidence.setdefault(provider, []).append(str(path))
                try:
                    stamp = signature(path, path.with_name(path.name+'-wal'))
                    if not index.changed(path, stamp):
                        continue
                    if read_database(path, index):
                        index.scanned(path, stamp)
                    else:
                        issues.add(SOURCES[provider][2]+' · 未识别的会话数据库')
                except DATA_ERROR:
                    issues.add(SOURCES[provider][2]+' · 会话数据库暂时无法读取')
            for root in roots:
                found = False
                for path in sorted(root.glob('*/*.json')):
                    found = True
                    try:
                        parts = parts_of(path)
                        stamp = signature(path, *parts)
                        if index.changed(path, stamp):
                            read_legacy(path, parts, index)
                            index.scanned(path, stamp)
                    except DATA_ERROR:
                        issues.add(SOURCES[provider][2]+' · 部分历史会话暂时无法读取')
                if found:
                    evidence.setdefault(provider, []).append(str(root))
        # Preserve retained entries across log deletion, profile relocation and
        # upgrades. A lower-fidelity message summary never adds to its steps.
        for provider, day, model, total in db.execute('''
            SELECT u.provider, u.day, u.model, SUM(u.amount) FROM usage u
            WHERE NOT EXISTS (
                SELECT 1 FROM usage v
                WHERE v.provider=u.provider AND v.grp=u.grp AND v.quality>u.quality
            ) GROUP BY u.provider,u.day,u.model
        '''):
            usage.setdefault(provider, {}).setdefault(day, {})[model] = total
        if activity_days is not None:
            for provider, day in db.execute('SELECT provider,MAX(day) FROM activity GROUP BY provider'):
                activity_days[provider] = max(day, activity_days.get(provider,''))
    return usage, evidence, sorted(issues)
