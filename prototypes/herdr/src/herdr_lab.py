"""Offline projection of already metered TPT events onto Herdr pane observations.

No live socket, filesystem, credentials, title lookups, or persistent identifiers.
One replay covers one known local Herdr stream. Reject incomplete streams upstream.
"""
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re

TZ = timezone(timedelta(hours=8))
MAX_TOTAL = 2**53 - 1  # Integer-safe in the offline viewer as well.
MAX_GAP_MS = 120_000
PROTOCOL = 22
ORIGINS = {"codex": "codex", "cli": "anti", "claude": "claude"}
AGENTS = {"codex": "codex", "antigravity": "cli", "agy": "cli",
          "antigravity-cli": "cli", "claude": "claude", "claude-code": "claude"}
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I|re.ASCII)
PANE = re.compile(r"p([1-9][0-9]{0,4})", re.I|re.ASCII)
ALIAS = re.compile(r"[\u3400-\u9fffA-Za-z0-9 ·_-]{1,32}")
KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}")

def text(value, pattern=KEY):
    return isinstance(value,str) and pattern.fullmatch(value) is not None

def timestamp(value):
    return type(value) is int and 946684800000 <= value < 4102444800000

def day_key(ms):
    return datetime.fromtimestamp(ms//1000, TZ).date().isoformat()

def limited_number(n):
    return type(n) is int and 0 <= n <= MAX_TOTAL

@dataclass(frozen=True)
class Meter:
    # delivery is a stable event key assigned at the native metering boundary.
    # Reprocessing the same record MUST use the original key.
    delivery: str
    origin: str
    session: str
    at: int
    tokens: int

@dataclass(frozen=True)
class Seat:
    workspace: str
    pane: str
    terminal: str

@dataclass
class Frame:
    stream: str
    bindings: dict

def _origin(agent):
    return AGENTS.get(agent.lower()) if isinstance(agent,str) else None

def parse_frame(raw):
    """Only consult numeric pane identity and the typed session ref. Never parse
    command lines, pane content, CWD, titles, or Herdr's free-form 'tokens' map."""
    if not isinstance(raw,dict) or not text(raw.get("run")):
        return None
    snap=raw.get("snapshot")
    if not isinstance(snap,dict) or type(snap.get("protocol")) is not int or snap["protocol"] != PROTOCOL:
        return None
    workspaces=snap.get("workspaces")
    panes=snap.get("panes")
    if not isinstance(workspaces,list) or not isinstance(panes,list):
        return None
    known={}
    for w in workspaces:
        if not isinstance(w,dict) or not text(w.get("workspace_id")):
            return None
        key=w["workspace_id"]
        n=w.get("pane_count")
        if key in known or type(n) is not int or not (0 <= n <= 10000):
            return None
        known[key]=n
    bindings=defaultdict(set)
    unreliable=set()
    seen=set()
    actual=Counter()
    for pane in panes:
        if not isinstance(pane,dict):
            return None
        workspace=pane.get("workspace_id")
        number=pane.get("pane_id")
        terminal=pane.get("terminal_id")
        if not text(workspace) or workspace not in known or not text(number,PANE) or not text(terminal):
            return None
        seat=Seat(workspace,number.upper(),terminal)
        if (workspace,seat.pane) in seen:
            return None
        seen.add((workspace,seat.pane))
        actual[workspace]+=1
        ref=pane.get("agent_session")
        if not isinstance(ref,dict) or ref.get("kind")!="id" or not text(ref.get("value"),UUID):
            continue
        origin=_origin(ref.get("agent"))
        sid=ref["value"].lower()
        if not origin or sid=="00000000-0000-0000-0000-000000000000":
            continue
        key=(origin,sid)
        if (_origin(pane.get("agent"))!=origin or pane.get("restore_error") or
                not isinstance(ref.get("source"),str) or not ref["source"].strip() or
                pane.get("agent_status") not in ("working","idle","blocked","done")):
            # An untrustworthy second claim must not make the other pane look unique.
            unreliable.add(key)
            continue
        bindings[key].add(seat)
    if any(actual[key]!=n for key,n in known.items()):
        return None
    for key in unreliable:
        bindings.pop(key,None)
    return Frame(raw["run"],dict(bindings))

def _series(observations):
    frames={}
    for r in observations:
        if not isinstance(r,dict) or not timestamp(r.get("at")):
            raise ValueError("Invalid observation clock")
        at=r["at"]
        f=parse_frame(r)
        if at in frames and frames[at]!=f:
            f=None  # Contradictory observations invalidate both adjacent intervals.
        frames[at]=f
    return sorted(frames),frames

def _seat(event,ticks,frames):
    # Metered interval is (first observation, next observation].
    key=(event.origin,event.session)
    index=bisect_left(ticks,event.at)
    if index==0 or index==len(ticks):
        return None,"outside"
    before,after=ticks[index-1:index+1]
    start,end=frames[before],frames[after]
    if not start or not end or start.stream!=end.stream or after-before>MAX_GAP_MS:
        return None,"gap"
    a,b=start.bindings.get(key,set()),end.bindings.get(key,set())
    if len(a)>1 or len(b)>1:
        return None,"shared"
    if a!=b:
        return None,"switched"
    if not a:
        return None,"unmatched"
    return next(iter(a)),None

def project(observations,meters,totals,aliases):
    """Daily totals are authoritative, including tools with no Herdr link.
    aliases is a separate, explicitly provided map. Never reuse raw session labels.
    Missing source totals mean no attribution, NOT permission to reconstruct totals.
    """
    if not isinstance(aliases,dict) or any(not text(k) or not text(v,ALIAS) or not v.strip() or v!=v.strip()
                                       for k,v in aliases.items()):
        raise ValueError("Use a safe alias for every named workspace")
    if len({v.casefold() for v in aliases.values()})!=len(aliases):
        raise ValueError("Workspace aliases must be unique")
    if not isinstance(totals,dict):
        raise ValueError("Missing source totals")
    total=0
    for day,sources in totals.items():
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day or not isinstance(sources,dict):
            raise ValueError("Invalid daily totals")
        for provider,n in sources.items():
            if not text(provider) or not limited_number(n):
                raise ValueError("Invalid source count")
            total+=n
    if total>MAX_TOTAL:
        raise ValueError("Period total exceeds supported precision")
    ticks,frames=_series(observations)
    unique={}
    conflicts=set()
    invalid=0
    for row in meters:
        if not isinstance(row,Meter) or not text(row.origin) or not text(row.delivery):
            invalid+=1
            continue
        event_key=(row.origin,row.delivery)
        if (row.origin not in ORIGINS or not text(row.session,UUID) or
                not timestamp(row.at) or not limited_number(row.tokens) or row.tokens==0):
            invalid+=1
            conflicts.add(event_key)
            continue
        row=Meter(row.delivery,row.origin,row.session.lower(),row.at,row.tokens)
        if unique.setdefault(event_key,row)!=row:
            conflicts.add(event_key)
    budgets=Counter()
    proposed=defaultdict(list)
    flags=defaultdict(Counter)
    for key,row in unique.items():
        day=day_key(row.at)
        if day not in totals:
            invalid+=1
            continue
        if key in conflicts:
            flags[day]["disputed"]+=1
            continue
        provider=ORIGINS[row.origin]
        budgets[day,provider]+=row.tokens
        seat,reason=_seat(row,ticks,frames)
        if reason:
            flags[day][reason]+=1
        elif seat.workspace not in aliases:
            flags[day]["unnamed"]+=1
        else:
            proposed[day,provider].append((aliases[seat.workspace],seat.pane,row.tokens))
    grouped=defaultdict(Counter)
    for (day,provider),measured in budgets.items():
        if measured>totals[day].get(provider,0):
            flags[day]["overBudget"]+=1
            continue
        for alias,pane,n in proposed[day,provider]:
            grouped[day][alias,pane,provider]+=n
    days=[]
    for day,sources in sorted(totals.items()):
        parts=[dict(space=space,pane=pane,tool=provider,tokens=n)
               for (space,pane,provider),n in sorted(grouped[day].items())]
        days.append(dict(day=day,total=sum(sources.values()),linked=parts,
                         flags=dict(sorted(flags[day].items()))))
    return dict(schema=1,zone="UTC+8",days=days,invalid=invalid)

def display_payload(projection):
    """Strict allow-list for offline view models. No per-session or event keys."""
    return {"schema":1,"zone":"UTC+8","days":[
        {"day":d["day"],"total":d["total"],
         "linked":[{k:r[k] for k in ("space","pane","tool","tokens")} for r in d["linked"]]}
        for d in projection["days"]]}
