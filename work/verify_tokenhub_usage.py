"""Exercise the documented DescribeUsageRankList JSON format."""

import json
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from tokenhub_usage import tokenhub_days


FIRST = int(datetime.fromisoformat('2026-12-07T00:00:00+08:00').timestamp())
DAY_SECONDS = 86400


def model(rank, key, totals):
    return {
        'Key': key, 'Name': key, 'Rank': rank,
        'Stats': {'TotalToken': sum(value for value in totals if value is not None)},
        'Series': {'TotalToken': json.dumps(totals),
                   'InputTotalToken': '[100, 100]', 'CacheTotalToken': '[40, 40]'},
    }


def response(rows, offset=0, total=None, **update):
    return {'Response': {
        'Dimension': 'model', 'MetricType': 'tokens',
        'MetricKeys': ['TotalToken', 'InputTotalToken', 'OutputTotalToken', 'CacheTotalToken'],
        'StartTime': '2026-12-07T00:00:00+08:00', 'EndTime': '2026-12-09T00:00:00+08:00',
        'Period': DAY_SECONDS, 'Offset': offset, 'Total': len(rows) if total is None else total,
        'Timestamps': [FIRST, FIRST + DAY_SECONDS],
        'TopList': rows, 'SortKey': 'TotalToken', **update,
    }}


class TokenHubUsageTests(unittest.TestCase):
    def test_daily_total_by_model_does_not_add_cache_or_missing_days(self):
        data = response([model(1, 'hy3', [190, None]), model(2, 'deepseek-v4-pro', [12, 49])])
        self.assertEqual(tokenhub_days(data), {
            '2026-12-07': {'hy3': 190, 'deepseek-v4-pro': 12},
            '2026-12-08': {'deepseek-v4-pro': 49},
        })

    def test_hourly_buckets_on_each_side_of_local_midnight(self):
        data = response([model(1, 'hy3', [3, 7])], Period=3600,
                        Timestamps=[FIRST + 23 * 3600, FIRST + DAY_SECONDS])
        self.assertEqual(tokenhub_days(data), {'2026-12-07': {'hy3': 3}, '2026-12-08': {'hy3': 7}})
        data['Response']['Timestamps'][0] += 1
        self.assertEqual(tokenhub_days(data), {})

    def test_partial_pages_rejected_and_complete_pages_combined_once(self):
        rows = [model(index, f'hy-model-{index:02}', [2, 1]) for index in range(1, 12)]
        page1 = response(rows[:10], total=11)
        page2 = response(rows[10:], offset=10, total=11)
        self.assertEqual(tokenhub_days(page1), {})
        self.assertEqual(tokenhub_days([page1, page1, page2]), {})
        days = tokenhub_days([page2, page1])
        self.assertEqual(len(days['2026-12-07']), 11)
        self.assertEqual(sum(days['2026-12-07'].values()), 22)

    def test_range_summary_and_wrong_unit_are_not_daily_tokens(self):
        for update in ({'MetricType': 'search'}, {'Dimension': 'apikey'},
                       {'Period': 0, 'Timestamps': []},
                       {'Timestamps': [FIRST + 8 * 3600, FIRST + DAY_SECONDS]}):
            with self.subTest(fields=update):
                self.assertEqual(tokenhub_days(response([model(1, 'hy3', [12, 19])], **update)), {})

    def test_malformed_and_incomplete_counts_reject_entire_response(self):
        for totals in ('[true, 4]', '[null, 4.5]', '[12]', '[12, -5]', 'not json'):
            with self.subTest(counts=totals):
                row = model(1, 'hy3', [12, 19])
                row['Series']['TotalToken'] = totals
                self.assertEqual(tokenhub_days(response([row])), {})


if __name__ == '__main__':
    unittest.main()
