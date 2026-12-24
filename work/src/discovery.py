"""Locate supported records without enumerating unrelated user directories."""
import hashlib
import json
import os
import pwd
import shutil
from pathlib import Path

from providers import PROVIDERS, atomic_import


def paths_for(value, home):
    if not isinstance(value, list):
        return []
    paths = []
    for entry in value:
        if not isinstance(entry, str) or not entry.strip() or '\x00' in entry:
            continue
        if entry == '~' or entry.startswith('~/'):
            entry = str(home / entry[2:])
        path = Path(entry)
        if path.is_absolute():
            try:
                paths.append(path.resolve())
            except (OSError, RuntimeError):
                continue
    return list(dict.fromkeys(paths))


def read_config(path, default):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return default


def remembered_roots(home, state):
    """Keep only verified environment-supplied tool paths for later Finder/launchd runs."""
    cache = state/'environment-roots.json'
    saved = read_config(cache,{})
    if not isinstance(saved,dict):
        saved = {}
    by_provider = {
        'codex': ('CODEX_HOME',), 'claude': ('CLAUDE_CONFIG_DIR', 'XDG_CONFIG_HOME'),
        'gemini': ('GEMINI_CLI_HOME',), 'cline': ('CLINE_DIR', 'CLINE_DATA_DIR', 'CLINE_SESSION_DATA_DIR'),
        'opencode': ('OPENCODE_DB', 'XDG_DATA_HOME/opencode'), 'kilocode': ('KILO_DB', 'XDG_DATA_HOME/kilo')
    }
    known = {}
    for keys in by_provider.values():
        for variable in keys:
            paths = paths_for([saved.get(variable)], home)
            if paths:
                known[variable] = str(paths[0])
    for variable,provider,suffixes in (
            ('CODEX_HOME','codex',('sessions','archived_sessions')),
            ('CLAUDE_CONFIG_DIR','claude',('projects',)),
            ('XDG_CONFIG_HOME','claude',('claude/projects',)),
            ('GEMINI_CLI_HOME','gemini',('.gemini/tmp','tmp'))):
        for root in paths_for([os.environ.get(variable)],home):
            for suffix in suffixes:
                logs = root/suffix
                if not logs.is_dir():
                    continue
                if variable == 'GEMINI_CLI_HOME' and suffix == 'tmp' and root.name != '.gemini':
                    if not any(path.is_dir() for path in logs.glob('*/chats')):
                        continue
                known[variable] = str(root if provider=='codex' else logs)
                break
    for variable in by_provider['cline']:
        for root in paths_for([os.environ.get(variable)], home):
            path = root/'data' if variable == 'CLINE_DIR' else root
            if path.is_dir():
                known[variable] = str(path)
    xdg = next(iter(paths_for([os.environ.get('XDG_DATA_HOME')], home)), None)
    for name, variable in (('opencode','OPENCODE_DB'), ('kilo','KILO_DB')):
        bases = [home/'.local/share'/name, home/'Library/Application Support'/name]
        if xdg is not None and (xdg/name).is_dir():
            bases.append(xdg/name)
            known['XDG_DATA_HOME/'+name] = str(xdg/name)
        setting = os.environ.get(variable)
        if setting and setting != ':memory:' and '\x00' not in setting:
            path = Path(setting)
            candidates = paths_for([setting], home) if path.is_absolute() or setting.startswith('~/') else [base/path for base in bases]
            for candidate in candidates:
                if candidate.is_file():
                    known[variable] = str(candidate.resolve())
                    break
    if known != saved and state.is_dir():
        try:
            atomic_import(cache,known)
        except OSError:
            pass  # Current process can still use the verified locations.
    return {provider:paths_for([known.get(key) for key in keys],home) for provider,keys in by_provider.items()}


class Sources:
    def __init__(self, home, state, native_roots, report_dir):
        config = read_config(state / 'source-paths.json', {})
        self.custom = {p: paths_for(config.get(p), home) for p in PROVIDERS} if isinstance(config, dict) else {}
        remembered = remembered_roots(home,state)
        self.cli_roots = {p:[*self.custom.get(p,[]),*remembered[p]] for p in ('claude','gemini')}
        self.agent_roots = self.custom | {
            p:[*self.custom.get(p,[]),*remembered[p]] for p in ('cline','opencode','kilocode')
        }
        self.paths = {}
        self.roots = []
        self.codex_homes = []
        self.reports = []
        self.ides = {'cursor': [], 'devin': []}
        self.imports = {}
        self.clis = {}
        self.remote = set()
        self.desktop_logs = home / 'Library/Logs/com.openai.codex'

        def evidence(provider, path):
            self.paths.setdefault(provider, []).append(str(path))

        for source, root in native_roots:
            if root.is_dir():
                self.roots.append((source, root))
                evidence('codex' if source == 'codex' else 'anti', root)
        default_home = home / '.codex'
        env = paths_for([os.environ.get('CODEX_HOME')], home)
        legacy = paths_for(read_config(state/'codex-homes.json', []), home)
        for path in dict.fromkeys([*env, default_home, *legacy, *self.custom.get('codex', []), *remembered['codex']]):
            root = path.parent if path.name in ('sessions', 'archived_sessions') else path
            if not root.is_dir():
                continue
            if any((root / name).exists() for name in (
                    'sessions', 'archived_sessions', 'auth.json', 'session_index.jsonl', 'sqlite/codex.db',
                    'log', 'logs', 'config.toml', 'logs_1.sqlite', 'logs_2.sqlite')):
                self.codex_homes.append(root)
                evidence('codex', root)
                self.roots.extend(('codex', root/name) for name in ('sessions','archived_sessions') if (root/name).is_dir())
        if self.desktop_logs.is_dir():
            evidence('codex', self.desktop_logs)

        def report(path):
            if path.is_file() and path not in self.reports:
                self.reports.append(path)
        for path in [report_dir/'index.html', home/'Desktop/Antigravity Token 统计.html', report_dir/'latest_stats.json']:
            report(path)
        for path in self.custom.get('anti', []):
            if path.is_file():
                if path.suffix.lower() in ('.html', '.htm') or path.name == 'latest_stats.json':
                    report(path)
                continue
            if not path.is_dir():
                continue
            for data in (path, path/'antigravity', path/'antigravity-cli', path/'antigravity-ide'):
                root = data if data.name == 'brain' else data/'brain'
                if root.is_dir():
                    name = root.parent.name.lower()
                    source = 'ide' if name.endswith('-ide') else 'cli' if name.endswith('-cli') else 'app'
                    self.roots.append((source, root))
                    evidence('anti', root)
            for directory in (path, path/'scratch/antigravity-token-stats'):
                report(directory/'index.html')
                report(directory/'latest_stats.json')

        # Installation is evidence of availability, never evidence of billed tokens.
        apps = {'codex':('Codex',), 'anti':('Antigravity','Antigravity IDE'), 'cursor':('Cursor',),
                'devin':('Devin','Windsurf','Windsurf - Next'), 'claude':('Claude',), 'gemini':('Gemini',), 'kimi':('Kimi',)}
        local_user = home == Path(pwd.getpwuid(os.getuid()).pw_dir)
        app_folders = [home/'Applications'] + ([Path('/Applications')] if local_user else [])
        for provider, names in apps.items():
            for directory in app_folders:
                for name in names:
                    app = directory/(name+'.app')
                    if (app/'Contents/Info.plist').is_file():
                        evidence(provider, app)
        # A desktop clone is installation evidence only. Never use it as a log root.
        clones = home/'Library/Application Support/claude-multiprofile/apps'
        try:
            if clones.is_dir() and clones.resolve() == home.resolve()/clones.relative_to(home):
                for app in sorted(clones.glob('Claude *.app')):
                    if not app.is_symlink() and (app/'Contents/Info.plist').is_file():
                        evidence('claude',app)
        except (OSError, RuntimeError):
            pass
        local_context = {'codex':bool(self.codex_homes or any(s=='codex' for s,_ in self.roots)),
                         'anti':any(s in ('app','cli','ide') for s,_ in self.roots)
                                or (home/'.gemini/antigravity-cli').is_dir()}
        for provider, program in [('codex','codex'), ('anti','agy'), ('claude','claude'), ('gemini','gemini'), ('cursor','cursor-agent')]:
            paths = [home/'.local/bin'/program]
            if local_user:
                found = shutil.which(program)
                if found:
                    paths.append(Path(found))
                paths.extend(Path(directory)/program for directory in ('/opt/homebrew/bin','/usr/local/bin'))
            for path in paths:
                if path.is_file() and os.access(path, os.X_OK):
                    self.clis[provider] = path
                    if local_context.get(provider):
                        self.remote.add(provider)
                    evidence(provider, path)
                    break

        # Inspect known IDE profile stores without traversing user workspaces.
        config_root = next(iter(paths_for([os.environ.get('XDG_CONFIG_HOME')],home)),home/'.config')
        for provider,names in [('cursor',('Cursor',)),('devin',('Devin','Windsurf','Windsurf - Next'))]:
            bases = [directory/name for directory in (home/'Library/Application Support',config_root) for name in names]
            filenames = ('state.vscdb','state.vscdb.backup') if provider=='devin' else ('state.vscdb',)
            found = set()
            for base in dict.fromkeys([*bases,*self.custom.get(provider,[])]):
                if base.is_file() and base.name in filenames:
                    candidates = [base]
                elif base.is_dir():
                    scope = base/'User' if (base/'User').is_dir() else base
                    folders = [base,scope/'globalStorage']
                    profiles = scope if scope.name=='profiles' else scope/'profiles'
                    if profiles.is_dir():
                        folders.extend(sorted(profiles.glob('*/globalStorage')))
                    candidates = (folder/name for folder in folders for name in filenames)
                else:
                    continue
                for candidate in candidates:
                    if candidate.is_file():
                        path = candidate.resolve()
                        if path not in found:
                            found.add(path)
                            self.ides[provider].append(path)
                            evidence(provider,path)
        for provider, entries in self.custom.items():
            for path in entries:
                # A directory explicitly selected as a source may carry its normalized provider export.
                file = path/(provider+'.json') if path.is_dir() else path
                if file.name in ('auth.json','config.json','credentials.json','.credentials.json','latest_stats.json'):
                    continue
                if file.is_file() and (file.suffix.lower() == '.json' or provider == 'cursor' and file.suffix.lower() == '.csv'):
                    if file not in self.imports.setdefault(provider, []):
                        self.imports[provider].append(file)

        unique_roots = {}
        for source,root in self.roots:
            unique_roots.setdefault((source=='codex',os.path.realpath(root)),(source,root))
        self.roots = list(unique_roots.values())
        self.codex_homes = list(dict.fromkeys(self.codex_homes))
        self.codex_quota_homes = {}
        if self.codex_homes:
            self.codex_quota_homes['codex'] = self.codex_homes[0]
            for root in self.codex_homes[1:]:
                if (root/'auth.json').is_file():
                    key = 'codex-' + hashlib.sha256(os.fsencode(root)).hexdigest()[:24]
                    self.codex_quota_homes[key] = root
        self.paths = {provider:list(dict.fromkeys(entries)) for provider,entries in self.paths.items()}
