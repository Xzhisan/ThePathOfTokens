"""Regression fixtures matching ModelArk's GetInferenceUsage response schema."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from ark_usage import UNKNOWN_MODEL, ark_days


def response(names, data):
    return {
        'ResponseMetadata': {'Action': 'GetInferenceUsage', 'Version': '2024-01-01'},
        'Result': {
            'Fields': [{'Name': name, 'Type': kind} for name, kind in names],
            'Data': data, 'DataCount': len(data),
        },
    }


class ArkUsageTests(unittest.TestCase):
    def test_official_hourly_result_indexes_fields_and_uses_reported_total(self):
        obj = response(
            [('AccountID', 'BIGINT'), ('ModelEndpoint', 'STRING'), ('Day', 'DATE'),
             ('Hour', 'STRING'), ('InputTokens', 'BIGINT'), ('OutputTokens', 'BIGINT'),
             ('ImageCount', 'BIGINT'), ('TotalTokens', 'BIGINT'), ('ReqCnt', 'BIGINT')],
            [['100', 'ep-a', '2025-09-18', '16', '3062', '914', '0', '3976', '1'],
             ['100', 'ep-a', '2025-09-17', '14', '6955', '1921', '0', '8876', '4'],
             ['100', 'ep-a', '2025-09-17', '18', '4', '3', '9', '7', '61']],
        )
        self.assertEqual(ark_days(obj), {
            '2025-09-18': {UNKNOWN_MODEL: 3976}, '2025-09-17': {UNKNOWN_MODEL: 8883},
        })

    def test_model_and_endpoint_dimensions_sum_once_per_partition(self):
        names = [('Day', 'DATE'), ('ModelName', 'STRING'), ('TotalTokens', 'BIGINT'),
                 ('ModelEndpoint', 'STRING'), ('ReqCnt', 'BIGINT')]
        data = [
            ['2026-12-08', 'doubao-a', '50', 'ep-one', '1'],
            ['2026-12-08', 'doubao-a', '60', 'ep-two', '1'],
            ['2026-12-08', 'doubao-b', 2, 'ep-three', 20],
            ['2026-12-08', 'doubao-a', 50, 'ep-one', 1],
        ]
        self.assertEqual(ark_days(response(names, data)), {
            '2026-12-08': {'doubao-a': 110, 'doubao-b': 2},
        })
        data[-1][2] = 51
        self.assertEqual(ark_days(response(names, data)), {})

    def test_invalid_counts_dates_and_mixed_time_granularity_reject_entire_file(self):
        names = [('Day', 'DATE'), ('Hour', 'STRING'), ('TotalTokens', 'BIGINT')]
        valid = ['2026-12-08', '03', '10']
        for bad in (
            ['2026-12-08', '', '10'], ['2026-12-08', '24', '10'],
            ['2026-02-30', '03', '10'], ['2026-12-08', '04', False],
            ['2026-12-08', '04', '1.2'], ['2026-12-08', '04', '1,002'],
        ):
            with self.subTest(row=bad):
                self.assertEqual(ark_days(response(names, [valid, bad])), {})
        obj = response(names, [valid])
        obj['Result']['DataCount'] = 2
        self.assertEqual(ark_days(obj), {})

    def test_balance_and_unrecognized_actions_are_not_use(self):
        obj = response([('Day', 'DATE'), ('Balance', 'BIGINT')], [['2026-12-08', '100']])
        self.assertEqual(ark_days(obj), {})
        obj = response([('Day', 'DATE'), ('TotalTokens', 'BIGINT')], [['2026-12-08', '100']])
        obj['ResponseMetadata']['Action'] = 'GetOtherUsage'
        self.assertEqual(ark_days(obj), {})


if __name__ == '__main__':
    unittest.main()
