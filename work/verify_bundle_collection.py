"""Exercise the collector shipped in a Mac app against a disposable, offline home."""
import argparse
import json
import os
import plistlib
from pathlib import Path
import subprocess
import tempfile

DAY = "2026-03-07"
STAMP = DAY + "T01:00:00Z"


def write(path, data, append=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a" if append else "w", encoding="utf-8") as stream:
        stream.write(json.dumps(data) + "\n")


def claude(root, key):
    write(root / ".claude/projects/test/session.jsonl", {
        "type": "assistant", "timestamp": STAMP, "requestId": key,
        "message": {"id": key, "role": "assistant", "model": "claude-fixture",
                    "usage": {"input_tokens": 3, "cache_read_input_tokens": 2, "output_tokens": 5}}
    }, append=True)


def gemini(root):
    write(root / ".gemini/tmp/test/chats/session-fixture.json", {
        "sessionId": "test", "messages": [{"id": "reply", "type": "gemini",
        "timestamp": STAMP, "model": "gemini-fixture", "tokens": {"input": 8, "output": 7, "total": 15}}]
    })


def run(args):
    bundled = args.bundle.resolve() / "Contents"
    script = bundled / "Resources/collect.py"
    scanner = bundled / "MacOS/token-scan"
    info = plistlib.loads((bundled / "Info.plist").read_bytes())
    prefix = info.get("TokenAtlasBundlePrefix", info["CFBundleIdentifier"])
    assert script.is_file() and os.access(scanner, os.X_OK), "Missing bundled collector or scanner"
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--deep", bundled.parent], check=True)
    with tempfile.TemporaryDirectory(prefix="tokenatlas-bundle-") as folder:
        temp = Path(folder)
        guard = temp / "sitecustomize.py"
        guard.write_text(
            "import os, sys\n"
            "def audit(event, args):\n"
            "    if event in ('socket.connect','socket.getaddrinfo','os.system','subprocess.Popen'):\n"
            "        if event == 'subprocess.Popen' and args[0] == os.environ['FIXTURE_SCANNER']: return\n"
            "        with open(os.environ['FIXTURE_VIOLATION'], 'a') as out: out.write(event + '\\n')\n"
            "        raise RuntimeError('unexpected external probe: ' + event)\n"
            "sys.addaudithook(audit)\n", encoding="utf-8")

        def check(home, expected):
            state = home / "Library/Application Support" / prefix
            violation = temp / "external-probe"
            env = {"HOME": str(home), "TMPDIR": str(temp), "PATH": str(temp / "empty-bin"),
                   "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(temp),
                   "FIXTURE_SCANNER": str(scanner), "FIXTURE_VIOLATION": str(violation)}
            # Same interpreter, args and default scanner path as Service.refreshWidget().
            subprocess.run(["/usr/bin/python3", script, "--state", state, "--local-only"],
                           cwd=home, env=env, check=True, timeout=45)
            assert not violation.exists(), "Collector attempted a live CLI or network request"
            snap = json.loads((state / "summary.json").read_bytes())
            assert snap["remaining"] == 0 and not snap["issues"] and not snap.get("adapterIssues"), snap.get("issues")
            amounts = {}
            for p, by_day in snap["extraDays"].items():
                for date, models in by_day.items():
                    for model, count in models.items():
                        amounts[(p, date, model)] = count
            assert amounts == {(p, DAY, p+"-fixture"): n for p,n in expected.items()}, amounts
            assert sum(sum(parts) for parts in snap["days"].values()) == 0, "Unexpected native tokens"
            assert {p for p,v in snap["sourceDiscovery"].items() if v["hasUsage"]} == set(expected)
            print(home.name, sum(amounts.values()), "tokens")

        for name in ("empty", "claude", "gemini", "import", "mixed"):
            home = temp / name
            home.mkdir()
            expected = {}
            if name in ("claude","mixed"):
                claude(home,"m1")
                expected["claude"] = 10
            if name in ("gemini","mixed"):
                gemini(home)
                expected["gemini"] = 15
            if name == "import":
                write(home / "Library/Application Support" / prefix / "providers/deepseek.json",
                      {"version":1, "provider":"deepseek", "days":{DAY:{"deepseek-fixture":37}}})
                expected["deepseek"] = 37
            check(home,expected)
            if name == "mixed":
                check(home,expected)
                claude(home,"m2")
                expected["claude"] = 20
                check(home,expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Path to the built .app")
    run(parser.parse_args())
