"""Convert GitHub Copilot per-user metrics or AI usage billing reports into provider JSON."""

import argparse
from collections import Counter
import csv
import datetime as dt
import json
from pathlib import Path
import re

from providers import MAX_COUNT, atomic_import, import_days


COPILOT_CLIENTS = frozenset((
    'vscode', 'visualstudio', 'jetbrains', 'eclipse', 'xcode', 'copilot_cli',
    'github_app', 'cloud_agent', 'code_review', 'github_web', 'github_mobile',
    'github_desktop',
))
UNKNOWN_MODEL = 'Copilot'
BILLING_PRODUCTS = ('copilot', 'copilot ai credits')
BILLING_CSV_FIELDS = ('input', 'output', 'cache_read', 'cache_write')
BILLING_JSON_FIELDS = ('tokenInput', 'tokenOutput', 'tokenCacheRead', 'tokenCacheWrite')


def token_pair(row):
    usage = row.get('token_usage')
    if not isinstance(usage, dict):
        return None
    values = usage.get('prompt_tokens_sum'), usage.get('output_tokens_sum')
    if not all(type(value) is int and 0 <= value <= MAX_COUNT for value in values):
        return None
    return values


def model_totals(row, total):
    models = Counter()
    entries = row.get('totals_by_model')
    if isinstance(entries, list):
        for entry in entries:
            value = token_pair(entry) if isinstance(entry, dict) else None
            if value is None:
                continue
            name = entry.get('model')
            if (not isinstance(name, str) or name in ('unknown', 'other')
                    or not 0 < len(name) <= 100 or not name.isprintable()):
                name = UNKNOWN_MODEL
            if sum(value):
                models[name] += sum(value)
    if sum(models.values()) > total:
        models.clear()  # The client total is authoritative if its breakdown disagrees.
    if remaining := total - sum(models.values()):
        models[UNKNOWN_MODEL] += remaining
    return models


def legacy_tokens(report):
    """Read historical CLI/app telemetry only when their BYOK subset is known."""
    byok = report.get('totals_by_local_byok')
    if byok is None and report.get('used_local_byok') is False:
        byok = []
    if not isinstance(byok, list) or any(
            not isinstance(row, dict) or not isinstance(row.get('surface'), str) for row in byok):
        return Counter()
    if report.get('used_local_byok') is True and not byok:
        return Counter()
    total = 0
    for field, surface in (('totals_by_cli', 'copilot_cli'), ('totals_by_copilot_app', 'copilot_app')):
        parent = report.get(field)
        tokens = token_pair(parent) if isinstance(parent, dict) else None
        if tokens is None:
            continue
        rows = [row for row in byok if row.get('surface') == surface]
        parts = [token_pair(row) for row in rows]
        if any(part is None for part in parts):
            continue
        prompt, output = tokens
        prompt -= sum(part[0] for part in parts)
        output -= sum(part[1] for part in parts)
        if min(prompt, output) >= 0:
            total += prompt + output
    return Counter({UNKNOWN_MODEL: total}) if total else Counter()


def totals_for_user_day(report):
    clients = report.get('totals_by_client')
    if clients is None:
        return legacy_tokens(report)
    if not isinstance(clients, list):
        raise ValueError('Invalid Copilot client totals')
    models = Counter()
    seen = set()
    for client in clients:
        if not isinstance(client, dict):
            continue
        name = client.get('client')
        if not isinstance(name, str) or name not in COPILOT_CLIENTS:
            continue
        tokens = token_pair(client)
        if name in seen or tokens is None:
            raise ValueError('Invalid or repeated Copilot client totals')
        seen.add(name)
        models.update(model_totals(client, sum(tokens)))
    return models


def records(path):
    with path.open(encoding='utf-8-sig') as report:
        first = next((line for line in report if line.strip()), '')
        if first.lstrip().startswith('['):
            report.seek(0)
            yield from json.load(report)
        elif first:
            yield json.loads(first)
            for line in report:
                if line.strip():
                    yield json.loads(line)


def login_key(login):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9-]{0,38}', login):
        raise ValueError('Provide a GitHub username')
    return login.casefold()


def checked_day(day):
    try:
        if isinstance(day, str) and dt.date.fromisoformat(day).isoformat() == day:
            return day
    except ValueError:
        pass
    raise ValueError('Invalid Copilot report day')


def add_complete_day(days, day, counts):
    if day in days and days[day] != counts:
        raise ValueError('Reports disagree for the same date. Choose one report scope per date.')
    days[day] = counts


def validate_days(days):
    measured = {day: counts for day, counts in sorted(days.items()) if counts}
    if not measured:
        raise ValueError('No measured Copilot tokens for the selected user')
    if import_days(measured) != measured:
        raise ValueError('Copilot totals exceed the provider format limits')
    return measured


def read_reports(paths, login):
    """Return one selected user's daily model totals in the report's original calendar."""
    selected = login_key(login)
    account = None
    days = {}
    for path in paths:
        for row in records(path):
            if not isinstance(row, dict):
                raise ValueError('Expected Copilot per-user daily report records')
            username = row.get('user_login')
            if not isinstance(username, str) or username.casefold() != selected:
                continue
            user = row.get('user_id')
            if type(user) is not int or user <= 0 or (account is not None and user != account):
                raise ValueError('Conflicting Copilot user identities')
            account = user
            add_complete_day(days, checked_day(row.get('day')), dict(totals_for_user_day(row)))
    if account is None:
        raise ValueError('The selected user was not found in the per-user reports')
    return validate_days(days)


def is_copilot_billing_row(row):
    product = row.get('product')
    return isinstance(product, str) and product.casefold() in BILLING_PRODUCTS


def billing_model(row):
    name = row.get('model')
    return name if isinstance(name, str) and 0 < len(name) <= 100 and name.isprintable() else UNKNOWN_MODEL


def add_billing_row(days, day, name, counts):
    if not all(type(count) is int and 0 <= count <= MAX_COUNT for count in counts):
        return
    models = days.setdefault(day, {})
    if name in models and models[name] != sum(counts):
        raise ValueError('Billing rows disagree for the same model and date')
    models[name] = sum(counts)


def billing_csv(file, selected):
    reader = csv.DictReader(file)
    required = ('date', 'product', 'model', 'username', 'user_id', *BILLING_CSV_FIELDS)
    if not set(required).issubset(reader.fieldnames or []):
        raise ValueError('Choose the full GitHub AI usage CSV with its token detail columns')
    days, account = {}, None
    for row in reader:
        username = row.get('username')
        if (not isinstance(username, str) or username.casefold() != selected
                or not is_copilot_billing_row(row) or row.get('app_client_id')):
            continue
        user = row.get('user_id')
        if not re.fullmatch(r'[0-9]+', user or '') or (account is not None and user != account):
            raise ValueError('Conflicting Copilot billing identities')
        account = user
        values = [row.get(field) for field in BILLING_CSV_FIELDS]
        if all(re.fullmatch(r'[0-9]{1,16}', value or '') for value in values):
            add_billing_row(days, checked_day(row.get('date')), billing_model(row), tuple(map(int, values)))
    return days, account


def billing_api(report, selected):
    user = report.get('user') if isinstance(report, dict) else None
    if not isinstance(user, str) or user.casefold() != selected:
        raise ValueError('Choose a personal billing API response for the selected user')
    period = report.get('timePeriod')
    parts = [period.get(part) for part in ('year', 'month', 'day')] if isinstance(period, dict) else []
    if len(parts) != 3 or any(type(value) is not int for value in parts):
        raise ValueError('Request the billing API report for one day using year, month and day')
    try:
        day = dt.date(*parts).isoformat()
    except ValueError:
        raise ValueError('Invalid Copilot billing report day') from None
    rows = report.get('usageItems')
    if not isinstance(rows, list):
        raise ValueError('Invalid Copilot billing report')
    days = {}
    for row in rows:
        if isinstance(row, dict) and is_copilot_billing_row(row):
            add_billing_row(days, day, billing_model(row), [row.get(field) for field in BILLING_JSON_FIELDS])
    return days


def read_billing_reports(paths, login):
    selected = login_key(login)
    days, account = {}, None
    for path in paths:
        with path.open(encoding='utf-8-sig', newline='') as file:
            if path.suffix.lower() == '.csv':
                report, user = billing_csv(file, selected)
                if user is not None and account is not None and user != account:
                    raise ValueError('Conflicting Copilot billing identities')
                account = user if user is not None else account
            else:
                report = billing_api(json.load(file), selected)
        for day, counts in report.items():
            add_complete_day(days, day, counts)
    return validate_days(days)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--login', required=True, help='GitHub username whose usage should be read')
    parser.add_argument('--billing', action='store_true',
                        help='Read the AI usage CSV or personal daily billing API response instead of usage metrics')
    parser.add_argument('--output', required=True, type=Path, help='TokenAtlas report output, e.g. copilot.json')
    parser.add_argument('reports', nargs='+', type=Path, help='Reports from the selected GitHub source')
    args = parser.parse_args()
    try:
        if any(args.output.resolve() == path.resolve() for path in args.reports):
            raise ValueError('Choose an output separate from the source report')
        reader = read_billing_reports if args.billing else read_reports
        days = reader(args.reports, args.login)
        atomic_import(args.output, {'version': 1, 'provider': 'copilot', 'days': days})
    except (OSError, ValueError) as error:
        if type(error) is ValueError:
            parser.exit(1, f'{error}\n')
        parser.exit(1, 'Could not read a valid report or write the output.\n')


if __name__ == '__main__':
    main()
