"""Run the public collection entry point against documented agent and API records."""
import argparse
import json
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import verify_api_response_usage as api
import verify_ark_usage as ark
import verify_codebuddy_usage as codebuddy
import verify_opencode_usage as opencode
import verify_tokenhub_usage as tokenhub
import verify_vscode_agent_usage as editor


def verify(resources):
    with tempfile.TemporaryDirectory(prefix='tokenatlas-public-coverage-') as temp:
        home = Path(temp)
        state = home/'state'
        state.mkdir()
        environment = {'HOME': str(home), 'PATH': str(home/'no-bin'), 'PYTHONDONTWRITEBYTECODE': '1'}

        def run(script, *args, env=None):
            subprocess.run(['/usr/bin/python3', resources/script, *args], env=env or environment,
                           check=True, timeout=45)

        paths = {}
        for provider, row in (
            ('deepseek', api.completion()),
            ('hunyuan', {'Response': {'Created': api.completion()['created'], 'Id': 'ref-123',
                                      'Usage': {'TotalTokens': 42}}}),
        ):
            file = home/(provider+'-response.json')
            file.write_text(json.dumps(row))
            paths[provider] = [str(file)]
        work = home/(codebuddy.METER_DAY+'-codebuddy.jsonl')
        codebuddy.write(work, [codebuddy.event(codebuddy.stage(input_tokens=9, output_tokens=6))])
        paths['codebuddy'] = [str(work)]
        (state/'source-paths.json').write_text(json.dumps(paths))

        sample_exports = [
            ('ark', ark.response([('Day','DATE'),('ModelName','STRING'),('TotalTokens','BIGINT')],
                                 [['2026-05-01','doubao-fixture','40']])),
            ('tokenhub', tokenhub.response([tokenhub.model(1,'hy3',[92,None])])),
            ('copilot', {'version':1,'provider':'copilot','days':{'2026-02-17':{'copilot-fixture':47}}}),
            ('devin', {'version':1,'provider':'devin','days':{'2026-02-17':{'devin-fixture':51}}}),
        ]
        for name, data in sample_exports:
            export = home/(name+'.json')
            export.write_text(json.dumps(data))
            for _ in range(2):
                run('providers.py', export, state)

        for name, folder, count in (
            ('cline','saoudrizwan.claude-dev',11), ('roocode','rooveterinaryinc.roo-cline',12),
            ('kilocode','kilocode.kilo-code',13),
        ):
            path = home/'Library/Application Support/Code/User/globalStorage'/folder/'tasks/task/ui_messages.json'
            editor.save(path, [editor.say('api_req_started', editor.BEFORE, tokensIn=count,
                                          modelId=name+'-fixture')])

        # Same-day Kilo extension and Kilo SQLite cover different requests.
        kilo = home/'.local/share/kilo/kilo.db'
        with closing(opencode.first_version(kilo)) as db, db:
            opencode.message(db, 'kilo-new', editor.BEFORE, 17)
        open_db = home/'custom/open-state.sqlite3'
        with closing(opencode.first_version(open_db)) as db, db:
            opencode.message(db, 'open-first', opencode.TIME, 73)

        expected = {'deepseek': 21, 'hunyuan': 42, 'codebuddy': 15,
                    'doubao': 40, 'tokenhub': 92, 'copilot': 47, 'devin': 51,
                    'cline': 11, 'roocode': 12, 'kilocode': 30, 'opencode': 73}

        def check(env):
            run('collect.py', '--state', state, '--local-only', env=env)
            snapshot = json.loads((state/'summary.json').read_bytes())
            assert not snapshot['days'], snapshot['days']
            assert not snapshot['issues'] and not snapshot['adapterIssues'], snapshot
            totals = {p: sum(sum(row.values()) for row in days.values())
                      for p, days in snapshot['extraDays'].items()}
            assert totals == expected, totals
            assert {p for p, row in snapshot['sourceDiscovery'].items() if row['hasUsage']} == set(expected)

        check({**environment, 'OPENCODE_DB': str(open_db)})
        check(environment)
        with closing(sqlite3.connect(open_db)) as db, db:
            opencode.message(db, 'open-second', opencode.TIME, 27)
        expected['opencode'] += 27
        check(environment)
        work.unlink()
        check(environment)
        print(f'{len(expected)} sources, {sum(expected.values())} exact fixture tokens in a clean home')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resources', type=Path, default=Path(__file__).resolve().parent/'src')
    verify(parser.parse_args().resources.resolve())
