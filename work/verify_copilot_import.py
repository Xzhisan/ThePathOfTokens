"""Verify GitHub's per-user Copilot NDJSON converts into isolated provider totals."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parent / 'src'
sys.path.insert(0, str(SRC))
from copilot_usage import read_billing_reports, read_reports


DAY = '2026-10-19'


def tokens(prompt, output):
    return {'token_usage': {'prompt_tokens_sum': prompt, 'output_tokens_sum': output}}


def client(name, prompt, output, models=()):
    return {'client': name, 'totals_by_model': list(models), **tokens(prompt, output)}


def model(name, prompt, output, custom=False):
    return {'model': name, 'model_selection_mode': 'user_selected',
            'is_custom_enterprise_model': custom, **tokens(prompt, output)}


def record(clients, **details):
    return {'user_id': 31, 'user_login': 'sample-user', 'day': DAY, 'enterprise_id': '20',
            'totals_by_client': clients, **details}


class CopilotReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def file(self, name, *rows):
        path = self.directory / name
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
        return path

    def test_per_user_models_and_daily_overlap(self):
        usage = record([
            client('vscode', 10, 8, [model('vendor-one', 5, 3), model('vendor-two', 3, 3),
                                     model('vendor-two', 2, 2, custom=True)]),
            client('copilot_cli', 25, 7, [model('vendor-one', 20, 5)]),
            client('github_app', 10, 15), client('opencode', 700, 300),
            client('claude_code', 700, 300), client('codex', 700, 300),
            client('other', 700, 300),
        ], totals_by_cli=tokens(25, 7), ai_credits_used=500,
           totals_by_local_byok=[{'surface': 'copilot_cli', **tokens(300, 100)}])
        other = record([client('vscode', 500, 500)])
        other.update(user_id=999, user_login='different-person')
        report = self.file('users-1-day.ndjson', usage, other)
        other_day = dict(usage, day='2026-10-20')
        monthly = self.file('users-28-day.ndjson', usage, other_day)
        totals = {'vendor-one': 33, 'vendor-two': 10, 'Copilot': 32}
        self.assertEqual(read_reports([report, monthly], 'SAMPLE-USER'),
                         {DAY: totals, '2026-10-20': totals})

    def test_supplied_login_is_required_and_overlap_stays_single_scope(self):
        a = self.file('org-one.ndjson', record([client('vscode', 1, 3)]))
        row = dict(record([client('vscode', 5, 7)]), organization_id='another-org')
        b = self.file('org-two.ndjson', row)
        with self.assertRaisesRegex(ValueError, 'disagree'):
            read_reports([a, b], 'sample-user')
        with self.assertRaisesRegex(ValueError, 'not found'):
            read_reports([a], 'somebody-else')

    def test_known_legacy_byok_subset(self):
        legacy = record(None, totals_by_cli=tokens(7, 4), totals_by_copilot_app=tokens(2, 1),
                        used_local_byok=True, totals_by_local_byok=[
                            {'surface': 'copilot_cli', **tokens(3, 2)},
                            {'surface': 'copilot_app', **tokens(1, 1)},
                        ])
        legacy.pop('totals_by_client')
        self.assertEqual(read_reports([self.file('legacy.ndjson', legacy)], 'sample-user'),
                         {DAY: {'Copilot': 7}})
        legacy.pop('totals_by_local_byok')
        with self.assertRaisesRegex(ValueError, 'No measured'):
            read_reports([self.file('unknown-byok.ndjson', legacy)], 'sample-user')

    def test_missing_and_inconsistent_model_details(self):
        usage = record([client('vscode', 5, 1, [model('invalid-breakdown', 9, 8)])])
        self.assertEqual(read_reports([self.file('report.ndjson', usage)], 'sample-user'),
                         {DAY: {'Copilot': 6}})

    def test_cli_output_holds_no_account_identity(self):
        usage = record([client('vscode', 5, 8)])
        report = self.directory / 'report.json'
        report.write_text(json.dumps([usage], indent=2), encoding='utf-8')
        output = self.directory / 'copilot.json'
        subprocess.run([sys.executable, SRC / 'copilot_usage.py', '--login', 'sample-user',
                        '--output', output, report], check=True, capture_output=True)
        self.assertEqual(json.loads(output.read_text()), {'version': 1, 'provider': 'copilot',
                                                          'days': {DAY: {'Copilot': 13}}})

    def test_billing_csv_uses_only_selected_user_copilot_tokens(self):
        report = self.directory / 'ai-usage.csv'
        with report.open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(['date', 'model', 'username', 'user_id', 'product', 'input', 'output',
                             'cache_read', 'cache_write', 'quantity', 'app_client_id'])
            writer.writerow([DAY, 'model-one', 'sample-user', '31', 'Copilot', 2, 3, 4, 5, 9000, ''])
            writer.writerow([DAY, 'model-two', 'sample-user', '31', 'Advanced Security', 20, 30, 40, 50, 0, ''])
            writer.writerow([DAY, 'model-two', 'colleague', '41', 'Copilot', 20, 30, 40, 50, 0, ''])
            writer.writerow([DAY, 'model-two', 'sample-user', '31', 'Copilot', 20, 30, 40, 50, 0, 'other-app'])
            writer.writerow([DAY, 'model-three', 'sample-user', '31', 'Copilot', '', '', '', '', 10, ''])
        self.assertEqual(read_billing_reports([report, report], 'SAMPLE-USER'),
                         {DAY: {'model-one': 14}})
        with self.assertRaisesRegex(ValueError, 'Expecting value'):
            read_reports([report], 'sample-user')

    def test_personal_billing_api_requires_one_day_and_exact_counts(self):
        date = '2026-12-07'
        row = {'product': 'Copilot AI Credits', 'model': 'model-name', 'netQuantity': 0,
               'tokenInput': 3, 'tokenOutput': 7, 'tokenCacheRead': 10, 'tokenCacheWrite': 4}
        api = {'user': 'sample-user', 'timePeriod': {'year': 2026, 'month': 12, 'day': 7},
               'usageItems': [row, dict(row, product='Advanced Security')]}
        report = self.file('api-response.json', api)
        output = self.directory / 'copilot.json'
        subprocess.run([sys.executable, SRC / 'copilot_usage.py', '--billing', '--login', 'sample-user',
                        '--output', output, report], check=True, capture_output=True)
        self.assertEqual(json.loads(output.read_text()), {'version': 1, 'provider': 'copilot',
                                                          'days': {date: {'model-name': 24}}})
        api['timePeriod'].pop('day')
        with self.assertRaisesRegex(ValueError, 'one day'):
            read_billing_reports([self.file('monthly-api-response.json', api)], 'sample-user')


if __name__ == '__main__':
    unittest.main(verbosity=2)
