"""Regression fixture for the documented WorkBuddy Code CLI usage protocol."""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent/'src'))
import workbuddy_usage


STAGE_ID = 'model:private-stage-id'
REQUEST = 'private-request-id'
SESSION = 'private-session-id'
BODY = 'SYNTHETIC PRIVATE TRANSCRIPT CONTENT'
METER_DAY = '2026-04-01'
NEXT_DAY = '2026-04-02'


def stage(id=STAGE_ID, model='model-a', **counts):
    return {'id': id, 'source': 'model', 'model': model, 'usage': counts, 'credits': 900}


def event(stages, *, kind='stage', session=SESSION, request=REQUEST, **fields):
    turn = {'version': 1, 'scope': 'turn', 'kind': kind, 'requestId': request,
            'total': {'usage': {'input_tokens': 19000}},
            'delta': {'usage': {'input_tokens': 27000}}}
    turn.update({'stage': stages} if kind == 'stage' else {'stages': stages})
    return {'type': 'system', 'subtype': 'usage_update', 'session_id': session,
            '_requestId': request, '_meta': {'codebuddy.ai/turnUsage': turn}, **fields}


def write(path, rows, append=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('ab' if append else 'wb') as writer:
        for row in rows:
            writer.write(json.dumps(row).encode() + b'\n')


def test():
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder)
        state = home/'state'
        export = home/'private-path'/f'{METER_DAY}-cli.jsonl'
        selected = {'codebuddy': [export]}
        model = stage(input_tokens=100, output_tokens=10, cache_read_input_tokens=20, cache_creation_input_tokens=5)
        original = event(model, timestamp='2026-04-01T15:59:50Z', arbitrary_content=BODY)
        write(export, [original])
        assert workbuddy_usage.collect(home, state) == ({}, {}, [])
        activity = {}
        old_totals, evidence, issues = workbuddy_usage.collect(home, state, selected, activity_days=activity)
        assert old_totals == {'codebuddy': {METER_DAY: {'model-a': 135}}}
        assert activity == {'codebuddy': METER_DAY} and not issues
        assert evidence == {'codebuddy': [str(export)]}
        with patch.object(workbuddy_usage, 'scan_file', side_effect=AssertionError('unchanged export reread')):
            assert workbuddy_usage.collect(home, state, selected)[0] == old_totals

        final = event([stage(input_tokens=100, output_tokens=5, cache_read_input_tokens=15,
                             cache_creation_input_tokens=5)], kind='snapshot', timestamp='2026-04-01T16:00:30Z')
        explicit_total = event(stage(id='model:second', model='model-b', total_tokens=31, input_tokens=9),
                               timestamp='2026-04-01T16:00:40Z')
        equal_request = event(stage(id='model:distinct', total_tokens=31, model='model-b'),
                              timestamp='2026-04-01T16:00:41Z')
        ignored_tool = event({'id': 'generation-tool:render:a', 'source': 'tool', 'usage': {'total_tokens': 99}})
        invalid = event(stage(id='model:bad', input_tokens=True, output_tokens=-10))
        copied_result = dict(final, type='result', usage={'total_tokens': 25000})
        write(export, [final, explicit_total, equal_request, copied_result, ignored_tool, invalid], append=True)
        expected = {'codebuddy': {METER_DAY: {'model-a': 125}, NEXT_DAY: {'model-b': 62}}}
        assert workbuddy_usage.collect(home, state, selected, activity_days=activity)[0] == expected
        assert activity == {'codebuddy': NEXT_DAY}

        clone = home/'private-path'/f'{NEXT_DAY}_copy.jsonl'
        write(clone, [dict(original, uuid='different-delivery-id'), explicit_total, final])
        selected['codebuddy'].append(clone)
        assert workbuddy_usage.collect(home, state, selected)[0] == expected
        undated = home/'private-path'/'undated.jsonl'
        write(undated, [event(stage(id='not-dated', total_tokens=88)), explicit_total])
        selected['codebuddy'].append(undated)
        result, _, notices = workbuddy_usage.collect(home, state, selected)
        assert result == expected and len(notices) == 1 and '日期' in notices[0]
        assert workbuddy_usage.collect(home, state, selected)[2] == notices

        zero = event([stage(id='model:second', model='model-b', total_tokens=0, input_tokens=800)],
                     kind='snapshot', timestamp='2026-04-01T16:00:42Z')
        write(export, [zero], append=True)
        expected['codebuddy'][NEXT_DAY]['model-b'] = 31
        assert workbuddy_usage.collect(home, state, selected)[0] == expected
        for file in selected['codebuddy']:
            file.unlink()
        assert workbuddy_usage.collect(home, state, selected) == (expected, {}, [])
        index = state/workbuddy_usage.CACHE
        data = index.read_bytes()
        assert index.stat().st_mode & 0o077 == 0
        for text in (STAGE_ID, REQUEST, SESSION, BODY, str(export)):
            assert text.encode() not in data


if __name__ == '__main__':
    test()
    print('CodeBuddy: dated import, revisions, deduplication and local history verified')
