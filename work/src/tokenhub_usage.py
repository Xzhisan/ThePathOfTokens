"""Read saved Tencent Cloud TokenHub DescribeUsageRankList time series."""

import json
from datetime import datetime, timedelta, timezone


UTC8 = timezone(timedelta(hours=8))
PERIODS = (60, 300, 3600, 86400)
PAGE_SIZE = 10
MAX_COUNT = 10**15
MAX_MODELS = 200


def _interval_days(response):
    """Keep only timestamp buckets that can be attributed to one UTC+8 day."""
    period = response.get('Period')
    timestamps = response.get('Timestamps')
    if type(period) is not int or period not in PERIODS or not isinstance(timestamps, list):
        raise ValueError('Invalid TokenHub period or timestamps')
    start, end = (datetime.fromisoformat(response[name].replace('Z', '+00:00'))
                  for name in ('StartTime', 'EndTime'))
    if start.utcoffset() is None or end.utcoffset() is None or start >= end:
        raise ValueError('Invalid TokenHub date range')
    days = []
    previous = None
    for stamp in timestamps:
        if type(stamp) is not int or (previous is not None and stamp - previous < period):
            raise ValueError('Overlapping TokenHub buckets')
        first = datetime.fromtimestamp(stamp, UTC8)
        last = datetime.fromtimestamp(stamp + period - 1, UTC8)
        if not start <= first < end or first.date() != last.date():
            raise ValueError('TokenHub bucket has no unambiguous UTC+8 day')
        days.append(first.date().isoformat())
        previous = stamp
    return days


def _model_series(row, length):
    series = row.get('Series')
    stats = row.get('Stats')
    if stats is not None and not isinstance(stats, dict):
        raise ValueError('Invalid TokenHub statistics')
    aggregate = (stats or {}).get('TotalToken')
    if series is None and aggregate == 0:
        return [None] * length
    if not isinstance(series, dict) or not isinstance(series.get('TotalToken'), str):
        raise ValueError('Missing TokenHub token series')
    values = json.loads(series['TotalToken'])
    if not isinstance(values, list) or len(values) != length:
        raise ValueError('TokenHub token series does not match timestamps')
    measured = [value for value in values if value is not None]
    if any(type(value) is not int or not 0 <= value <= MAX_COUNT for value in measured):
        raise ValueError('Invalid TokenHub token count')
    if aggregate is not None and (type(aggregate) is not int or aggregate != sum(measured)):
        raise ValueError('TokenHub total disagrees with its time series')
    return values


def tokenhub_days(obj):
    """Convert one response or complete same-query response pages to daily model totals."""
    pages = obj if isinstance(obj, list) else [obj]
    window = None
    days = {}
    models = set()
    offsets = set()
    try:
        for page in pages:
            response = page['Response']
            keys = response.get('MetricKeys')
            if (response.get('Error') or response.get('Dimension') != 'model'
                    or response.get('MetricType') != 'tokens'
                    or not isinstance(keys, list) or 'TotalToken' not in keys):
                return {}
            total, offset = response['Total'], response['Offset']
            rows = response['TopList']
            if (type(total) is not int or not 0 < total <= MAX_MODELS
                    or type(offset) is not int or not 0 <= offset < total or offset % PAGE_SIZE
                    or offset in offsets or not isinstance(rows, list)
                    or len(rows) != min(PAGE_SIZE, total - offset)):
                return {}
            offsets.add(offset)
            params = tuple(response.get(name) for name in (
                'StartTime', 'EndTime', 'Period', 'Timestamps', 'ViewName', 'SortKey', 'Total', 'TotalStats',
            ))
            if window is None:
                date_keys = _interval_days(response)
                if not date_keys:
                    return {}
                window = params
            elif window != params:
                return {}
            for rank, row in enumerate(rows, offset + 1):
                model = row['Key']
                if (type(row['Rank']) is not int or row['Rank'] != rank
                        or not isinstance(model, str) or not 0 < len(model.strip()) <= 100):
                    return {}
                model = model.strip()
                if model in models:
                    return {}
                models.add(model)
                for day, tokens in zip(date_keys, _model_series(row, len(date_keys))):
                    if tokens is not None:
                        counts = days.setdefault(day, {})
                        counts[model] = counts.get(model, 0) + tokens
                        if counts[model] > MAX_COUNT:
                            return {}
        if window is None or len(models) != total:
            return {}
        return days if sum(sum(bucket.values()) for bucket in days.values()) < 10**17 else {}
    except (AttributeError, IndexError, KeyError, OSError, OverflowError, TypeError, ValueError):
        return {}
