#!/usr/bin/env python3
"""Compare compiled hosted DUR IntMap descendants against independent dictionary copies."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


SHOW = """
void observe(Option<int> value){
    match(value){
        Option::None=>{int written=print_text("absent");},
        Option::Some(n)=>{int written=print_text(int_to_decimal_text(n));}
    }
}
"""


def history(bit):
    maximum = (1 << 63) - 1
    minimum = -(1 << 63)
    # Test positive/negative paths with aligned upper or lower bits, plus neighbours.
    keys = [0, 1 << bit, minimum, minimum + (1 << bit), maximum, -1]
    a, b, c, d, e, f = keys
    # (parent snapshot, key, new value or deletion). Fork before deleting;
    # then insert on the deleted path in a descendant and overwrite in its sibling.
    edits = [(0, a, 0), (1, b, minimum), (2, c, maximum), (3, d, -1),
             (4, e, 8), (5, f, 13), (6, b, None), (6, c, 0), (7, b, 7),
             (7, b, None), (8, c, 0), (9, a, None), (1, d, 5), (0, f, None)]
    snapshots = [{}]
    lines = [SHOW, 'int main(){', 'IntMap m0=int_map_new();']
    for number, (parent, key, value) in enumerate(edits, 1):
        m = snapshots[parent].copy()
        if value is None:
            m.pop(key, None)
            rhs = f'int_map_remove(m{parent},{key})'
        else:
            m[key] = value
            rhs = f'int_map_set(m{parent},{key},{value})'
        snapshots.append(m)
        lines.append(f'IntMap m{number}={rhs};')

    rows = []
    # Observe all versions *after* deriving children, not just at creation.
    for number, snapshot in enumerate(snapshots):
        lines.append(f'int w{number}=print_text(int_to_decimal_text(int_map_len(m{number})));')
        rows.append((f'bit {bit} version {number} length', str(len(snapshot))))
        for key in keys:
            lines.append(f'observe(int_map_get(m{number},{key}));')
            rows.append((f'bit {bit} version {number} key {key}',
                         str(snapshot[key]) if key in snapshot else 'absent'))
    lines.append('return 0;}')
    rows.append((f'bit {bit} return', '0'))
    return '\n'.join(lines), rows


def verify(cli, folder):
    files, rows = [], []
    for bit in (1, 7, 31, 32, 62):
        source, expected = history(bit)
        path = folder / f'map{bit}.dur'
        path.write_text(source, encoding='utf-8')
        files.append(path)
        rows.extend(expected)

    # No-op rewrites and absent removes must not use the bounded history pool (ADR 0172).
    noop = folder / 'noop.dur'
    noop.write_text('int main(){mut IntMap m=int_map_set(int_map_new(),7,0);'
                    'for(int i in 0..3000){m=int_map_set(m,7,0);m=int_map_remove(m,8);}'
                    'return int_map_len(m);}', encoding='utf-8')
    files.append(noop)
    rows.append(('3000 pairs of no-op writes', '1'))
    run = subprocess.run([cli, 'run-batch', '--profile', 'speed', *files],
                         env={**os.environ, 'CARGO_NET_OFFLINE': 'true'}, cwd=folder,
                         stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         encoding='utf-8', timeout=360, check=False)
    if run.returncode or run.stderr:
        raise ValueError(f'compiled run failed ({run.returncode}): {run.stderr[-2000:]}')
    output = run.stdout.splitlines()
    if len(output) != len(rows):
        raise ValueError(f'expected {len(rows)} output lines, got {len(output)}')
    for line, (label, wanted) in zip(output, rows):
        if line != wanted:
            raise ValueError(f'{label}: got {line!r}, expected {wanted!r}')
    return {'version_lengths': sum(label.endswith(' length') for label, _ in rows),
            'lookups': sum(' key ' in label for label, _ in rows), 'noop_updates': 6000,
            'programs': len(files), 'output_lines': len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', required=True, type=Path)
    opt = parser.parse_args()
    state = {'schema': 1, 'stable_release_verified': False}
    try:
        with tempfile.TemporaryDirectory(prefix='dur-int-map-') as name:
            stats = verify(opt.compiler.resolve(strict=True), Path(name))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        print(json.dumps({**state, 'passed': False, 'error': str(err)}, sort_keys=True))
        return 2
    print(json.dumps({**state, 'passed': True, **stats}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
