"""Read saved GetInferenceUsage responses from Volcano Engine's ModelArk API."""

from datetime import date


MAX_COUNT = 10**15
DIMENSIONS = (
    'AccountID', 'AuthToken', 'ApikeyID', 'ModelUnitID', 'BillingStatus',
    'ModelName', 'ModelVersion', 'ModelEndpoint', 'BatchJobID', 'EndpointName',
    'BatchType', 'WindowMatchOrder', 'WindowDescription', 'WindowMaxInputTokens',
    'WindowMaxOutputTokens',
)
UNKNOWN_MODEL = '未注明模型'


def integer(value, maximum):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 16:
        value = int(value)
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError('Invalid ModelArk numeric field')
    return value


def ark_days(obj):
    """Convert one official response into UTC+8 daily model totals, without storing account dimensions."""
    if not isinstance(obj, dict):
        return {}
    metadata = obj.get('ResponseMetadata')
    if not isinstance(metadata, dict) or metadata.get('Action') != 'GetInferenceUsage' or metadata.get('Error'):
        return {}
    result = obj.get('Result')
    if not isinstance(result, dict):
        return {}
    fields, rows = result.get('Fields'), result.get('Data')
    if not isinstance(fields, list) or not isinstance(rows, list):
        return {}
    names = [field.get('Name') if isinstance(field, dict) else None for field in fields]
    if not all(isinstance(name, str) and name for name in names) or len(set(names)) != len(names):
        return {}
    if 'Day' not in names or 'TotalTokens' not in names:
        return {}
    count = result.get('DataCount', len(rows))
    if type(count) is not int or count != len(rows):
        return {}

    days = {}
    seen = {}
    grain = None
    dimensions = [name for name in DIMENSIONS if name in names]
    for values in rows:
        if not isinstance(values, list) or len(values) != len(names):
            return {}
        row = dict(zip(names, values))
        day = row['Day']
        try:
            if date.fromisoformat(day).isoformat() != day:
                return {}
            total = integer(row['TotalTokens'], MAX_COUNT)
            hour_value = row.get('Hour')
            hour = None if hour_value is None or hour_value == '' else integer(hour_value, 23)
        except (TypeError, ValueError):
            return {}
        # An official query picks a single granularity. Mixing them can count a day twice.
        hourly = hour is not None
        if grain is not None and grain != hourly:
            return {}
        grain = hourly

        model = row.get('ModelName')
        if model is not None and (not isinstance(model, str) or len(model) > 100):
            return {}
        model = (model or '').strip() or UNKNOWN_MODEL
        partition = tuple(row[name] for name in dimensions)
        if any(value is not None and type(value) not in (str, int) for value in partition):
            return {}
        key = (day, hour, *partition)
        if key in seen:
            if seen[key] != total:
                return {}
            continue
        seen[key] = total
        bucket = days.setdefault(day, {})
        bucket[model] = bucket.get(model, 0) + total
        if bucket[model] > MAX_COUNT or len(bucket) > 200:
            return {}
    return days if sum(sum(bucket.values()) for bucket in days.values()) < 10**17 else {}
