"""Opt-in Mac-only association of incremental native meter events with Herdr.

This private journal is deliberately separate from summary, panel, insights,
the ranking service, device sync and phone exports. The native meter remains
authoritative. Reject uncertain intervals rather than guessing a proportion.
"""
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time

FILE = "herdr-local.json"
ZONE = timezone(timedelta(hours=8))
LIMIT = 2**53 - 1
MAX_GAP = 120_000
MAX_FILE = 1_048_576
MAX_ROWS = 4096
MAX_EVENTS = 20000
PROVIDERS = {"codex": "codex", "cli": "anti", "claude": "claude"}
PHASES = ("waiting", "ready", "offline", "unmatched", "interrupted", "limited")
HEX = re.compile(r"[0-9a-f]{64}")


def _check(value):
    if not value:
        raise ValueError("Invalid local association data")


def _integer(n, ceiling=LIMIT):
    return type(n) is int and 0 <= n <= ceiling


def _ms():
    return time.time_ns() // 1_000_000


def _tick():
    return time.monotonic_ns() // 1_000_000


def _day(ms):
    return datetime.fromtimestamp(ms // 1000, ZONE).date()


def _empty():
    return dict(schema=1, salt=secrets.token_hex(32), generation=0, at=0, tick=0,
                routes={}, checkpoints={}, slots=["default"], agents=0, phase="waiting", rows=[])


@contextmanager
def _directory(base):
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        _check(st.st_uid == os.geteuid() and not st.st_mode & 0o022)
        # Serialize only the short on-disk transitions, never a socket read or scan.
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def _read(fd):
    try:
        before = os.stat(FILE, dir_fd=fd, follow_symlinks=False)
        _check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_uid == os.geteuid()
               and not before.st_mode & 0o077)
        source = os.open(FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(source, "rb") as stream:
        st = os.fstat(stream.fileno())
        _check(os.path.samestat(before, st) and st.st_nlink == 1 and st.st_uid == os.geteuid()
               and not st.st_mode & 0o077 and st.st_size <= MAX_FILE)
        raw = stream.read(MAX_FILE + 1)
    _check(len(raw) <= MAX_FILE)
    obj = json.loads(raw)
    _validate(obj)
    return obj


def _validate(s):
    _check(isinstance(s, dict) and set(s) == {
        "schema", "salt", "generation", "at", "tick", "routes", "checkpoints", "slots", "agents", "phase", "rows"})
    _check(type(s["schema"]) is int and s["schema"] == 1 and HEX.fullmatch(s["salt"])
           and _integer(s["generation"]) and _integer(s["at"], 4102444800000) and _integer(s["tick"])
           and _integer(s["agents"], 512) and s["phase"] in PHASES)
    slots = s["slots"]
    _check(isinstance(slots, list) and 1 <= len(slots) <= 512 and slots[0] == "default")
    live = [name for name in slots[1:] if name is not None]
    _check(len(set(live)) == len(live) and all(re.fullmatch("[a-f0-9]{12}", x) for x in live))
    _check(isinstance(s["routes"], dict) and len(s["routes"]) <= s["agents"])
    for tag, route in s["routes"].items():
        _check(HEX.fullmatch(tag) and isinstance(route, list) and len(route) == 5)
        scope, space, pane, tool, run = route
        _check(scope is not None and scope in slots and HEX.fullmatch(run) and tool in PROVIDERS
               and _integer(space, 999999) and space and _integer(pane, 999999) and pane)
    _check(isinstance(s["checkpoints"], dict) and len(s["checkpoints"]) <= MAX_ROWS)
    for tag, mark in s["checkpoints"].items():
        _check(HEX.fullmatch(tag) and isinstance(mark, list) and len(mark) == 2
               and _integer(mark[0], 4102444800000) and _integer(mark[1], 10**17))
    _check(isinstance(s["rows"], list) and len(s["rows"]) <= MAX_ROWS)
    total, keys = 0, set()
    for row in s["rows"]:
        _check(isinstance(row, list) and len(row) == 6)
        day, slot, space, pane, tool, n = row
        _check(isinstance(day, str) and len(day) == 10 and date.fromisoformat(day).isoformat() == day
               and _integer(slot, len(slots)-1) and slots[slot] and _integer(space, 999999) and space
               and _integer(pane, 999999) and pane and tool in PROVIDERS and _integer(n) and n)
        total += n
        keys.add(tuple(row[:-1]))
    _check(total <= LIMIT and len(keys) == len(s["rows"]))


def _write(fd, data):
    _validate(data)
    blob = json.dumps(data, separators=(",", ":")).encode()
    _check(len(blob) <= MAX_FILE)
    tmp = ".herdr-" + secrets.token_hex(16)
    output = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(output, "wb") as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, FILE, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(tmp, dir_fd=fd)
        except FileNotFoundError:
            pass


def settings(base, action):
    """Explicit user actions only. The GUI sees only a bounded numeric report."""
    _check(action in ("status", "enable", "disable"))
    if action == "enable":
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not base.exists():
        return {"enabled": False}
    with _directory(base) as fd:
        if action == "disable":
            try:
                info = os.stat(FILE, dir_fd=fd, follow_symlinks=False)
                _check(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1)
                os.unlink(FILE, dir_fd=fd)
            except FileNotFoundError:
                pass
            return {"enabled": False}
        state = _read(fd)
        if state is None:
            if action != "enable":
                return {"enabled": False}
            state = _empty()
            _write(fd, state)
        return dict(enabled=True, phase=state["phase"], updated=state["at"],
                    matched=len(state["routes"]), agents=state["agents"],
                    rows=[dict(day=d, instance=i, workspace=w, pane=p, tool=t, tokens=n)
                          for d, i, w, p, t, n in state["rows"]])


def _limit(totals, day, tool):
    # Only numeric provider totals from the completed native publication.
    primary, other = totals
    if tool == "claude":
        counts = other.get(day, {})
        _check(isinstance(counts, dict) and all(_integer(v) for v in counts.values()))
        n = sum(counts.values())
    else:
        pair = primary.get(day, (0, 0))
        n = pair[0 if tool == "codex" else 1]
    _check(_integer(n))
    return n


def _merge(state, incoming, totals, today):
    # Never allocate more than the authoritative provider/day. A corrected
    # native total can also invalidate a previously linked day.
    first = (today - timedelta(days=29)).isoformat()
    history = Counter()
    used, fresh = Counter(), Counter()
    for day, slot, space, pane, tool, amount in state["rows"]:
        if first <= day <= today.isoformat():
            history[day, slot, space, pane, tool] += amount
            used[day, tool] += amount
    for (day, _, _, _, tool), amount in incoming.items():
        fresh[day, tool] += amount
    caps = {k: _limit(totals, *k) for k in set(used) | set(fresh)}
    limited = False
    for key in tuple(history):
        group = key[0], key[4]
        if used[group] > caps[group]:
            del history[key]
            limited = True
    for key, amount in incoming.items():
        group = key[0], key[4]
        if used[group] + fresh[group] > caps[group] or (key not in history and len(history) >= MAX_ROWS):
            limited = True
            continue
        history[key] += amount
    state["rows"] = [[*key, n] for key, n in sorted(history.items())]
    # Retire pseudonyms as soon as no visible row or current pane needs them.
    used_slots = {row[1] for row in state["rows"]}
    active = {route[0] for route in state["routes"].values()}
    for slot, scope in enumerate(state["slots"]):
        if slot and slot not in used_slots and scope not in active:
            state["slots"][slot] = None
    if limited:
        state["phase"] = "limited"


class Observer:
    def __init__(self, base, state):
        self.base = base
        self.state = state
        self.secret = bytes.fromhex(state["salt"])
        self.events = {}
        self.invalid = False

    def digest(self, *values):
        message = json.dumps(values, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        return hmac.new(self.secret, message, hashlib.sha256).hexdigest()

    def for_file(self, key):
        # The native collector keys by exact session UUID. Never match a
        # prefix, project, parent/child transcript or a similarly named tool.
        tool, _, sid = key.partition("/")
        if tool not in ("codex", "cli") or len(sid) != 36:
            return None
        tag = self.digest("session", tool, sid.lower())
        if tag not in self.state["routes"]:
            return None
        return lambda instant, event, amount: self._add(tag, instant, event, amount)

    def claude(self, sid, timestamp, event, amount, is_new):
        key = (None, event)
        if not is_new and key not in self.events:
            return
        if not isinstance(sid, str) or len(sid) != 36 or not isinstance(timestamp, str):
            if key in self.events:
                self.events[key] = None
            return
        tag = self.digest("session", "claude", sid.lower())
        if tag not in self.state["routes"] and key not in self.events:
            return
        try:
            instant = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except (ValueError, OverflowError):
            return
        if instant.tzinfo is not None:
            self._add(tag, instant, event, amount)

    def _add(self, tag, instant, event, amount):
        # Keep only new meter events for previously visible sessions, in
        # memory for this scan only. A failed optional observer must never
        # abort a native meter transaction.
        try:
            at = int(instant.timestamp() * 1000)
            if (at <= self.state["at"] or not _integer(amount) or not amount
                    or not (isinstance(event, bytes) or _integer(event, 10**17))):
                return
            if len(self.events) >= MAX_EVENTS:
                self.invalid = True
                return
            # Claude server message IDs are global. Native step IDs and
            # cumulative checkpoints are unique only within one session.
            key = (None if isinstance(event, bytes) else tag, event)
            value = (tag, at, amount)
            if self.events.setdefault(key, value) != value:
                self.events[key] = None
        except (TypeError, ValueError, OverflowError, OSError):
            self.invalid = True

    def _project(self, servers, start, end, tick, totals):
        from herdr_source import bindings
        routes, agents = bindings(servers, self.digest)
        previous = self.state
        state = dict(previous, at=max(previous["at"], end), tick=tick, agents=agents,
                     routes=routes, slots=previous["slots"].copy())
        for scope, *_ in routes.values():
            if scope not in state["slots"]:
                if None in state["slots"]:
                    state["slots"][state["slots"].index(None)] = scope
                else:
                    state["slots"].append(scope)
        elapsed = end - previous["at"]
        continuous = (previous["at"] < start <= end and tick > previous["tick"] and 0 < elapsed <= MAX_GAP
                      and abs(elapsed - (tick - previous["tick"])) <= 2000)
        stable = {tag: route for tag, route in routes.items()
                  if continuous and previous["routes"].get(tag) == route}
        if not servers:
            state["phase"] = "offline"
        elif not routes:
            state["phase"] = "unmatched"
        elif not stable:
            state["phase"] = "waiting"
        else:
            state["phase"] = "ready"
        # A replay with an edited timestamp still carries its old native
        # checkpoint. Ignore regressing counters even if the session moved.
        # Claude's native database deduplicates its global message IDs.
        today = _day(state["at"])
        cut = today - timedelta(days=29)
        marks = {tag: mark for tag, mark in previous["checkpoints"].items() if _day(mark[0]) >= cut}
        state["checkpoints"] = marks.copy()
        entries = Counter()
        for (_, event), record in self.events.items():
            if record is None:
                state["phase"] = "limited"
                continue
            tag, at, n = record
            if tag in stable and previous["at"] < at <= start:
                scope, space, pane, tool, _ = stable[tag]
                if tool != "claude":
                    if (event <= marks.get(tag, (0, -1))[1] or
                            (tag not in state["checkpoints"] and len(state["checkpoints"]) >= MAX_ROWS)):
                        state["phase"] = "limited"
                        continue
                    current = state["checkpoints"].get(tag, (0, -1))
                    state["checkpoints"][tag] = [end, max(current[1], event)]
                entries[_day(at).isoformat(), state["slots"].index(scope), space, pane, tool] += n
        _merge(state, entries, totals, today)
        return state

    def finish(self, home, totals, *, complete=True):
        try:
            with _directory(self.base) as fd:
                if not self._active(fd):
                    return
            try:
                from herdr_source import snapshots
                _check(complete and not self.invalid)
                start = _ms()
                servers = snapshots(home)
                result = self._project(servers, start, _ms(), _tick(), totals)
            except Exception:
                # Unreadable servers make uniqueness unknowable. Break the
                # interval for every server, keep prior history, log no data.
                result = dict(self.state, routes={}, agents=0, phase="interrupted",
                              at=max(self.state["at"], _ms()), tick=_tick())
                today = _day(result["at"])
                result["checkpoints"] = {tag: mark for tag, mark in self.state["checkpoints"].items()
                                         if _day(mark[0]) >= today - timedelta(days=29)}
                _merge(result, {}, totals, today)
            with _directory(self.base) as fd:
                if self._active(fd):
                    result["generation"] += 1
                    _write(fd, result)
        except Exception:
            # start() already invalidated the old observation. A full disk
            # or a concurrent opt-out must not affect the main collector.
            return

    def _active(self, fd):
        current = _read(fd)
        return (current is not None and current["salt"] == self.state["salt"]
                and current["generation"] == self.state["generation"])


def start(base):
    """Call under the existing collector lock. No journal means no observation."""
    try:
        with _directory(base) as fd:
            state = _read(fd)
            if state is None:
                return None
            state["generation"] += 1
            # A crash, cancellation or failed scan cannot bridge two samples.
            _write(fd, dict(state, routes={}, agents=0, phase="interrupted"))
        return Observer(base, state)
    except Exception:
        return None


if __name__ == "__main__":
    try:
        _check(len(sys.argv) == 3)
        print(json.dumps(settings(Path(sys.argv[2]), sys.argv[1]), separators=(",", ":")))
    except Exception:
        sys.exit(1)
