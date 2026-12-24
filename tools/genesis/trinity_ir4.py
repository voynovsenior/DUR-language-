#!/usr/bin/env python3
"""Finite differential witnesses for nested terminal decisions; not a proof."""
import argparse
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import trinity as t
import trinity_import as ti
import trinity_recovery as tr
import trinity_vm as tv

# Source templates are data. The oracle below does not evaluate these templates
# or interpret compiler IR. Check each arithmetic operation, not just returns.
EDGES = (t.MIN, -3037000500, -3037000499, -1, 0, 1, 3037000499, 3037000500, t.MAX)
FN = {
    'square': ('x', ('*', 'x', 'x')),
    'invert': ('x', ('-', 'x')),
    'fork': ('xy',
             ('if', ('<', 'x', 0),
              ('if', ('<=', 'y', 'x'), ('call', 'square', 'y'), 11),
              ('if', ('==', 'x', 'y'), ('+', 'x', 1), ('call', 'invert', 'y')))),
    'guard': ('xy',
              ('if', ('!=', 'x', 0), 72,
               ('if', ('>', ('call', 'invert', 'y'), 0),
                ('if', ('>=', 'y', -1), 81, ('call', 'square', 'y')), 82))),
    'outercall': ('xy', ('if', ('==', 'x', 0),
                         ('if', ('<', ('call','fork','x','y'), 0), 91, 92),
                         ('call','guard','x','y'))),
}


def checked(value):
    if not t.MIN <= value <= t.MAX:
        raise OverflowError
    return value


def reference(name, x, y=None):
    if name == 'square':
        return checked(x * x)
    if name == 'invert':
        return checked(-x)
    if name == 'fork':
        if x < 0:
            return checked(y * y) if y <= x else 11
        return checked(x + 1) if x == y else checked(-y)
    if name == 'guard':
        if x != 0:
            return 72
        if checked(-y) <= 0:
            return 82
        return 81 if y >= -1 else checked(y * y)
    if name == 'outercall':
        if x == 0:
            return 91 if reference('fork', x, y) < 0 else 92
        return reference('guard', x, y)
    raise ValueError(name)


def cases():
    rows = []
    for name, (params, _) in FN.items():
        for args in itertools.product(EDGES, repeat=len(params)):
            try:
                expected = {'value': str(reference(name, *args))}
            except OverflowError:
                expected = {'trap': 'i64_overflow'}
            rows.append((name, args, expected))
    return rows


def stmt(tree, lang):
    expr = ti.rust_expr if lang == 'rust' else ti.c_expr
    if isinstance(tree, tuple) and tree[0] == 'if':
        _, cond, yes, no = tree
        return f'if {expr(cond)} {{ {stmt(yes, lang)} }} else {{ {stmt(no, lang)} }}'
    return expr(tree) if lang == 'rust' else 'return ' + expr(tree) + ';'


def source(lang, mutant=False):
    lines = {'dur': ['int main() { return 0; }'],
             'c': ['#include <stdint.h>', 'int64_t main(void) { return 0; }'],
             'rust': ['fn main() -> i64 { 0i64 }']}[lang][:]
    for name, (params, tree) in FN.items():
        if mutant and name == 'fork':
            # Flip only the inner left comparison. Other subtrees/inputs stay intact.
            op, root, (_, (_, a, b), yes, no), right = tree
            tree = (op, root, ('if', ('>', a, b), yes, no), right)
        if lang == 'rust':
            args = ', '.join(p + ': i64' for p in params)
            sig = f'fn {name}({args}) -> i64'
        else:
            ty = 'int64_t' if lang == 'c' else 'int'
            args = ', '.join(ty + ' ' + p for p in params)
            sig = ('pure ' if lang == 'dur' else '') + f'{ty} {name}({args})'
        lines.append(f'{sig} {{ {stmt(tree, lang)} }}')
    return '\n'.join(lines) + '\n'


def execute_exports(binary, wd, rows, cc, rustc):
    for lang, ext, tool in [('c','c',cc), ('rust','rs',rustc), ('python','py',sys.executable)]:
        emitted = 'generated.' + ext
        t.run([binary, 'convert', 'fixture.durir', '--to', lang, '--out', emitted], wd)
        runner = 'runner.' + ext
        (wd / runner).write_text(tr.python_runner(rows) if lang == 'python' else t.runner(rows, lang))
        if lang == 'python':
            output = t.run([tool, '-B', runner], wd)
        else:
            flags = ['-std=c11','-O2'] if lang == 'c' else ['--edition=2021','-O']
            t.run([tool, *flags, runner, '-o', './native'], wd)
            output = t.run(['./native'], wd)
        yield lang, t.parse_output(output, len(rows))


def suite(binary, cc, rustc, mutant=False):
    rows = cases()
    expected = [r[2] for r in rows]
    # The control flips one nested test, for exactly x<0 vectors of fork.
    # All actual implementations must disagree with the original on precisely
    # these inputs (not merely show any disagreement or fail to compile).
    wrong = {i for i,(name,(x,*_),_) in enumerate(rows) if mutant and name == 'fork' and x < 0}
    out = {'binary_sha256': t.digest(binary.read_bytes()), 'vectors': len(rows),
           'oracle_overflows': sum('trap' in e for e in expected), 'negative_control': mutant,
           'observations': {}, 'roundtrips': {}, 'passed': True}

    def compare(key, values):
        mismatches = {i for i,(a,b) in enumerate(zip(values,expected)) if a != b}
        passed = len(values) == len(rows) and mismatches == wrong
        out['observations'][key] = {'tested': len(values), 'mismatches': len(mismatches),
                                    'unexpected_indices': sorted(mismatches ^ wrong)[:10], 'passed': passed}
        out['passed'] &= passed

    with tempfile.TemporaryDirectory(prefix='dur-ir4-') as tmp:
        base = Path(tmp)
        for lang, ext in [('dur','dur'),('c','c'),('rust','rs')]:
            wd = base / lang
            wd.mkdir()
            src = 'input.' + ext
            (wd / src).write_text(source(lang, mutant), encoding='ascii')
            if lang != 'dur':
                t.run([binary,'import-source',src,'--from',lang,'--out','imported.dur'], wd)
                src = 'imported.dur'
            t.run([binary,'ir',src,'--out','fixture.durir'], wd)
            wire = (wd / 'fixture.durir').read_bytes()
            if wire.splitlines()[0] != b'DURIR 4 i64-checked':
                raise ValueError('not canonical IR4: ' + repr(wire.splitlines()[0]))
            def vm_rows():
                return [tv.normalize(tv.observe(binary, wd, f, args)) for f,args,_ in rows]
            compare(lang + '_vm', vm_rows())
            if lang == 'dur':
                for target, values in execute_exports(binary, wd, rows, cc, rustc):
                    compare(lang + '_' + target, values)
            t.run([binary, 'recover', 'fixture.durir', '--out', 'recovered.dur'], wd)
            t.run([binary, 'ir', 'recovered.dur', '--out', 'recovered.durir'], wd)
            restored = (wd / 'recovered.durir').read_bytes()
            equal = tr.structural_ir(wire) == tr.structural_ir(restored)
            out['roundtrips'][lang] = equal
            out['passed'] &= equal
            if lang == 'dur':
                (wd / 'fixture.durir').write_bytes(restored)
                compare('recovered_vm', vm_rows())
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dur', required=True, type=Path)
    parser.add_argument('--cc', default='cc')
    parser.add_argument('--rustc', default='rustc')
    parser.add_argument('--negative-control', action='store_true')
    parser.add_argument('--report', type=Path)
    a = parser.parse_args()
    try:
        report = suite(a.dur.resolve(), a.cc, a.rustc, a.negative_control)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        report = {'passed': False, 'error': str(e)}
    text = json.dumps(report, indent=2, sort_keys=True) + '\n'
    if a.report:
        a.report.write_text(text)
    print(text, end='')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
