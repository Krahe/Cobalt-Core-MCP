"""Summarize passive bridge measurements; characters are not provider tokens.

Read-only. By default selects the most recently recorded logger session.
Malformed/truncated lines are counted explicitly rather than silently repaired.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from flight_stats import DEFAULT_STATS_PATH, SCHEMA


def summarize(path=DEFAULT_STATS_PATH, session='latest'):
    rows = []
    invalid = 0
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            try:
                row = json.loads(line)
                if (not isinstance(row, dict) or row.get('schema') != SCHEMA
                        or not isinstance(row.get('logger_session'), str)):
                    raise ValueError('Unknown row schema')
                rows.append(row)
            except (ValueError, TypeError):
                invalid += 1
    if session == 'latest':
        session = rows[-1]['logger_session'] if rows else None
    selected = rows if session == 'all' else [r for r in rows if r['logger_session'] == session]
    tools, outcomes, metrics = Counter(), Counter(), {}
    totals = Counter()
    for row in selected:
        tools[row['tool']] += 1
        outcomes[row['outcome']] += 1
        metric = row['public_text_metric']
        metrics[metric] = metrics.get(metric, 0) + row['public_text_chars']
        for key in ('image_count', 'image_bytes', 'public_frame_count',
                    'new_observation_count', 'public_observation_text_chars'):
            totals[key] += row[key]
        totals['duration_ms'] += row['duration_ms']
        for key in ('primitive_count', 'accepted', 'rejected', 'unknown'):
            totals['input_' + key] += row['input'][key]
        for observation in row['observations']:
            if observation['full_text_chars'] is not None:
                totals['full_observed_text_chars'] += observation['full_text_chars']
                totals['compact_observed_text_chars'] += observation['compact_text_chars'] or 0
                totals['elided_observed_text_chars'] += observation['elided_text_chars'] or 0
    return {'schema': 'cobalt.flight_stats.summary.v1', 'session': session,
            'dispatched_calls': len(selected), 'by_tool': dict(tools),
            'by_outcome': dict(outcomes), 'public_text_chars_by_metric': metrics,
            'totals': dict(totals), 'invalid_lines_in_source': invalid,
            'measurement': 'Characters, PNG bytes and bridge inputs; no provider token or cost estimate.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--path', type=Path, default=DEFAULT_STATS_PATH)
    parser.add_argument('--session', default='latest', help='latest (default), all, or a logger_session ID')
    args = parser.parse_args(argv)
    try:
        result = summarize(args.path, args.session)
    except OSError as exc:
        parser.exit(2, f'Cannot read flight statistics: {exc}\n')
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
