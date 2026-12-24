#!/usr/bin/env python3
"""DUR Genesis Trinity: reproducible native differential checks, not a proof."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import platform
import re
import subprocess
import struct
import tempfile

MIN, MAX = -(1 << 63), (1 << 63) - 1
# The Python reference interprets these source expression trees directly. It does
# not parse DUR, read .durir, or call either generated implementation.
FUNCS = {
    'identity': ('x', 'x'), 'constant': ('', 7), 'negate': ('x', ('-', 'x')),
    'square': ('x', ('*', 'x', 'x')), 'add': ('xy', ('+', 'x', 'y')),
    'difference': ('xy', ('-', 'x', 'y')), 'product': ('xy', ('*', 'x', 'y')),
    'cancel': ('x', ('-', ('+', 'x', 1), 1)),
    'latezero': ('xy', ('*', ('+', 'x', 'y'), 0)),
    'mixed': ('xy', ('-', ('*', 'x', 3), ('-', 'y'))),
    'order': ('xy', ('-', 'x', ('-', 'x', 'y'))),
}
EDGES = (MIN, MIN + 1, -3037000500, -3037000499, -2, -1, 0, 1, 2,
         3037000499, 3037000500, MAX - 1, MAX)


def evaluate(tree, bindings):
    if isinstance(tree, int):
        return tree
    if isinstance(tree, str):
        return bindings[tree]
    op, *children = tree
    a = evaluate(children[0], bindings)
    if len(children) == 1:
        v = -a
    else:
        b = evaluate(children[1], bindings)
        v = {'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b}[op]()
    if not MIN <= v <= MAX:
        raise OverflowError
    return v


def expression(tree):
    if not isinstance(tree, tuple):
        return str(tree)
    op, *kids = tree
    if len(kids) == 1:
        return '(-' + expression(kids[0]) + ')'
    return '(' + expression(kids[0]) + ' ' + op + ' ' + expression(kids[1]) + ')'


def source(mutate=False):
    lines = ['int main() { return 0; }']
    for name, (params, tree) in FUNCS.items():
        if mutate and name == 'difference':
            tree = ('-', 'y', 'x')  # Known non-equivalent program: must fail.
        args = ', '.join('int ' + x for x in params)
        lines.append('pure int %s(%s) { return %s; }' % (name, args, expression(tree)))
    return '\n'.join(lines) + '\n'


def fixtures():
    out = []
    for name, (params, tree) in FUNCS.items():
        for args in itertools.product(EDGES, repeat=len(params)):
            try:
                value = evaluate(tree, dict(zip(params, args)))
                exp = {'value': str(value)}
            except OverflowError:
                exp = {'trap': 'i64_overflow'}
            out.append((name, args, exp))
    return out


def lit(n, target):
    if target == 'rust':
        return 'i64::MIN' if n == MIN else str(n) + 'i64'
    if n == MIN:
        return 'INT64_MIN'
    return ('-' if n < 0 else '') + 'INT64_C(%d)' % abs(n)


def runner(cases, target):
    # Group input vectors by function, minimizing compile work vs. 1000 call sites.
    if target == 'rust':
        lines = ['#[allow(dead_code)] #[path="generated.rs"] mod target;', 'fn main() {']
    else:
        lines = ['#include <inttypes.h>', '#include <stdio.h>', '#define main dur_generated_main',
                 '#include "generated.c"', '#undef main', 'int main(void) {']
    for fname, rows_it in itertools.groupby(cases, key=lambda row: row[0]):
        rows = list(rows_it)
        arity = len(rows[0][1]); ix = range(arity)
        call = 'dur_fn_%s(%s)' % (fname, ', '.join('a[%d]' % i for i in ix))
        if target == 'rust':
            values = ','.join('[' + ','.join(lit(n, target) for n in args) + ']' for _, args, _ in rows)
            lines += ['for a in [' + values + '] {' if arity else 'for _ in 0..1 {',
                      'match target::' + call + ' { Some(x) => println!("{}",x), None => println!("overflow"), }', '}']
        else:
            lines += ['{']
            if arity:
                groups = ','.join('{' + ','.join(lit(n, target) for n in args) + '}' for _, args, _ in rows)
                lines += ['const int64_t inputs[][%d]={%s};' % (arity, groups),
                          'for(size_t row=0; row<sizeof inputs/sizeof inputs[0]; row++){',
                          'const int64_t *a=inputs[row];']
            lines += ['dur_result r=' + call + ';', 'if(r.ok) printf("%" PRId64 "\\n",r.value); else puts("overflow");']
            if arity:
                lines.append('}')
            lines.append('}')
    return '\n'.join(lines + (['}'] if target == 'rust' else ['return 0;', '}'])) + '\n'


def run(cmd, cwd, timeout=90):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout, check=False)
    if p.returncode:
        raise ValueError(f'{Path(str(cmd[0])).name} exited {p.returncode}: {p.stderr.decode(errors="replace")[-1600:]}')
    return p.stdout


def parse_output(raw, n):
    lines = raw.decode('ascii').splitlines()
    if len(lines) != n:
        raise ValueError(f'expected {n} result rows, got {len(lines)}')
    out = []
    for line in lines:
        if line == 'overflow':
            out.append({'trap': 'i64_overflow'})
        elif re.fullmatch(r'0|-?[1-9][0-9]*', line) and MIN <= int(line) <= MAX:
            out.append({'value': line})
        else:
            raise ValueError(f'invalid result row: {line[:100]!r}')
    return out


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dvm_wire(tree, bindings):
    # Each vector gets its own no-locals DUR2 program, built independently of
    # the Genesis compiler. Last byte is the wire terminator, not an instruction.
    wire = bytearray(b'DUR2' + bytes(4))
    next_register = 0

    def emit(node):
        nonlocal next_register
        if isinstance(node, tuple):
            operation, *kids = node
            regs = [emit(k) for k in kids]
            wire.extend(b'\x03' if len(regs) == 1 else operation.encode('ascii'))
            for r in regs:
                wire.extend(struct.pack('<I', r))
        else:
            wire.extend(b'\x01' + struct.pack('<q', bindings[node] if isinstance(node, str) else node))
        next_register += 1
        return next_register - 1

    reg = emit(tree)
    wire.extend(b'\x06' + struct.pack('<I', reg) + b'\0')
    return bytes(wire)


def dvm_observe(dvm, wd, rows, info):
    info['binary_sha256'] = digest(Path(dvm).read_bytes())
    for r in rows:
        params, tree = FUNCS[r['function']]
        code = dvm_wire(tree, dict(zip(params, map(int, r['args']))))
        (wd / 'case.durb').write_bytes(code)
        facts = json.loads(run([dvm, 'run-dur2-v1', 'case.durb'], wd))
        if facts.get('profile') != 'dur2-integer-v1':
            raise ValueError(f'unexpected DVM profile: {facts}')
        if facts.get('outcome') == 'returned' and type(facts.get('value')) is int:
            val = {'value': str(facts['value'])}
        elif facts.get('outcome') == 'trapped' and facts.get('trap') == 2:
            val = {'trap': 'i64_overflow'}
        else:
            raise ValueError(f'unexpected DVM outcome: {facts}')
        r['actual']['dvm'] = val
        info['tested'] += 1
        info['mismatched'] += val != r['expected']
    info['status'] = 'mismatch' if info['mismatched'] else 'passed'


def run_checks(binary, cc, rustc, mutate=False, dvm=None, *, phase2=False, phase3=False):
    if phase3:
        if dvm:
            raise ValueError("IR3 fixture DVM execution not supported; run IR1 separately")
        import trinity_ir3 as ir3
        cases = ir3.fixtures()
        dur_source = ir3.source(mutate)
    elif phase2:
        if dvm:
            raise ValueError("IR2 fixture DVM execution not supported; run IR1 separately")
        import trinity_ir2 as ir2
        cases = ir2.fixtures()
        dur_source = ir2.source(mutate)
    else:
        cases = fixtures()
        dur_source = source(mutate)
    results = [{'function': f, 'args': list(map(str, args)), 'expected': exp,
                'actual': {}} for f, args, exp in cases]
    result = {'schema': 'dur.trinity.scalar.v1', 'status': 'incomplete',
              'proofs': [], 'claim': 'finite differential execution only',
              'profile': 'pure checked i64: const, parameters, add, sub, mul, neg',
              'provenance': {'source': dur_source, 'source_sha256': digest(dur_source.encode()),
                             'edge_inputs': list(map(str, EDGES)),
                             'strategy': 'Cartesian product in listed order for each function',
                             'oracle': 'per-operation arbitrary-precision integer reference with signed i64 range checks',
                             'negative_control': 'reverse operands of difference only' if mutate else None},
              'machine': {'system': platform.system(), 'arch': platform.machine()},
              'targets': {}, 'rows': results, 'errors': {}, 'counts': {}}
    if phase3:
        result['schema'] = 'dur.trinity.scalar.v3'
        result['profile'] += ', immutable locals, acyclic user calls, single signed compare and lazy branch'
        result['provenance']['negative_control'] = 'reverse signed comparison operands and swap branch arms' if mutate else None
        result['dvm_exclusion'] = 'IR3 branch profile not executed on DVM; use IR1 report independently'
    elif phase2:
        result['schema'] = 'dur.trinity.scalar.v2'
        result['profile'] += ', immutable locals, acyclic user calls'
        result['provenance']['strategy'] += '; explicit square(7) probe'
        result['provenance']['negative_control'] = 'swap ordered call arguments; swap subtraction operands' if mutate else None
        result['dvm_exclusion'] = 'IR2 local/call fixture not executed on DVM; use IR1 report independently'
    with tempfile.TemporaryDirectory(prefix='dur-trinity-') as tmp:
        wd = Path(tmp)
        (wd / 'fixture.dur').write_text(dur_source, encoding='utf-8')
        try:
            result['provenance']['converter_sha256'] = digest(Path(binary).read_bytes())
        except OSError as exc:
            result['errors']['converter'] = str(exc)
        for target, ext, tool in [('c', 'c', cc), ('rust', 'rs', rustc)]:
            info = result['targets'][target] = {'status': 'incomplete', 'tested': 0, 'mismatched': 0}
            try:
                info['compiler'] = run([tool, '--version'], wd).decode().splitlines()[0]
                filename = 'generated.' + ext
                run([binary, 'convert', 'fixture.dur', '--to', target, '--out', filename], wd)
                info['generated_sha256'] = digest((wd / filename).read_bytes())
                harness = 'runner.' + ext
                (wd / harness).write_text(runner(cases, target), encoding='utf-8')
                flags = ['-std=c11', '-O2'] if target == 'c' else ['--edition=2021', '-O']
                info['compile_flags'] = flags
                exe = './run_' + target
                run([tool, *flags, harness, '-o', exe], wd)
                observed = parse_output(run([exe], wd), len(cases))
                for r, actual in zip(results, observed):
                    r['actual'][target] = actual
                    info['mismatched'] += actual != r['expected']
                info['tested'] = len(observed)
                info['status'] = 'mismatch' if info['mismatched'] else 'passed'
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                result['errors'][target] = str(exc)
        if phase2 or phase3:
            try:
                result['negative_fixtures'] = (ir3 if phase3 else ir2).check_rejections(binary, wd)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                result['errors']['malformed'] = str(exc)
        if dvm:
            info = result['targets']['dvm'] = {'status': 'incomplete', 'tested': 0, 'mismatched': 0}
            try:
                dvm_observe(dvm, wd, results, info)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                result['errors']['dvm'] = str(exc)
    result['counts'] = {'fixtures': len(results), 'observations': sum(t['tested'] for t in result['targets'].values()),
                        'mismatches': sum(t['mismatched'] for t in result['targets'].values())}
    rejected = result.get('negative_fixtures', [])
    if phase2 or phase3:
        result['counts']['rejection_checks'] = len(rejected)
        result['counts']['unexpected_accepts'] = sum(not r['rejected'] for r in rejected)
    if result['counts']['mismatches'] or any(not r['rejected'] for r in rejected):
        result['status'] = 'mismatch'
    elif not result['errors']:
        result['status'] = 'passed'
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur', type=Path, required=True, help='path to dur-genesis executable')
    p.add_argument('--cc', default='cc'); p.add_argument('--rustc', default='rustc')
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--dvm', type=Path, help='also cross-check each vector on the original DUR2 VM (dur CLI)')
    p.add_argument('--negative-control', action='store_true', help='mutate sub operands, expect mismatch/exit 1')
    p.add_argument('--ir2', action='store_true', help='test immutable locals and calls (without DUR2 VM)')
    p.add_argument('--ir3', action='store_true', help='test signed comparisons and lazy branch (without DUR2 VM)')
    a = p.parse_args()
    if a.ir2 and a.ir3:
        p.error('--ir2 and --ir3 are mutually exclusive')
    if a.ir3 and a.dvm:
        p.error('--ir3 cannot be used with --dvm')
    if a.ir2 and a.dvm:
        p.error('--ir2 cannot be used with --dvm')
    report = run_checks(str(a.dur.resolve()), a.cc, a.rustc, a.negative_control, str(a.dvm.resolve()) if a.dvm else None, phase2=a.ir2, phase3=a.ir3)
    a.report.write_text(json.dumps(report, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    print(report['status'], report['counts'], '->', a.report)
    for key, message in report['errors'].items():
        print(key + ':', message)
    return {'passed': 0, 'mismatch': 1, 'incomplete': 2}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
