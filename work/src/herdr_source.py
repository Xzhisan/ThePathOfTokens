"""Read-only, local Herdr protocol 22 adapter. No CLI, pane reads or network fallback."""
import ctypes
import json
import os
import re
import socket
import stat
import sys
import time
from collections import Counter
from pathlib import Path

REQUEST = b'{"id":"tpt","method":"session.snapshot","params":{}}\n'
MAX_BYTES = 512 * 1024
MAX_SERVERS = 16
MAX_PANES = 512
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
WORKSPACE = re.compile(r"w([1-9][0-9]{0,5})")
PANE = re.compile(r"(w[1-9][0-9]{0,5}):p([1-9][0-9]{0,5})")
TAB = re.compile(r"(w[1-9][0-9]{0,5}):t[1-9][0-9]{0,5}")
TERMINAL = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
TOOLS = {"codex": "codex", "claude": "claude", "claude-code": "claude",
         "agy": "cli", "antigravity": "cli", "antigravity-cli": "cli"}


def _check(ok):
    if not ok:
        raise ValueError("Incomplete Herdr metadata")


def _owned(path, kind):
    info = path.lstat()
    _check(kind(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022)
    return info


def _endpoints(home):
    # Never consult HERDR_SOCKET_PATH, user shell commands or remote contexts.
    root = home / ".config" / "herdr"
    try:
        for path in (home, root.parent, root):
            _owned(path, stat.S_ISDIR)
    except FileNotFoundError:
        return []
    roots = [root]
    named = root / "sessions"
    try:
        _owned(named, stat.S_ISDIR)
    except FileNotFoundError:
        pass
    else:
        with os.scandir(named) as entries:
            for item in entries:
                if item.is_symlink():
                    raise ValueError("Untrusted session directory")
                if item.is_dir(follow_symlinks=False):
                    _check(len(roots) < 128)
                    roots.append(Path(item.path))
    found = []
    for directory in sorted(roots):
        _owned(directory, stat.S_ISDIR)
        path = directory / "herdr.sock"
        try:
            info = _owned(path, stat.S_ISSOCK)
        except FileNotFoundError:
            continue
        _check(not info.st_mode & 0o077 and len(found) < MAX_SERVERS)
        found.append((path, info, directory == root))
    return found


def _trusted_executable(exe, home):
    # Resolve an installed binary at a known location (including Homebrew
    # symlinks). Never accept a lookalike in a project, /tmp or an arbitrary PATH.
    if not exe.is_absolute() or exe.name not in ("herdr", "herdr-zh", "herdr-server"):
        return False
    info = exe.lstat()
    if not (stat.S_ISREG(info.st_mode) and info.st_uid in (0, os.geteuid())
            and not info.st_mode & 0o022 and info.st_mode & 0o111):
        return False
    for folder in (home/".local/bin", home/".cargo/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
        try:
            if (folder / exe.name).resolve(strict=True) == exe:
                return True
        except (OSError, RuntimeError):
            continue
    return False


def _peer(connection):
    # Darwin SOL_LOCAL / LOCAL_PEERPID. Verify the macOS peer before sending
    # even the fixed metadata request. This is not authentication against the
    # user's own compromised account, which also owns the local usage index.
    _check(sys.platform == "darwin")
    lib = ctypes.CDLL(None)
    uid, gid = ctypes.c_uint(), ctypes.c_uint()
    _check(lib.getpeereid(connection.fileno(), ctypes.byref(uid), ctypes.byref(gid)) == 0
           and uid.value == os.geteuid())
    pid = connection.getsockopt(0, 2)
    buf = ctypes.create_string_buffer(4096)
    _check(pid > 1 and lib.proc_pidpath(pid, buf, len(buf)) > 0)
    exe = Path(os.fsdecode(buf.value))
    _check(_trusted_executable(exe, Path.home()))
    return pid


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs))
    return obj


def _read(connection, deadline):
    # Bound total time, not just time between individual bytes.
    body = bytearray()
    while len(body) < MAX_BYTES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection.settimeout(remaining)
        part = connection.recv(min(16384, MAX_BYTES - len(body)))
        _check(part)
        body.extend(part)
        if b"\n" in part:
            _check(body.endswith(b"\n") and body.count(b"\n") == 1)
            reply = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
            _check(isinstance(reply, dict) and reply.get("id") == "tpt" and "error" not in reply)
            result = reply.get("result")
            _check(isinstance(result, dict) and result.get("type") == "session_snapshot")
            return result["snapshot"]
    raise ValueError("Oversized Herdr response")


def snapshots(home):
    deadline = time.monotonic() + 1.0
    servers = []
    for path, info, default in _endpoints(home):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(min(0.3, remaining))
            try:
                connection.connect(os.fspath(path))
            except ConnectionRefusedError:
                continue  # A stopped server can leave a socket behind.
            pid = _peer(connection)
            current = _owned(path, stat.S_ISSOCK)
            _check(os.path.samestat(info, current) and not current.st_mode & 0o077)
            connection.sendall(REQUEST)
            snapshot = _read(connection, min(deadline, time.monotonic() + 0.4))
            # The caller hashes these fields in memory. A different server
            # process or replaced socket must start a new observation interval.
            run = (pid, info.st_dev, info.st_ino, info.st_birthtime)
            servers.append((None if default else path.parent.name, run, snapshot))
    return servers


def _session(ref):
    if not isinstance(ref, dict) or ref.get("kind") != "id":
        return None
    sid = ref.get("value")
    if not isinstance(sid, str) or not UUID.fullmatch(sid) or sid == "00000000-0000-0000-0000-000000000000":
        return None
    return sid.lower()


def bindings(servers, digest):
    """Return only pseudonyms, numeric seats and fixed provider names.

    One session must be unique across *all* local servers. Never infer identity
    from paths, titles, free-form token maps, process arguments or pane labels.
    """
    routes, blocked, agents = {}, set(), 0
    total = 0
    for name, run, snapshot in servers:
        _check(isinstance(snapshot, dict) and type(snapshot.get("protocol")) is int
               and snapshot["protocol"] == 22)
        spaces, panes = snapshot.get("workspaces"), snapshot.get("panes")
        _check(isinstance(spaces, list) and isinstance(panes, list) and len(spaces) <= MAX_PANES)
        total += len(panes)
        _check(total <= MAX_PANES)
        expected, actual, seen, terminals = {}, Counter(), set(), set()
        for space in spaces:
            _check(isinstance(space, dict))
            key, count = space.get("workspace_id"), space.get("pane_count")
            _check(isinstance(key, str) and WORKSPACE.fullmatch(key) and key not in expected
                   and type(count) is int and 0 <= count <= MAX_PANES)
            expected[key] = count
        scope = "default" if name is None else digest("instance", name)[:12]
        for pane in panes:
            _check(isinstance(pane, dict))
            workspace, pane_id, terminal = (pane.get(k) for k in ("workspace_id", "pane_id", "terminal_id"))
            seat = PANE.fullmatch(pane_id) if isinstance(pane_id, str) else None
            tab = TAB.fullmatch(pane["tab_id"]) if isinstance(pane.get("tab_id"), str) else None
            _check(seat and seat[1] == workspace and workspace in expected and pane_id not in seen
                   and tab and tab[1] == workspace
                   and isinstance(terminal, str) and TERMINAL.fullmatch(terminal) and terminal not in terminals)
            actual[workspace] += 1
            seen.add(pane_id)
            terminals.add(terminal)
            agent, ref = pane.get("agent"), pane.get("agent_session")
            if not agent and ref is None:
                continue
            agents += 1
            sid = _session(ref)
            if not sid:
                continue
            tool = TOOLS.get(ref.get("agent"))
            # Even a broken secondary claim rules out a unique assignment.
            if (not tool or TOOLS.get(agent) != tool or ref.get("source") != "herdr:" + ref["agent"]
                    or pane.get("agent_status") not in ("idle", "working", "done", "blocked")
                    or pane.get("restore_error") is not None):
                for candidate in set(TOOLS.values()):
                    blocked.add(digest("session", candidate, sid))
                continue
            tag = digest("session", tool, sid)
            if tag in routes:
                blocked.add(tag)
            routes[tag] = [scope, int(workspace[1:]), int(seat[2]), tool,
                           digest("continuity", name, run, terminal, pane["tab_id"])]
        _check(all(count == actual[key] for key, count in expected.items()))
    for tag in blocked:
        routes.pop(tag, None)
    return routes, agents
