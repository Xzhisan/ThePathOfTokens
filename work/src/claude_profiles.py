"""Mac-local Claude configuration hints and incremental, deduplicated usage parts."""
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import stat


def key(root):
    return hashlib.sha256(os.fsencode(root)).digest()


def _safe_local(path, home):
    # Registry entries are hints, not grants to read arbitrary directories.
    if not path.is_absolute() or not path.is_relative_to(home) or '..' in path.parts:
        return False
    relative = path.relative_to(home)
    if relative.parts[:2] in (('Library', 'Mobile Documents'), ('Library', 'CloudStorage')):
        return False
    if any(not c.isprintable() for c in str(path)):
        return False
    try:
        current = home
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                return False
        return path.resolve() == path
    except (OSError, RuntimeError, ValueError):
        return False


def _registry(path, home):
    if not _safe_local(path, home):
        return []
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return []
            data = f.read(512 * 1024 + 1)
            if len(data) > 512 * 1024:
                return []
            value = json.loads(data)
    except (ValueError, RecursionError, OSError):
        return []
    profiles = value.get('profiles') if isinstance(value, dict) else None
    return profiles[:64] if isinstance(profiles, list) else []


def suggestions(home):
    """Check directory metadata only. Never enumerate or open a suggested log."""
    home = Path(home).resolve()
    configs = {home/'.config'}
    xdg = os.environ.get('XDG_CONFIG_HOME')
    if xdg and Path(xdg).is_absolute():
        configs.add(Path(xdg))
    proposed = {home/'.claude-max/projects': 'max'}
    for base in sorted(configs):
        for profile in _registry(base/'claude-multiprofile/profiles.json', home):
            code = profile.get('code') if isinstance(profile, dict) else None
            location = code.get('configDir') if isinstance(code, dict) else None
            if (not isinstance(location, str) or len(location) > 2048 or '\0' in location
                    or not location.startswith(('/', '~/'))):
                continue
            folder = home/location[2:] if location.startswith('~/') else Path(location)
            if folder == home or not folder.is_relative_to(home):
                continue
            name = profile.get('name')
            if not (isinstance(name, str) and 1 <= len(name) <= 48
                    and all(c.isalnum() or c in '-_.' for c in name)):
                name = '独立配置'
            proposed[folder/'projects'] = name
    result = {}
    for path, name in proposed.items():
        try:
            if _safe_local(path, home) and path.is_dir():
                result[path] = name
        except (OSError, ValueError, UnicodeError):
            continue
    return result


def prepare(db):
    # Keep the original tables and their column order compatible with older apps.
    db.execute('''CREATE TABLE IF NOT EXISTS claude_scanned (
        file BLOB PRIMARY KEY, size INTEGER, mtime INTEGER) WITHOUT ROWID''')
    db.execute('''CREATE TABLE IF NOT EXISTS claude_parts (
        file BLOB,event BLOB,origin BLOB,fresh INTEGER,created INTEGER,cached INTEGER,output INTEGER,
        PRIMARY KEY(file,event)) WITHOUT ROWID''')
    db.execute('''CREATE TABLE IF NOT EXISTS claude_daily (
        origin BLOB, day TEXT, fresh INTEGER, created INTEGER, cached INTEGER, output INTEGER,
        PRIMARY KEY(origin,day)) WITHOUT ROWID''')
    return dict((k,(size,stamp)) for k,size,stamp in db.execute('SELECT file,size,mtime FROM claude_scanned'))


def allocation(db, event):
    # Match the exact events_identity winner used by the native summary. An
    # event mirrored across two profiles counts once, without guessing its owner.
    rows = db.execute('''SELECT e.day,e.tokens,p.origin,p.fresh,p.created,p.cached,p.output
        FROM events e LEFT JOIN claude_parts p ON p.file=e.file AND p.event=e.event
        WHERE e.provider='claude' AND e.event=?
        ORDER BY e.revision DESC,e.tokens DESC,e.day,e.model,e.file''',(event,))
    first = rows.fetchone()
    if not first or first[2] is None or sum(first[3:]) != first[1]:
        return None
    origin = b'' if any(r[2] != first[2] for r in rows) else first[2]
    return (origin,first[0],*first[3:])


def record(db, file, event, day, model, tokens, parts, origin, previous):
    # Also populate detail when upgrading an unchanged legacy event. Never
    # overwrite the parts of a more complete assistant message with a fragment.
    db.execute('''INSERT OR REPLACE INTO claude_parts
            SELECT file,event,?,?,?,?,? FROM events
            WHERE file=? AND event=? AND day=? AND model=? AND tokens=?''',
            (origin,*parts,file,event,day,model,tokens))
    current = allocation(db,event)
    if current == previous:
        return
    for sign,values in ((-1,previous),(1,current)):
        if values is None:
            continue
        db.execute('''INSERT INTO claude_daily VALUES(?,?,?,?,?,?) ON CONFLICT(origin,day)
            DO UPDATE SET fresh=fresh+excluded.fresh,created=created+excluded.created,
                          cached=cached+excluded.cached,output=output+excluded.output''',
            (*values[:2],*(sign*v for v in values[2:])))


def describe(home, enabled, candidates, members, indexed, daily, native, today):
    """Return local-only directory diagnostics and the existing 3-part daily format."""
    locations = {}
    known = {}
    for path in sorted(set(enabled) | set(candidates),key=str):
        included = path in enabled
        if not included and any(parent in enabled for parent in path.parents):
            continue
        if path == Path(home).resolve()/'.claude/projects':
            title = '默认配置' + (' · 与 ' + candidates[path] + ' 共用' if path in candidates else '')
        else:
            title = candidates.get(path) or (path.parent.name if path.name=='projects' else path.name)
        ident = key(path)
        if included:
            known[ident] = path
        files = members.get(ident,set())
        locations[ident] = dict(name=title, path=str(path), enabled=included, files=len(files),
                                indexed=len(files & indexed), parts=[0]*4, total=0, today=0)
    unknown = dict(name='共享或来源未确认', enabled=False, files=0, indexed=0, parts=[0]*4, total=0, today=0)

    def add(row,day,amount,parts):
        row['total'] += amount
        row['today'] += amount if day == today else 0
        row['parts'] = [a+b for a,b in zip(row['parts'],parts)]
        row['lastDay'] = max(row.get('lastDay',''),day)

    by_day = defaultdict(list)
    for origin,day,*parts in daily:
        if min(parts) >= 0 and sum(parts):
            by_day[day].append((origin,parts))
    split = {}
    for day,models in native.items():
        total = sum(models.values())
        buckets = by_day.get(day,[])
        amount = sum(sum(values) for _,values in buckets)
        if amount > total:
            # A rollback or incomplete migration must not manufacture a breakdown.
            buckets, amount = [], 0
        if amount:
            detail = [0,0,0]
            for origin,parts in buckets:
                add(locations[origin] if origin in known else unknown,day,sum(parts),parts)
                # The original clients have three slots. Writes are input, not cache hits.
                detail[0] += parts[0]+parts[1]
                detail[1] += parts[2]
                detail[2] += parts[3]
            split[day] = detail
        if total > amount:
            add(unknown,day,total-amount,[0]*4)
    rows = list(locations.values())
    if unknown['total']:
        rows.append(unknown)
    return dict(locations=rows,parts=split)
