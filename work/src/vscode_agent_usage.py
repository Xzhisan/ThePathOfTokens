"""Retain dated request usage from Cline and its VS Code extension relatives."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from local_usage import ZONE, count, day_of, digest, identifier, model_name


EXTENSIONS = {
    'cline': ('saoudrizwan.claude-dev',),
    'roocode': ('rooveterinaryinc.roo-cline', 'roovscode.roo-cline'),
    'kilocode': ('kilocode.kilo-code', 'kilo-code.kilo-code'),
}
LABELS = {'cline': 'Cline', 'roocode': 'Roo Code', 'kilocode': 'Kilo Code'}
EDITORS = ('Code', 'Code - Insiders', 'Code - OSS', 'VSCodium', 'Cursor', 'Windsurf', 'Windsurf - Next')
UNKNOWN = '未注明模型'
MAX_LOG_BYTES = 64 * 1024 * 1024


def request_day(stamp):
    if type(stamp) is not int:
        return day_of(stamp)
    try:
        return datetime.fromtimestamp(stamp / 1000, ZONE).date().isoformat() if stamp > 0 else None
    except (ValueError, OverflowError, OSError):
        return None


def object_value(value):
    return value if isinstance(value, dict) else {}


def read_json(path):
    # Keep oversized or partially written sessions retryable.
    with path.open('rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        if size > MAX_LOG_BYTES:
            raise ValueError('session too large')
        content = stream.read(size + 1)
        if len(content) != size:
            raise OSError('session changed while reading')
    return json.loads(content.decode('utf-8-sig'))


def legacy_requests(doc, session, today):
    if not isinstance(doc, list):
        raise ValueError('unrecognized task log')

    requests = {}
    activity = ''
    pending = None
    for row in doc:
        if not isinstance(row, dict):
            continue
        kind = row.get('say') or row.get('entry_type') or row.get('type')
        stamp = row.get('ts')
        day = request_day(stamp)
        if kind in ('user_feedback', 'task') and day and day <= today and row.get('text') and not row.get('partial'):
            activity = max(activity, day)
        if kind not in ('api_req_started', 'api_req_finished') or row.get('partial'):
            continue
        try:
            usage = object_value(json.loads(row.get('text') or '{}'))
        except (ValueError, TypeError, RecursionError):
            usage = {}
        if kind == 'api_req_started':
            pending = stamp if day else None
            if pending is not None:
                requests.setdefault(pending, {}).update(usage)
        elif pending is not None:
            # Older extensions wrote measurements to a separate finish row.
            requests[pending].update(usage)
            pending = None

    records = []
    for stamp, usage in requests.items():
        # The legacy UI uses disjoint cache, uncached prompt and output buckets.
        total = sum(count(usage.get(key)) for key in ('tokensIn', 'tokensOut', 'cacheReads', 'cacheWrites'))
        if total:
            model = model_name(usage.get('modelId') or object_value(usage.get('modelInfo')).get('id'))
            records.append((digest('editor', session, stamp), request_day(stamp), model, total))
    return activity, records


def cline_requests(doc, manifest, today):
    if not isinstance(doc, dict) or doc.get('version') != 1 or not isinstance(doc.get('messages'), list):
        raise ValueError('unrecognized Cline session')
    session = identifier(doc.get('sessionId'))
    if not session:
        raise ValueError('missing Cline session ID')
    metadata = object_value(object_value(manifest).get('metadata'))
    migrated = metadata.get('legacyTask') is True or metadata.get('migratedFromLegacyTask') is True
    first_measurement = True
    activity = ''
    records = []
    for row in doc['messages']:
        if not isinstance(row, dict) or row.get('role') not in ('user', 'assistant'):
            continue
        day = request_day(row.get('ts'))
        if day and day <= today and row.get('content'):
            activity = max(activity, day)
        if row['role'] != 'assistant' or not isinstance(row.get('metrics'), dict):
            continue
        model_info = object_value(row.get('modelInfo'))
        # Cline's legacy-resume converter places a task rollup on the first
        # inherited metric row. The dated requests still live in the old UI log.
        inherited = first_measurement and migrated and model_info.get('provider') in (None, 'unknown')
        first_measurement = False
        event = identifier(row.get('id'))
        metrics = row['metrics']
        # SDK inputTokens already includes the two cache breakdowns.
        total = count(metrics.get('inputTokens')) + count(metrics.get('outputTokens'))
        if not inherited and total and event and day:
            records.append((digest('sdk', session, event), day, model_name(model_info.get('id')), total))
    return activity, records


def named_folders(root):
    try:
        return [item for item in root.iterdir() if item.is_dir()]
    except (FileNotFoundError, NotADirectoryError):
        return []


def task_logs(provider, root):
    files = []
    if (root/'ui_messages.json').is_file():
        files.append(root/'ui_messages.json')
    tasks = root/'tasks' if (root/'tasks').is_dir() else root
    files.extend(task/'ui_messages.json' for task in named_folders(tasks) if (task/'ui_messages.json').is_file())
    if provider == 'cline':
        sessions = root/'sessions' if (root/'sessions').is_dir() else root
        for folder in [sessions, *named_folders(sessions)]:
            path = folder/(folder.name + '.messages.json')
            if path.is_file():
                files.append(path)
    return files


def session_files(provider, root):
    if root.is_file():
        return [root] if (root.name == 'ui_messages.json' or
                          (provider == 'cline' and root.name.endswith('.messages.json'))) else []
    folders = [root/'User/globalStorage', root/'globalStorage']
    if root.name == 'globalStorage':
        folders.append(root)
    roots = [root]
    if provider == 'cline' and (root/'data').is_dir():
        roots.append(root/'data')
    for folder in folders:
        roots.extend(path for path in named_folders(folder) if path.name.casefold() in EXTENSIONS[provider])
    return [path for base in roots for path in task_logs(provider, base)]


def extension_roots(home, issues):
    providers = {name: set() for name in EXTENSIONS}
    hosts = [home/'Library/Application Support'/editor/'User' for editor in EDITORS]
    hosts.extend(home/name/'data/User' for name in ('.vscode-server', '.vscode-server-insiders'))
    for host in hosts:
        try:
            profiles = [host, *named_folders(host/'profiles')]
            for profile in profiles:
                for folder in named_folders(profile/'globalStorage'):
                    for provider, extensions in EXTENSIONS.items():
                        if folder.name.casefold() in extensions:
                            providers[provider].add(folder)
        except OSError:
            issues.add('VS Code · 部分扩展目录暂时无法读取')
    return providers


def discover(home, custom, issues):
    roots = extension_roots(home, issues)
    roots['cline'].update([home/'.cline', home/'.cline/data'])
    roots['kilocode'].update([home/'.kilocode/cli/global', home/'.kilocode/globalStorage'])
    for variable, suffix in (('CLINE_DIR','data'), ('CLINE_DATA_DIR',''), ('CLINE_SESSION_DATA_DIR','')):
        configured = os.environ.get(variable)
        if configured and Path(configured).is_absolute():
            roots['cline'].add(Path(configured)/suffix)

    home_root = home.resolve()
    files = {}
    evidence = {}
    for provider, paths in roots.items():
        selected = custom.get(provider, ())
        if isinstance(selected, (str, os.PathLike)):
            selected = [selected]
        if isinstance(selected, (list, tuple, set)):
            paths.update(Path(path).expanduser() for path in selected if isinstance(path, (str, os.PathLike)) and path)
        for path in sorted(paths):
            try:
                root = path.resolve()
                if root in (home_root, Path('/')):
                    continue
                found = session_files(provider, root)
                for file in found:
                    resolved = file.resolve()
                    files[digest(provider, resolved)] = (provider, resolved)
                if found or root.name.casefold() in EXTENSIONS[provider]:
                    evidence.setdefault(provider, set()).add(str(root))
            except (OSError, RuntimeError):
                issues.add(LABELS[provider] + ' · 部分会话目录暂时无法读取')
    return files, {provider: sorted(paths) for provider, paths in evidence.items()}


def file_stamp(path):
    info = path.stat()
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def scan_file(db, key, provider, path, previous_stamp, today):
    primary_stamp = file_stamp(path)
    modern = path.name.endswith('.messages.json')
    manifest = path.with_name(path.name.removesuffix('.messages.json') + '.json') if modern else None
    metadata_stamp = file_stamp(manifest) if manifest is not None and manifest.is_file() else ()
    stamp = digest(*primary_stamp, *metadata_stamp)
    if stamp == previous_stamp:
        return
    doc = read_json(path)
    if modern:
        activity, records = cline_requests(doc, read_json(manifest) if metadata_stamp else {}, today)
    else:
        activity, records = legacy_requests(doc, path.parent.name, today)
    if file_stamp(path) != primary_stamp or (metadata_stamp and file_stamp(manifest) != metadata_stamp):
        raise OSError('session changed while reading')
    db.executemany('''INSERT INTO events VALUES (?,?,?,?,?,?) ON CONFLICT(provider,event) DO UPDATE SET
        day=excluded.day,
        model=CASE WHEN excluded.model=? THEN events.model ELSE excluded.model END,
        tokens=excluded.tokens,revision=MAX(events.revision,excluded.revision)
        WHERE excluded.revision > events.revision OR (excluded.revision=events.revision AND excluded.tokens>events.tokens)
        OR (excluded.tokens=events.tokens AND events.model=? AND excluded.model!=?)''',
        ((provider, event, day, model, total, primary_stamp[3], UNKNOWN, UNKNOWN, UNKNOWN)
         for event, day, model, total in records if day <= today))
    db.execute('''INSERT INTO files VALUES (?,?,?,?) ON CONFLICT(file) DO UPDATE SET
        stamp=excluded.stamp,activity=MAX(excluded.activity,files.activity)''', (key, provider, stamp, activity))


def collect(home, state, custom_roots=None, *, activity_days=None):
    """Return daily model counts, verified local paths and any scan issues."""
    issues = set()
    home = Path(home)
    custom = custom_roots if isinstance(custom_roots, dict) else {}
    files, evidence = discover(home, custom, issues)
    cache = Path(state)/'vscode-agent-usage-v1.sqlite'
    if not files and not cache.exists():
        return {}, evidence, sorted(issues)
    totals = {}
    latest = {}
    today = datetime.now(ZONE).date().isoformat()
    try:
        cache.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        if not cache.exists():
            cache.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(cache, timeout=5)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS files (
                file BLOB PRIMARY KEY,provider TEXT,stamp BLOB,activity TEXT) WITHOUT ROWID''')
            db.execute('''CREATE TABLE IF NOT EXISTS events (
                provider TEXT,event BLOB,day TEXT,model TEXT,tokens INTEGER,revision INTEGER,
                PRIMARY KEY(provider,event)) WITHOUT ROWID''')
            existing = dict(db.execute('SELECT file,stamp FROM files'))
            for key, (provider, path) in files.items():
                try:
                    scan_file(db, key, provider, path, existing.get(key), today)
                except (OSError, ValueError, OverflowError, RecursionError):
                    issues.add(LABELS[provider] + ' · 部分会话记录待重新读取')
            for provider, day, model, amount in db.execute('''SELECT provider,day,model,SUM(tokens)
                    FROM events GROUP BY provider,day,model'''):
                totals.setdefault(provider, {}).setdefault(day, {})[model] = amount
                latest[provider] = max(latest.get(provider, ''), day)
            if activity_days is not None:
                for provider, day in db.execute("SELECT provider,MAX(activity) FROM files WHERE activity>'' GROUP BY provider"):
                    latest[provider] = max(latest.get(provider, ''), day)
    except (OSError, sqlite3.Error):
        issues.add('VS Code · 本机会话索引暂时无法读取')
    if activity_days is not None:
        activity_days.update(latest)
    return totals, evidence, sorted(issues)
