"""Exercise VS Code extension requests, Cline SDK metrics, and historical retention."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent/'src'))
import vscode_agent_usage as usage


def stamp(iso):
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


BEFORE = stamp('2026-02-17T15:59:59+00:00')
AFTER = stamp('2026-02-17T16:00:01+00:00')


def say(kind, when, **counts):
    return {'ts': when, 'type': 'say', 'say': kind, 'text': json.dumps(counts)}


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding='utf-8-sig')


class VSCodeUsageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.home = root/'home'
        self.state = root/'state'
        self.hosts = self.home/'Library/Application Support'
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def total(self, custom=None):
        activity = {}
        totals, paths, issues = usage.collect(self.home, self.state, custom, activity_days=activity)
        self.assertEqual(issues, [])
        return totals, paths, activity

    def test_editor_profiles_mixed_sources_and_duplicate_task_copies(self):
        relative = Path('globalStorage/RooVeterinaryInc.roo-cline/tasks/roo-task/ui_messages.json')
        rows = [
            say('api_req_started', BEFORE),
            say('api_req_finished', AFTER, tokensIn=30, tokensOut=7, cacheReads=5, cacheWrites=2, modelId='claude-sonnet'),
            say('api_req_started', AFTER, tokensIn=6, tokensOut=2),
            say('api_req_started', AFTER, tokensIn=6, tokensOut=2),
            say('api_req_started', AFTER+2000, cost=1.50),
            say('api_req_started', AFTER+3000, tokensIn=-10, tokensOut=True),
            say('deleted_api_reqs', AFTER+4000, tokensIn=999),
        ]
        save(self.hosts/'Code/User/profiles/team'/relative, rows)
        save(self.hosts/'VSCodium/User'/relative, rows)
        save(self.hosts/'Cursor/User/globalStorage/kilocode.kilo-code/tasks/kilo-task/ui_messages.json',
             [say('api_req_started', AFTER, tokensIn=18, tokensOut=3, modelId='deepseek-v4')])
        totals, paths, activity = self.total()
        self.assertEqual(totals, {
            'roocode': {'2026-02-17': {'claude-sonnet': 44}, '2026-02-18': {usage.UNKNOWN: 8}},
            'kilocode': {'2026-02-18': {'deepseek-v4': 21}},
        })
        self.assertEqual(activity, {'roocode': '2026-02-18', 'kilocode': '2026-02-18'})
        self.assertEqual(len(paths['roocode']), 2)

    def test_cline_sdk_cache_and_migrated_legacy_task(self):
        legacy = self.home/'.cline/data/tasks/cline-task/ui_messages.json'
        save(legacy, [say('api_req_started', BEFORE, tokensIn=70, tokensOut=15, cacheReads=30)])
        session = self.home/'.cline/data/sessions/cline-task'
        save(session/'cline-task.json', {'metadata': {'legacyTask': True}})
        def message(event, when, provider, data=None):
            row = {'id': event, 'role': 'assistant', 'ts': when, 'content': [{'type': 'text', 'text': 'private text'}],
                   'modelInfo': {'id': 'claude-sonnet', 'provider': provider}}
            if data is not None:
                row['metrics'] = data
            return row
        save(session/'cline-task.messages.json', {
            'version': 1, 'sessionId': 'cline-task', 'messages': [
                message('migrated', BEFORE, 'unknown', {'inputTokens': 100, 'outputTokens': 15, 'cacheReadTokens': 30}),
                message('intermediate', AFTER, 'anthropic'),
                message('complete', AFTER, 'anthropic', {'inputTokens': 35, 'outputTokens': 15,
                                                           'cacheReadTokens': 13, 'cacheWriteTokens': 7}),
            ],
        })
        totals, _, _ = self.total()
        self.assertEqual(totals['cline'], {
            '2026-02-17': {usage.UNKNOWN: 115}, '2026-02-18': {'claude-sonnet': 50},
        })
        database = self.state/'vscode-agent-usage-v1.sqlite'
        self.assertNotIn(b'private text', database.read_bytes())
        self.assertNotIn(b'cline-task', database.read_bytes())

    def test_custom_file_preserves_history_and_retries_partial_write(self):
        file = self.home/'manual-source/task/ui_messages.json'
        save(file, [say('api_req_started', BEFORE, tokensIn=11)])
        custom = {'roocode': [file]}
        totals, _, _ = self.total(custom)
        # Stable records don't require another JSON read or a full transcript parse.
        with patch.object(usage, 'read_json', side_effect=AssertionError('same file reread')):
            self.assertEqual(self.total(custom)[0], totals)
        file.write_text('[{', encoding='utf-8')
        actual, _, issues = usage.collect(self.home, self.state, custom)
        self.assertEqual(actual, totals)
        self.assertTrue(issues)
        save(file, [say('api_req_started', BEFORE, tokensIn=11), say('api_req_started', AFTER, tokensOut=7)])
        actual, _, _ = self.total(custom)
        self.assertEqual(actual['roocode']['2026-02-18'], {usage.UNKNOWN: 7})
        file.unlink()
        self.assertEqual(self.total()[0], actual)


if __name__ == '__main__':
    unittest.main()
