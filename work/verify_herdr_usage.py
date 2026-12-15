"""Offline Herdr association tests. Use the scanner built by work/deploy.py."""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from uuid import UUID
import json
import os
import random
import socket
import sys
import unittest

WORK = Path(__file__).resolve().parent
sys.path.insert(0, str(WORK / "src"))
import collect
import herdr_source as source
import herdr_usage as usage

T = 1796097600000
GAP = 60000
DAY = usage._day(T).isoformat()
CAP = ({DAY: [20000, 20000]}, {DAY: {"demo": 20000}})
PRIVATE = "NEVER-SAVE-THIS"


def when(ms):
    return datetime.fromtimestamp(ms / 1000, usage.ZONE)


def sid(n):
    return str(UUID(int=100 + n, version=4))


def pane(n=1, tool="codex", session=1, space=1):
    return dict(workspace_id=f"w{space}", pane_id=f"w{space}:p{n}", tab_id=f"w{space}:t1",
                terminal_id=f"term_{n}_{PRIVATE}", agent=tool, agent_status="working",
                agent_session=dict(kind="id", agent=tool, source="herdr:" + tool, value=sid(session)),
                title=PRIVATE, cwd="/" + PRIVATE, tokens={"custom": PRIVATE}, state_labels={"idle": PRIVATE})


def server(*panes, name=None, run=1):
    counts = usage.Counter(p["workspace_id"] for p in panes)
    rows = [dict(workspace_id=k, pane_count=v, label=PRIVATE) for k, v in counts.items()]
    return (name, (run, 17, 19, T), dict(protocol=22, panes=list(panes), workspaces=rows))


def normal():
    return [server(pane())]


def total(report):
    return sum(x['tokens'] for x in report.get('rows', []))


@contextmanager
def clock(at, servers, tick=None):
    with patch.object(source, "snapshots", return_value=servers) as read, \
         patch.object(usage, "_ms", return_value=at), \
         patch.object(usage, "_tick", return_value=at - T + 10**10 if tick is None else tick):
        yield read


class Journal(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.file = self.base / usage.FILE
        self.assertEqual(usage.settings(self.base, "status"), {"enabled": False})
        self.assertFalse(self.file.exists())
        usage.settings(self.base, "enable")

    def scan(self, at=T, servers=None, events=(), caps=CAP, tick=None, complete=True):
        observer = usage.start(self.base)
        self.assertIsNotNone(observer)
        for event in events:
            ms, count, checkpoint, *session = event
            callback = observer.for_file("codex/" + sid(session[0] if session else 1))
            if callback:
                callback(when(ms), checkpoint, count)
        with clock(at, normal() if servers is None else servers, tick):
            observer.finish(self.base, caps, complete=complete)
        return usage.settings(self.base, "status")

    def test_first_sample_and_replay(self):
        e = (T + 5000, 15, 94)
        self.assertEqual(total(self.scan(events=[(T-1000, 400, 79)])), 0)
        r = self.scan(T + GAP, events=[e, e])
        self.assertEqual((r["phase"], r["matched"], total(r)), ("ready", 1, 15))
        self.assertEqual(total(self.scan(T + 2*GAP, events=[e])), 15)

    def test_disputed_replay_is_rejected_in_both_orders(self):
        self.scan()
        for i in (1, 2):
            rows = [(T + i*GAP, v, 105) for v in (60, 70)]
            r = self.scan(T + i*GAP, events=rows[::(-1)**i])
            self.assertEqual((total(r), r["phase"]), (0, "limited"))

    def test_changed_timestamp_cannot_reissue_a_checkpoint(self):
        self.scan()
        r = self.scan(T + GAP, events=[(T + 100, 14, 92), (T + 50, 4, 78)])
        self.assertEqual(total(r), 18)
        r = self.scan(T + 2*GAP, events=[(T + GAP + 10, 14, 92), (T + GAP + 20, 4, 78)])
        self.assertEqual((total(r), r["phase"]), (18, "limited"))
        self.assertEqual(total(self.scan(T + 3*GAP, events=[(T + 2*GAP + 10, 3, 95)])), 21)

    def test_observation_edges(self):
        self.scan()
        r = self.scan(T + GAP, events=[(T + ms, 1, i) for i, ms in enumerate(
            (-1, 0, 1, GAP - 1, GAP, GAP + 1))])
        self.assertEqual(total(r), 3)

    def test_switch_session_workspace_terminal_or_process(self):
        other = pane()
        other["terminal_id"] = "other"
        for sample in (server(pane(2)), server(pane(space=2)), server(other), server(pane(session=2)),
                       server(pane(), run=2), server(pane(), name="different")):
            usage.settings(self.base, "disable")
            usage.settings(self.base, "enable")
            self.scan()
            self.assertEqual(total(self.scan(T + GAP, [sample], [(T + 1, 2, 3)])), 0)

    def test_same_session_cannot_be_attributed_twice(self):
        self.scan()
        for i, servers in enumerate(([server(pane(), pane(2))], [server(pane()), server(pane(), name="second")]), 1):
            r = self.scan(T + GAP*i, servers, [(T + GAP*i, 300, i)])
            self.assertEqual((total(r), r["matched"]), (0, 0))

    def test_same_pane_number_across_servers_keeps_separate_slots(self):
        servers = [server(pane()), server(pane(session=2), name=PRIVATE)]
        self.scan(servers=servers)
        r = self.scan(T + GAP, servers[::-1], [(T + 20, 55, 1), (T + 30, 23, 1, 2)])
        self.assertEqual([(x["instance"], x["tokens"]) for x in r["rows"]], [(0, 55), (1, 23)])

    def test_privacy_in_storage_and_gui(self):
        s = [server(pane(), name=PRIVATE)]
        self.scan(servers=s)
        r = self.scan(T + GAP, s, [(T + 1000, 5, 123456789)])
        self.assertEqual(total(r), 5)
        for payload in (self.file.read_text(), json.dumps(r)):
            for forbidden in [sid(1), PRIVATE, "state_labels", "cwd", "agent_session", "term_"]:
                self.assertNotIn(forbidden, payload)
        # The numeric counter is the redelivery guard. Neither it nor the
        # per-activation salt or pseudonymous keys are UI output.
        journal = json.loads(self.file.read_bytes())
        self.assertEqual(list(journal["checkpoints"].values()), [[T+GAP, 123456789]])
        for local in ["123456789", journal["salt"], *journal["checkpoints"]]:
            self.assertNotIn(local, json.dumps(r))
        self.assertTrue(set(r) == {"enabled", "phase", "agents", "matched", "rows", "updated"})
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.base.iterdir()), [self.file])

    def test_disable_between_read_and_commit_cannot_recreate_journal(self):
        self.scan()
        obs = usage.start(self.base)
        usage.settings(self.base, "disable")
        with patch.object(source, "snapshots") as read:
            obs.finish(self.base, CAP)
            read.assert_not_called()
        self.assertFalse(self.file.exists())
        self.assertIsNone(usage.start(self.base))

    def test_disable_during_read_and_reenable(self):
        self.scan()
        obs = usage.start(self.base)
        obs.for_file("codex/" + sid(1))(when(T+1), 3, 7)
        def stop(_home):
            usage.settings(self.base, "disable")
            usage.settings(self.base, "enable")
            return normal()
        with clock(T + GAP, []) as read:
            read.side_effect = stop
            obs.finish(self.base, CAP)
        current = usage.settings(self.base, "status")
        self.assertEqual((total(current), current["updated"]), (0, 0))

    def test_no_bridge_after_interrupted_scan(self):
        self.scan()
        abandoned = usage.start(self.base)
        r = self.scan(T + GAP, events=[(T + 1000, 50, 1)])
        self.assertEqual(total(r), 0)
        with clock(T + GAP, normal()) as read:
            abandoned.finish(self.base, CAP)
            read.assert_not_called()

    def test_native_error_invalidates_and_recovers(self):
        self.scan()
        r = self.scan(T + GAP, complete=False, events=[(T + 3000, 50, 1)])
        self.assertEqual((total(r), r["phase"]), (0, "interrupted"))
        self.assertEqual(total(self.scan(T + 2*GAP, events=[(T + GAP + 1, 30, 2)])), 0)
        self.assertEqual(total(self.scan(T + 3*GAP, events=[(T + 2*GAP + 1, 40, 3)])), 40)

    def test_offline_and_timeout_invalidate_every_route(self):
        self.scan()
        self.assertEqual(self.scan(T + GAP, [])["phase"], "offline")
        self.assertEqual(total(self.scan(T + 2*GAP, events=[(T + GAP+5, 10, 1)])), 0)
        obs = usage.start(self.base)
        with clock(T + 3*GAP, []) as read:
            read.side_effect = TimeoutError(PRIVATE)
            obs.finish(self.base, CAP)
        self.assertNotIn(PRIVATE, self.file.read_text())
        self.assertEqual(usage.settings(self.base, "status")["phase"], "interrupted")

    def test_gap_and_clock_discontinuity(self):
        self.scan()
        self.assertEqual(total(self.scan(T+120001, events=[(T+100000, 2, 3)])), 0)
        self.assertEqual(total(self.scan(T+130000, events=[(T+129000, 2, 3)], tick=7)), 0)
        self.assertEqual(total(self.scan(T+125000, events=[(T+124000, 2, 3)])), 0)

    def test_per_day_caps_recheck_corrected_native_amount(self):
        self.scan()
        r = self.scan(T + GAP, events=[(T+2, 25, 5)])
        self.assertEqual(total(r), 25)
        r = self.scan(T + 2*GAP, events=[(T+GAP+2, 25, 6)], caps=({DAY: [40, 0]}, {}))
        self.assertEqual((total(r), r["phase"]), (25, "limited"))
        self.assertEqual(total(self.scan(T + 3*GAP, caps=({DAY: [9, 0]}, {}))), 0)

    def test_new_day_rollover_and_retention(self):
        midnight = int(datetime(2026, 12, 2, tzinfo=usage.ZONE).timestamp() * 1000)
        caps = ({"2026-12-01": [11, 0], "2026-12-02": [4, 0]}, {})
        self.scan(midnight - 10000, caps=caps)
        r = self.scan(midnight + 2000, events=[(midnight-1, 10, 10), (midnight, 4, 14)], caps=caps)
        self.assertEqual([x["tokens"] for x in r["rows"]], [10, 4])
        self.assertEqual(total(self.scan(midnight + 29*86400000, caps=caps)), 4)
        self.assertEqual(total(self.scan(midnight + 30*86400000, caps=caps)), 0)
        self.assertEqual(json.loads(self.file.read_bytes())["checkpoints"], {})

    def test_storage_refuses_symlinks_hardlinks_and_shared_files(self):
        target = self.base / "foreign"
        self.file.rename(target)
        before = target.read_bytes()
        self.file.symlink_to(target)
        self.assertIsNone(usage.start(self.base))
        with self.assertRaises(ValueError):
            usage.settings(self.base, "disable")
        self.file.unlink()
        os.link(target, self.file)
        self.assertIsNone(usage.start(self.base))
        self.assertEqual(target.read_bytes(), before)
        self.file.unlink()
        target.rename(self.file)
        self.file.chmod(0o644)
        self.assertIsNone(usage.start(self.base))
        self.assertEqual(self.file.read_bytes(), before)

    def test_invalid_private_file_never_enables_anything(self):
        for v in [b"null", b"{", b"{}", b"x" * (usage.MAX_FILE+1)]:
            self.file.write_bytes(v)
            self.assertIsNone(usage.start(self.base))
        usage.settings(self.base, "disable")
        self.assertFalse(self.file.exists())

    def test_backpressure_avoids_partial_attribution(self):
        self.scan()
        with patch.object(usage, "MAX_EVENTS", 1):
            r = self.scan(T+GAP, events=[(T+1000, 3, 1), (T+2000, 5, 2)])
        self.assertEqual((r["phase"], total(r)), ("interrupted", 0))

    def test_interrupted_write_preserves_previous_private_record(self):
        self.scan()
        before = self.file.read_bytes()
        with patch.object(os, "replace", side_effect=OSError(PRIVATE)):
            self.assertIsNone(usage.start(self.base))
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(list(self.base.iterdir()), [self.file])

    def test_random_replay_and_order(self):
        randomizer = random.Random(4531)
        self.scan()
        expected = 0
        for i in range(1, 101):
            base = T + GAP * (i-1)
            events = [(base+randomizer.randint(1, GAP), randomizer.randint(1, 6), 100*i+j) for j in range(20)]
            expected += sum(event[1] for event in events)
            events *= 2
            randomizer.shuffle(events)
            r = self.scan(base+GAP, events=events)
            self.assertEqual(total(r), expected)
            self.assertLessEqual(total(r), CAP[0][DAY][0])


class Adapter(unittest.TestCase):
    def setUp(self):
        self.digest = usage.Observer(Path("."), usage._empty()).digest

    def test_official_reference_only(self):
        for change in [{"source": "user:codex"}, {"kind": "path"}, {"value": "/" + sid(1)},
                       {"value": "00000000-0000-0000-0000-000000000000"},
                       {"value": sid(1) + "x"}, {"agent": "claude"}]:
            p = pane()
            p["agent_session"].update(change)
            self.assertEqual(source.bindings([server(p)], self.digest), ({}, 1))

    def test_missing_ref_and_untrusted_tokens(self):
        p = pane(tool="agy")
        del p["agent_session"]
        p.update(title=sid(1), tokens={"total_tokens": "1234567"}, display_agent="codex")
        self.assertEqual(source.bindings([server(p)], self.digest), ({}, 1))

    def test_untrustworthy_second_claim_blocks_first(self):
        for change in [{"agent": None}, {"restore_error": PRIVATE}, {"agent_status": "unknown"}]:
            p = pane(2)
            p.update(change)
            self.assertEqual(source.bindings([server(pane(), p)], self.digest), ({}, 2))

    def test_provider_is_part_of_identity(self):
        p = pane(2, "claude")
        p["agent_session"]["value"] = sid(1).upper()
        routes, n = source.bindings([server(pane(), p)], self.digest)
        self.assertEqual((n, len(routes)), (2, 2))
        self.assertEqual({r[3] for r in routes.values()}, {"codex", "claude"})

    def test_invalid_frame_never_partially_accepted(self):
        for key, changed in [("protocol", True), ("protocol", 23), ("workspaces", []),
                             ("panes", None), ("panes", [pane(), pane()])]:
            snapshot = server(pane())
            snapshot[2][key] = changed
            with self.assertRaises(ValueError):
                source.bindings([snapshot], self.digest)
        for key, value in [("pane_id", "p1"), ("pane_id", "w2:p1"), ("pane_id", "w1:p0"),
                           ("tab_id", None), ("tab_id", "w2:t1"),
                           ("terminal_id", "invalid id"), ("terminal_id", "")]:
            p = pane()
            p[key] = value
            with self.assertRaises(ValueError):
                source.bindings([server(p)], self.digest)

    def test_incomplete_or_repeated_workspaces(self):
        for count in (True, 2, 0):
            f = server(pane())
            f[2]["workspaces"][0]["pane_count"] = count
            with self.assertRaises(ValueError):
                source.bindings([f], self.digest)
        f = server(pane())
        f[2]["workspaces"] *= 2
        with self.assertRaises(ValueError):
            source.bindings([f], self.digest)

    def test_wire_envelope_and_bounded_parser(self):
        raw = json.dumps(dict(id="tpt", result=dict(type="session_snapshot", snapshot=server(pane())[2]))).encode() + b"\n"
        def connection(*parts):
            s = MagicMock()
            s.recv.side_effect = list(parts)
            return s
        self.assertEqual(source._read(connection(raw[:9], raw[9:]), source.time.monotonic()+1)["protocol"], 22)
        for invalid in (raw.replace(b"tpt", b"wrong"), raw.replace(b"session_snapshot", b"wrong"),
                        b'{"id":"tpt","id":"other"}\n', b"[]\n", b"\xff\n", raw + raw, b"",
                        b"x" * source.MAX_BYTES):
            with self.assertRaises((ValueError, KeyError)):
                source._read(connection(invalid), source.time.monotonic()+1)
        with self.assertRaises(TimeoutError):
            source._read(connection(b"x"), 0)

    def test_endpoint_allowlist_and_no_symlinks(self):
        with TemporaryDirectory() as d:
            home = Path(d)
            root = home / ".config/herdr"
            root.mkdir(parents=True)
            (root / "herdr-client.sock").touch()
            (root / "herdr.sock.agent").touch()
            with patch.dict(os.environ, HERDR_SOCKET_PATH="/unrelated.sock"):
                self.assertEqual(source._endpoints(home), [])
            (root/"herdr.sock").symlink_to(root/"herdr-client.sock")
            with self.assertRaises(ValueError):
                source._endpoints(home)

    def test_peer_rejected_before_request(self):
        path = MagicMock()
        with patch.object(source, "_endpoints", return_value=[(path, None, True)]), \
             patch.object(source, "_peer", side_effect=ValueError), \
             patch.object(socket, "socket") as open_socket:
            with self.assertRaises(ValueError):
                source.snapshots(Path("."))
            open_socket.assert_called_once_with(socket.AF_UNIX, socket.SOCK_STREAM)
            open_socket.return_value.__enter__.return_value.sendall.assert_not_called()

    def test_only_fixed_snapshot_request(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "placeholder"
            path.touch(mode=0o600)
            with patch.object(source, "_endpoints", return_value=[(path, path.stat(), True)]), \
                 patch.object(source, "_owned", return_value=path.stat()), \
                 patch.object(source, "_peer", return_value=7), \
                 patch.object(source, "_read", side_effect=TimeoutError), \
                 patch.object(socket, "socket") as open_socket:
                with self.assertRaises(TimeoutError):
                    source.snapshots(Path(d))
                connection = open_socket.return_value.__enter__.return_value
                connection.sendall.assert_called_once_with(source.REQUEST)
                self.assertEqual(json.loads(source.REQUEST), {"method":"session.snapshot", "params":{}, "id":"tpt"})

    def test_reject_unsafe_socket_owners(self):
        fake = MagicMock()
        for uid, mode in ((os.geteuid()+1, 0o140600), (os.geteuid(), 0o140666), (os.geteuid(), 0o120600)):
            fake.lstat.return_value = os.stat_result((mode,0,0,1,uid,0,0,0,0,0))
            with self.assertRaises(ValueError):
                source._owned(fake, source.stat.S_ISSOCK)

    def test_named_binary_in_untrusted_location_is_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/".local/bin").mkdir(parents=True)
            candidate = root / "herdr"
            candidate.touch(mode=0o700)
            self.assertFalse(source._trusted_executable(candidate, root))
            exe = root/".local/bin/herdr"
            candidate.rename(exe)
            self.assertTrue(source._trusted_executable(exe, root))
            exe.chmod(0o777)
            self.assertFalse(source._trusted_executable(exe, root))


def append(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as dest:
        for row in rows:
            print(json.dumps(row), file=dest)


def cx(ms, cumulative, amount):
    return dict(type="event_msg", timestamp=when(ms).isoformat(), payload=dict(type="token_count", info=dict(
        total_token_usage={"total_tokens":cumulative}, last_token_usage={"total_tokens":amount})))


def ag(ms, step, amount):
    return dict(type="PLANNER_RESPONSE", created_at=when(ms).isoformat(), step_index=step, model="fixture",
                input_tokens=amount, output_tokens=0, cache_read_tokens=0)


def cl(ms, message, amount):
    return dict(type="assistant", sessionId=sid(3), timestamp=when(ms).isoformat(),
                message=dict(id=message, role="assistant", model="fixture",
                             content=PRIVATE, usage={"input_tokens": amount}))


class Collector(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / "state"
        self.scan = WORK / "build/token-scan"
        self.assertTrue(self.scan.is_file(), "Run work/deploy.py or work/build_scanner.py first")
        codex, anti = self.home/".codex/sessions", self.home/".gemini/antigravity-cli/brain"
        self.cx = codex / ("rollout-" + DAY + "T00-00-00-" + sid(1) + ".jsonl")
        self.ag = anti / sid(2) / "transcript.jsonl"
        self.cl = self.home / ".claude/projects/demo" / (sid(3)+".jsonl")
        self.servers = [server(pane(), pane(2, "agy", 2), pane(3, "claude", 3))]
        for mock in (patch.dict(os.environ, {"HOME":str(self.home), "PATH":"/usr/bin:/bin"}, clear=True),
                     patch.multiple(collect, HOME=self.home, REPORT_DIR=self.home/"reports",
                                    ROOTS=[("codex",codex), ("cli",anti)]),
                     patch.object(socket, "socket", side_effect=AssertionError("Unexpected socket"))):
            mock.start()
            self.addCleanup(mock.stop)
        append(self.cx, cx(T-200, 10000, 100))
        append(self.ag, ag(T-200, 1, 50))
        append(self.cl, cl(T-200, "before", 10))

    def read(self, at, enabled=True):
        with clock(at, self.servers) as read:
            collect.collect(self.state, self.scan, local_only=True)
            self.assertEqual(read.call_count, int(enabled))
        snap = json.loads((self.state/"summary.json").read_bytes())
        self.assertEqual(snap["remaining"], 0)
        self.assertFalse(snap["issues"])
        for filename in ("summary.json", "insights.json", "panel.json"):
            data = (self.state / filename).read_text()
            # The native discovery section includes the temporary home path.
            self.assertNotIn("herdr", data.replace(str(self.home), "<home>").lower())
            self.assertNotIn(PRIVATE, data)
        primary = snap["days"][DAY]
        return (*primary, sum(snap["extraDays"]["claude"][DAY].values()))

    def test_real_collector_incremental_append_and_opt_out(self):
        self.assertEqual(self.read(T-10, enabled=False), (100, 50, 10))
        self.assertFalse((self.state/usage.FILE).exists())
        usage.settings(self.state, "enable")
        self.assertEqual(self.read(T), (100, 50, 10))
        self.assertEqual(total(usage.settings(self.state, "status")), 0)
        append(self.cx, cx(T+10000, 10200, 200), cx(T+10000, 10200, 200), cx(T+23000, 10500, 300))
        append(self.ag, ag(T+16000, 2, 300))
        append(self.cl, cl(T+17000, "new", 40), cl(T+17000, "new", 40))
        self.assertEqual(self.read(T+GAP), (600, 350, 50))
        r = usage.settings(self.state, "status")
        self.assertEqual({v["tool"]: v["tokens"] for v in r["rows"]}, {"codex":500, "cli":300, "claude":40})
        self.assertEqual(self.read(T+2*GAP), (600, 350, 50))
        self.assertEqual(total(usage.settings(self.state, "status")), 840)
        usage.settings(self.state, "disable")
        append(self.cx, cx(T+2*GAP+14000, 10700, 200))
        self.assertEqual(self.read(T+3*GAP, enabled=False), (800, 350, 50))
        self.assertFalse((self.state/usage.FILE).exists())

    def test_moved_files_corrections_and_delayed_charge(self):
        usage.settings(self.state, "enable")
        self.read(T)
        self.cl.rename(self.cl.with_name("archived.jsonl"))
        append(self.cl, cl(T+2000, "before", 35))
        append(self.cx, cx(T-1, 10200, 200), cx(T+500, 10300, 50))
        append(self.ag, ag(T-5000, 10, 144))
        self.assertEqual(self.read(T+GAP), (400, 194, 35))
        self.assertEqual(total(usage.settings(self.state, "status")), 0)

    def test_conflicting_claude_mirror_prevents_assignment(self):
        usage.settings(self.state, "enable")
        self.read(T)
        first = cl(T+1000, "shared-message", 25)
        append(self.cl, first, dict(first, sessionId=sid(4)))
        self.assertEqual(self.read(T+GAP), (100, 50, 35))
        self.assertEqual(total(usage.settings(self.state, "status")), 0)

    def test_invalid_journal_cannot_block_native_collector(self):
        usage.settings(self.state, "enable")
        (self.state / usage.FILE).write_bytes(b"{}")
        self.assertEqual(self.read(T, enabled=False), (100, 50, 10))
        self.assertEqual((self.state / usage.FILE).read_bytes(), b"{}")

    def test_disabled_and_enabled_snapshots_are_identical(self):
        def capture():
            obj = {}
            for name in ("summary.json", "panel.json", "insights.json"):
                raw = json.loads((self.state/name).read_bytes())
                raw.pop("updated", None)
                obj[name] = raw
            return obj
        self.read(T-1000, enabled=False)
        before = capture()
        usage.settings(self.state, "enable")
        self.read(T)
        self.assertEqual(before, capture())
        self.servers[0][2]["protocol"] = 99
        self.read(T+GAP)
        self.assertEqual(usage.settings(self.state, "status")["phase"], "interrupted")
        self.assertEqual(before, capture())


if __name__ == "__main__":
    unittest.main(verbosity=2)
