#!/usr/bin/env python3
"""Opt-in regression gate for repeat measurements on a dedicated runner."""
import argparse
import json
import math
from pathlib import Path

from bench import SCHEMA, measurement


def compare(base, current, max_pct, floor_ms):
    if not all(math.isfinite(x) and x >= 0 for x in (max_pct, floor_ms)):
        raise ValueError('budgets must be finite and nonnegative')
    if not base.get('runner_id') or base['runner_id'] != current.get('runner_id'):
        raise ValueError('supply the same explicit dedicated runner ID to both measurements')
    for key in ('schema', 'machine', 'fixture_sha256', 'suite_sha256', 'samples'):
        if key not in base or base[key] != current.get(key):
            raise ValueError(f'incomparable reports: {key}')
    if base['schema'] != SCHEMA or type(base['samples']) is not int or base['samples'] < 20:
        raise ValueError('require schema dur-perf/1 and at least 20 samples for p95 comparison')
    if not base['timings'] or set(base['timings']) != set(current['timings']):
        raise ValueError('timing scenario mismatch')
    problems = []
    for scenario in sorted(base['timings']):
        values = []
        for report in (base, current):
            raw = report['timings'][scenario]['samples_ms']
            if not isinstance(raw, list) or len(raw) != report['samples']:
                raise ValueError(f'{scenario}: invalid sample count')
            values.append(measurement(raw)['p95_ms'])
        before, now = values
        limit = before + max(floor_ms, before * max_pct / 100)
        if now > limit:
            problems.append(f'{scenario}: {now:.3f} ms > {limit:.3f} ms (prior p95 {before:.3f} ms)')
    return problems


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline', type=Path)
    p.add_argument('candidate', type=Path)
    p.add_argument('--max-percent', required=True, type=float)
    p.add_argument('--floor-ms', required=True, type=float)
    args = p.parse_args()
    try:
        reports = [json.loads(path.read_text(encoding='utf-8')) for path in (args.baseline, args.candidate)]
        failed = compare(*reports, args.max_percent, args.floor_ms)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as err:
        p.exit(2, f'invalid comparison: {err}\n')
    if failed:
        p.exit(1, '\n'.join(failed) + '\n')
    print('PASS: all measured p95 values are within configured budgets')


if __name__ == '__main__':
    main()
