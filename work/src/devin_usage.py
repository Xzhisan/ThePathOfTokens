"""Convert saved Devin Desktop Analytics consumption reports into provider JSON."""

import argparse
import datetime as dt
import json
from pathlib import Path

from providers import MAX_COUNT, atomic_import, import_days


TOKEN_FIELDS = ('input_tokens', 'cache_read_tokens', 'cache_write_tokens', 'output_tokens')


def devin_days(report, user_id):
    """Read daily, user-grouped rows from one complete granular-token report."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError('Choose one Devin user ID')
    metadata = report.get('metadata') if isinstance(report, dict) else None
    if not isinstance(metadata, dict) or metadata.get('billing_strategy') != 'DOLLARS':
        raise ValueError('The report must use the documented DOLLARS token strategy')
    paging = report.get('pagination')
    if not isinstance(paging, dict) or paging.get('next_page_cursor'):
        raise ValueError('Download a complete report using a shorter date range')
    rows = report.get('data')
    if not isinstance(rows, list):
        raise ValueError('Invalid Devin consumption report')
    days = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('user_id'), str):
            raise ValueError('Group the report by user to isolate personal usage')
        if row['user_id'] != user_id:
            continue
        if any(row.get(dim) is not None for dim in ('session_id', 'ide', 'ide_version', 'os')):
            raise ValueError('Use daily grouping by user and model_uid')
        day = row.get('timestamp')
        try:
            valid_day = isinstance(day, str) and dt.date.fromisoformat(day).isoformat() == day
        except ValueError:
            valid_day = False
        if not valid_day:
            raise ValueError('Download the report with daily granularity')
        model = row.get('model_uid')
        if model is None:
            model = 'Devin'
        if not isinstance(model, str) or not 0 < len(model) <= 100 or not model.isprintable():
            raise ValueError('Invalid Devin model UID')
        tokens = row.get('tokens')
        if not isinstance(tokens, dict):
            raise ValueError('The measured token fields are missing')
        counts = [tokens.get(field) for field in TOKEN_FIELDS]
        if any(type(count) is not int or not 0 <= count <= MAX_COUNT for count in counts):
            raise ValueError('Invalid Devin token counts')
        models = days.setdefault(day, {})
        if model in models:
            raise ValueError('The report repeats a date and model. Use daily grouping by user and model_uid.')
        models[model] = sum(counts)
    return days


def read_reports(paths, user_id):
    days = {}
    team_id = None
    for path in paths:
        with path.open(encoding='utf-8-sig') as file:
            report = json.load(file)
        by_day = devin_days(report, user_id)
        team = report['metadata'].get('team_id')
        if not isinstance(team, str) or not team or (team_id is not None and team_id != team):
            raise ValueError('Select reports from one Devin team')
        team_id = team
        for day, counts in by_day.items():
            if day in days and days[day] != counts:
                raise ValueError('Devin reports disagree for the same date. Select one complete daily report.')
            days[day] = counts
    measured = {day: counts for day, counts in sorted(days.items()) if any(counts.values())}
    if not measured:
        raise ValueError('No measured Devin tokens for the selected user')
    if import_days(measured) != measured:
        raise ValueError('Devin totals exceed the provider format limits')
    return measured


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user-id', required=True, help='Devin auth UID to select from the report')
    parser.add_argument('--output', required=True, type=Path, help='TokenAtlas report output, e.g. devin.json')
    parser.add_argument('reports', nargs='+', type=Path, help='Complete daily v2 consumption JSON reports')
    args = parser.parse_args()
    try:
        if any(args.output.resolve() == path.resolve() for path in args.reports):
            raise ValueError('Choose an output separate from the source report')
        days = read_reports(args.reports, args.user_id)
        atomic_import(args.output, {'version': 1, 'provider': 'devin', 'days': days})
    except (OSError, ValueError) as error:
        if type(error) is ValueError:
            parser.exit(1, f'{error}\n')
        parser.exit(1, 'Could not read a valid report or write the output.\n')


if __name__ == '__main__':
    main()
