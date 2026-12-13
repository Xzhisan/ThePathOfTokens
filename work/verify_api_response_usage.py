"""Regression cases for exact official response usage and incremental deduplication."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent/'src'))
from api_response_usage import collect


def completion(key='request-1'):
    return {'id': key, 'object': 'chat.completion', 'model': 'deepseek-chat',
            'created': int(datetime.fromisoformat('2026-03-01T16:01:00+00:00').timestamp()),
            'usage': {'total_tokens': 21, 'prompt_tokens': 16, 'prompt_cache_hit_tokens': 12,
                      'completion_tokens': 5}, 'choices': [{'message': {'content': 'private-example'}}]}


class OfficialResponses(unittest.TestCase):
    def test_mixed_and_incremental_capture(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            primary, copy = root/'usage.jsonl', root/'copy.json'
            native = root/'hunyuan.json'
            first = completion()
            response = {'object': 'response', 'status': 'completed', 'id': 'res_2', 'model': 'deepseek-reasoner',
                        'created_at': first['created'], 'usage': {'total_tokens': 15}}
            partial = dict(completion('res_3'), object='chat.completion.chunk', usage=None)
            final = dict(partial, usage={'total_tokens': 7})
            primary.write_text('\n'.join(map(json.dumps, [first, response, partial])) + '\n')
            with primary.open('a') as handle:
                handle.write(json.dumps(final)[:-2])
            copy.write_text(json.dumps(first))
            native.write_text(json.dumps({'Response': {
                'Created': first['created'], 'Id': 'req-native', 'Usage': {'TotalTokens': 42}}}))
            custom = {'deepseek': [primary, copy], 'hunyuan': [native]}
            expected = {'deepseek': {'2026-03-02': {'deepseek-chat': 21, 'deepseek-reasoner': 15}},
                        'hunyuan': {'2026-03-02': {'未注明模型': 42}}}
            self.assertEqual(collect(root, root, custom)[0], expected)
            with primary.open('a') as handle:
                handle.write(json.dumps(final)[-2:] + '\n')
            expected['deepseek']['2026-03-02']['deepseek-chat'] += 7
            for _ in range(2):
                self.assertEqual(collect(root, root, custom)[0], expected)
            self.assertEqual(collect(root, root, {})[0], expected)
            self.assertNotIn(b'private-example', (root/'api-response-usage.sqlite').read_bytes())
            self.assertNotIn(b'request-1', (root/'api-response-usage.sqlite').read_bytes())

    def test_no_activity_from_balances_wrong_provider_or_nonterminal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root/'unknown.json'
            path.write_text(json.dumps([
                {'total_balance': 50}, dict(completion(), model='gpt-example'),
                {'object': 'response', 'id': 'still-going', 'status': 'in_progress', 'model': 'deepseek-x',
                 'created_at': completion()['created'], 'usage': {'total_tokens': 12}}]))
            self.assertEqual(collect(root, root, {'deepseek': [path]}), ({}, {}, []))


if __name__ == '__main__':
    unittest.main()
