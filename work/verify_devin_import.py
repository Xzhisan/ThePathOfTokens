"""Verify granular-token Devin reports normalize without copying team member data."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parent / 'src'
sys.path.insert(0, str(SRC))
from devin_usage import devin_days, read_reports


DAY = '2026-06-15'


def row(user, model, day=DAY, **extra):
    return {
        'timestamp': day, 'user_id': user, 'user_email': 'fixture@example.com',
        'model_uid': model, 'consumption': {'message_count': 666, 'user_message_count': 77},
        'tokens': {'input_tokens': 5, 'cache_read_tokens': 9, 'cache_write_tokens': 4, 'output_tokens': 3},
        **extra,
    }


def report(rows, *, pending=None, team='test-team', strategy='DOLLARS'):
    return {'data': rows, 'pagination': {'next_page_cursor': pending},
            'metadata': {'billing_strategy': strategy, 'team_id': team}}


class DevinReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def file(self, name, data):
        path = self.directory / name
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def test_cache_inputs_and_output_count_once_for_selected_user(self):
        data = report([row('own', 'model-a'), row('own', 'model-b'), row('colleague', 'model-c')])
        self.assertEqual(devin_days(data, 'own'), {DAY: {'model-a': 21, 'model-b': 21}})
        self.assertEqual(devin_days(data, 'colleague'), {DAY: {'model-c': 21}})

    def test_other_units_and_unbound_or_partial_usage_are_rejected(self):
        for strategy in ('ACU', 'CREDITS'):
            with self.assertRaisesRegex(ValueError, 'DOLLARS'):
                devin_days(report([row('own', 'model')], strategy=strategy), 'own')
        values = row('own', 'model')
        values.pop('user_id')
        with self.assertRaisesRegex(ValueError, 'Group the report by user'):
            devin_days(report([values]), 'own')
        with self.assertRaisesRegex(ValueError, 'complete report'):
            devin_days(report([row('own', 'model')], pending='next'), 'own')
        with self.assertRaisesRegex(ValueError, 'daily granularity'):
            devin_days(report([row('own', 'model', day='2026-06')]), 'own')

    def test_overlap_and_cross_team(self):
        a = self.file('a.json', report([row('own', 'model')]))
        b = self.file('b.json', report([row('own', 'model'), row('own', 'model', day='2026-06-16')]))
        self.assertEqual(read_reports([a, b], 'own'), {DAY: {'model': 21}, '2026-06-16': {'model': 21}})
        other = self.file('other.json', report([row('own', 'model')], team='another-team'))
        with self.assertRaisesRegex(ValueError, 'one Devin team'):
            read_reports([a, other], 'own')
        conflict = self.file('conflict.json', report([row('own', 'another-model')]))
        with self.assertRaisesRegex(ValueError, 'disagree'):
            read_reports([a, conflict], 'own')

    def test_cli_import_records_only_aggregate_usage(self):
        source = self.file('source.json', report([row('own', 'model'), row('colleague', 'ignored-model')]))
        output = self.directory / 'devin.json'
        subprocess.run([sys.executable, SRC / 'devin_usage.py', '--user-id', 'own',
                        '--output', output, source], check=True, capture_output=True)
        self.assertEqual(json.loads(output.read_text()), {'version': 1, 'provider': 'devin',
                                                          'days': {DAY: {'model': 21}}})


if __name__ == '__main__':
    unittest.main(verbosity=2)
