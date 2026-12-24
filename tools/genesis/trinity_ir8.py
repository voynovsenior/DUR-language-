#!/usr/bin/env python3
"""Finite typed IR8 Trinity differential qualification (not a proof)."""
from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
from pathlib import Path

import subprocess
import sys
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
EDGES = (MIN, MIN + 1, -65, -2, -1, 0, 1, 2, 63, 64, MAX)


class ArithmeticTrap(Exception):
    pass


def checked(x: int) -> int:
    if not MIN <= x <= MAX:
        raise ArithmeticTrap('overflow')
    return x


def div(x: int, y: int) -> int:
    if y == 0:
        raise ArithmeticTrap('division_by_zero')
    if x == MIN and y == -1:
        raise ArithmeticTrap('overflow')
    q = abs(x) // abs(y)
    return -q if (x < 0) != (y < 0) else q


def rem(x: int, y: int) -> int:
    return x - div(x, y) * y


def shl(x: int, y: int) -> int:
    if not 0 <= y <= 63:
        raise ArithmeticTrap('invalid_shift')
    return checked(x * 2**y)


def shr(x: int, y: int) -> int:
    if not 0 <= y <= 63:
        raise ArithmeticTrap('invalid_shift')
    return x // 2**y


@dataclasses.dataclass(frozen=True)
class Case:
    name: str
    args: tuple[int | bool, ...]
    result: int | bool | str


def evaluate(name: str, *args: int | bool) -> int | bool:
    if name == 'flip':
        x, = args
        return not x
    if name == 'same':
        x, y = args
        return x == y
    if name == 'different':
        x, y = args
        return x != y
    if name == 'lt':
        x, y = args
        return x < y
    if name == 'choose':
        x, y, b = args
        return checked(x + y) if b else checked(x - y)
    if name == 'lazyand':
        x, y, b = args
        return bool(b and div(x, y) > 0)
    if name == 'lazyor':
        x, y, b = args
        return bool(b or rem(x, y) == 0)
    if name == 'guarded':
        x, y, b = args
        if not b and y != 0:
            return div(x, y)
        return shr(x, y) if b else 7
    if name == 'firsttrap':
        x, y = args
        return div(x, y) == shl(x, y)
    if name == 'eagercall':
        x, y = args
        div(x, y)
        return True
    if name == 'localcall':
        x, y, b = args
        local = not b
        return (x < y) == local
    if name == 'main':
        return 42
    raise ValueError(f'unknown fixture {name}')


def expected(name: str, args: tuple[int | bool, ...]) -> int | bool | str:
    try:
        return evaluate(name, *args)
    except ArithmeticTrap as exc:
        return str(exc)


def cases() -> list[Case]:
    result = []
    signatures = {
        'flip': ((False, True),),
        'same': ((False, True),) * 2,
        'different': ((False, True),) * 2,
        'lt': (EDGES,) * 2,
        'choose': (EDGES, EDGES, (False, True)),
        'lazyand': (EDGES, EDGES, (False, True)),
        'lazyor': (EDGES, EDGES, (False, True)),
        'guarded': (EDGES, EDGES, (False, True)),
        'firsttrap': (EDGES,) * 2,
        'eagercall': (EDGES,) * 2,
        'localcall': (EDGES, EDGES, (False, True)),
        'main': (),
    }
    for name, domains in signatures.items():
        for args in itertools.product(*domains):
            result.append(Case(name, args, expected(name, args)))
    return result

SOURCE = '''bool flip(bool x) { return !x; }
bool same(bool x, bool y) { return x == y; }
bool different(bool x, bool y) { return x != y; }
bool lt(int x, int y) { return x < y; }
int choose(int x, int y, bool b) { if (b) { return x + y; } else { return x - y; } }
bool lazyand(int x, int y, bool b) { if (b && x / y > 0) { return true; } else { return false; } }
bool lazyor(int x, int y, bool b) { if (b || x % y == 0) { return true; } else { return false; } }
int guarded(int x, int y, bool b) { if (!b && y != 0) { return x / y; } else { if (b) { return x >> y; } else { return 7; } } }
bool firsttrap(int x, int y) { return (x / y) == (x << y); }
bool ignoreint(bool b, int x) { return b; }
bool eagercall(int x, int y) { return ignoreint(true, x / y); }
bool localcall(int x, int y, bool b) { bool flagcopy = flip(b); return same(lt(x, y), flagcopy); }
int main() { if (localcall(1, 2, false)) { return 42; } else { return 0; } }
'''


def mutant_source() -> str:
    # Deliberately invert observable logic only in flip; direct and called cases detect it.
    return SOURCE.replace('return !x;', 'return x;', 1)


def same_value(a, b) -> bool:
    return type(a) is type(b) and a == b


def run(cmd, cwd, *, env=None):
    p = subprocess.run([str(x) for x in cmd], cwd=cwd, env=env, capture_output=True, timeout=180)
    if p.returncode:
        raise RuntimeError(f'{cmd}: status {p.returncode}: {p.stderr[:1000]!r}')
    return p.stdout


def structural_ir(raw):
    return [b' '.join(x.split()[:2] + x.split()[4:]) if x.startswith(b'fn ') else x
            for x in raw.splitlines()]


def vm(binary, path, case):
    args = [binary, 'typed', 'run', path, '--function', case.name]
    for arg in case.args:
        args += ['--arg', str(arg).lower()]
    out = json.loads(run(args, path.parent))
    if out.get('profile') != 'genesis-typed-vm-v1':
        raise ValueError(f'wrong VM profile: {out}')
    if out.get('outcome') == 'trapped':
        trap = out.get('trap', {}).get('kind')
        if trap not in ('overflow', 'division_by_zero', 'invalid_shift'):
            raise ValueError(f'unexpected trap: {out}')
        return trap
    if out.get('outcome') != 'returned':
        raise ValueError(f'unexpected outcome: {out}')
    v = out.get('value')
    if isinstance(v, dict) and list(v) == ['bool'] and type(v['bool']) is bool:
        return v['bool']
    if isinstance(v, dict) and list(v) == ['int'] and type(v['int']) is str:
        i = int(v['int'])
        if str(i) == v['int'] and MIN <= i <= MAX:
            return i
    raise ValueError(f'invalid typed value: {v!r}')


def arg_literal(value, target):
    if type(value) is bool:
        return str(value) if target == 'python' else str(value).lower()
    if target == 'c':
        return 'INT64_MIN' if value == MIN else (f'(-INT64_C({-value}))' if value < 0 else f'INT64_C({value})')
    if target == 'rust':
        return 'i64::MIN' if value == MIN else f'{value}i64'
    if target == 'go':
        return f'int64({value})'
    return str(value)


WRAPPERS = {
    'c': '\nint main(void) { int64_t v=dur_fn_main(); printf("%" PRId64 "\\n",v); return 0; }\n',
    'rust': '\nfn main() { println!("{}", dur_fn_main()); }\n',
    'go': '\nfunc main() { fmt.Println(dur_fn_main()) }\n',
    'python': "\nif __name__ == '__main__':\n    import sys\n    try:\n        print(dur_fn_main())\n    except DurTrap:\n        print('DUR: arithmetic trap', file=sys.stderr)\n        sys.exit(1)\n",
}
BOOL_FNS = {'flip', 'same', 'different', 'lt', 'lazyand', 'lazyor', 'firsttrap', 'localcall', 'eagercall'}


def append_harness(generated, target, rows):
    # Only replace the generated standalone entrypoint. All generated function and
    # helper bodies remain byte-identical. Harness is trusted, case-index dispatch.
    suffix = WRAPPERS[target]
    if not generated.endswith(suffix):
        raise ValueError(f'unknown {target} entrypoint, refusing to alter output')
    body = generated[:-len(suffix)]
    if target == 'c':
        body += '\nint main(int argc, char **argv) { if (argc != 2) return 2; switch(atoi(argv[1])) {\n'
    elif target == 'rust':
        body += '\nfn main() { let index: usize = std::env::args().nth(1).unwrap().parse().unwrap(); match index {\n'
    elif target == 'go':
        # avoid editing import block: Sscanf from existing fmt package
        body += '\nfunc main() { var index int; if len(os.Args)!=2 { os.Exit(2) }; if _, e := fmt.Sscanf(os.Args[1], "%d", &index); e!=nil { os.Exit(2) }; switch index {\n'
    else:
        body += '\nif __name__ == "__main__":\n    import sys\n    index = int(sys.argv[1])\n    try:\n        cases = {\n'
    for i, case in enumerate(rows):
        call = 'dur_fn_' + case.name + '(' + ','.join(arg_literal(x, target) for x in case.args) + ')'
        if target == 'c':
            action = f'puts({call} ? "true" : "false")' if case.name in BOOL_FNS else f'printf("%" PRId64 "\\n", {call})'
            body += f'case {i}: {action}; return 0;\n'
        elif target == 'rust':
            body += f'{i} => println!("{{}}", {call}),\n'
        elif target == 'go':
            body += f'case {i}: fmt.Println({call})\n'
        else:
            body += f'            {i}: lambda: {call},\n'
    if target == 'c':
        body += 'default: return 2; } }\n'
    elif target == 'rust':
        body += '_ => std::process::exit(2), } }\n'
    elif target == 'go':
        body += 'default: os.Exit(2) } }\n'
    else:
        body += '        }\n        if index not in cases: sys.exit(2)\n        print(cases[index]())\n    except DurTrap:\n        print("DUR: arithmetic trap", file=sys.stderr)\n        sys.exit(1)\n'
    return body


def native_results(binary, wire, rows, target, cc, rustc, go):
    import os
    root = wire.parent
    extension = {'c': 'c', 'rust': 'rs', 'python': 'py', 'go': 'go'}[target]
    generated_bytes = run([binary, 'typed', 'convert', wire, '--to', target], root)
    (root / f'generated.{extension}').write_bytes(generated_bytes)
    source = root / f'harness.{extension}'
    source.write_text(append_harness(generated_bytes.decode('utf-8'), target, rows), encoding='utf-8')
    exe = root / f'native-{target}{".exe" if os.name == "nt" else ""}'
    env = None
    if target == 'c':
        run([cc, '-std=c11', '-O2', '-fsanitize=undefined', '-fno-sanitize-recover=all', source, '-o', exe], root)
    elif target == 'rust':
        run([rustc, '-C', 'overflow-checks=yes', '-O', source, '-o', exe], root)
    elif target == 'go':
        env = os.environ.copy()
        for k in ('GOOS', 'GOARCH', 'GOEXPERIMENT'):
            env.pop(k, None)
        env.update(GOTOOLCHAIN='local', GOENV='off', GOFLAGS='', GO111MODULE='off', GOWORK='off',
                   GOPROXY='off', GOSUMDB='off', CGO_ENABLED='0', GOCACHE=str(root/'gocache'), GOPATH=str(root/'gopath'))
        run([go, 'build', '-o', exe, source], root, env=env)
    cmd = [sys.executable, '-I', source] if target == 'python' else [exe]
    values = []
    for i, case in enumerate(rows):
        obs = subprocess.run([str(x) for x in [*cmd, i]], cwd=root, env=env, capture_output=True, timeout=10)
        if obs.returncode == 1 and obs.stderr == b'DUR: arithmetic trap\n' and not obs.stdout:
            values.append('arithmetic_trap')
            continue
        if obs.returncode or obs.stderr:
            raise RuntimeError(f'{target} {i} {case}: {obs.returncode}, {obs.stdout!r}, {obs.stderr!r}')
        value = obs.stdout.decode('ascii').strip()
        if case.name in BOOL_FNS:
            if value.lower() not in ('true', 'false'):
                raise ValueError(f'{target} returned non-Bool {value!r} in {case.name}')
            values.append(value.lower() == 'true')
        else:
            i64 = int(value)
            if str(i64) != value or not MIN <= i64 <= MAX:
                raise ValueError(f'{target} returned invalid Int {value!r}')
            values.append(i64)
    return values


def llvm_results(binary, wire, rows, cc, llvm_bin):
    import platform
    root = wire.parent
    machine = platform.machine().lower()
    if sys.platform == 'darwin' and machine in ('arm64','aarch64'):
        target = 'arm64-macos'
    elif sys.platform.startswith('linux') and machine in ('aarch64','arm64'):
        target = 'arm64-linux'
    elif sys.platform.startswith('linux') and machine in ('x86_64','amd64'):
        target = 'x86_64-linux'
    else:
        raise ValueError(f'no verified native LLVM ABI for {sys.platform}/{machine}')
    ll = root/'fixture.ll'
    obj = root/'fixture.o'
    harness = root/'llvm-harness.c'
    exe = root/'llvm-harness'
    ll.write_bytes(run([binary,'typed','llvm',wire,'--target',target],root))
    run([llvm_bin/'opt','-passes=verify','-disable-output',ll],root)
    run([llvm_bin/'llc','-O2','-filetype=obj','-relocation-model=pic',ll,'-o',obj],root)
    by_name = {r.name:r for r in rows}
    body = '#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n#include <stdlib.h>\n'
    for name,row in by_name.items():
        types = ['uint8_t' if type(a) is bool else 'int64_t' for a in row.args]
        types.append('uint8_t*' if name in BOOL_FNS else 'int64_t*')
        body += f'extern int32_t dur8_{name}({", ".join(types)});\n'
    body += 'int main(int argc, char **argv) { if (argc != 2) return 2; switch(atoi(argv[1])) {\n'
    for i, row in enumerate(rows):
        boolean = row.name in BOOL_FNS
        arg = [str(int(a)) if type(a) is bool else arg_literal(a,'c') for a in row.args]
        sentinel = 'UINT8_C(9)' if boolean else 'INT64_C(123456789)'
        ty = 'uint8_t' if boolean else 'int64_t'
        action = 'if(out>1) return 3; puts(out ? "true" : "false");' if boolean else 'printf("%" PRId64 "\\n",out);'
        body += f'case {i}: {{ {ty} out={sentinel}; int32_t status=dur8_{row.name}({", ".join([*arg,"&out"])}); if(status==0) {{ {action} return 0; }} if(status==1 && out=={sentinel}) {{ fputs("DUR: arithmetic trap\\n",stderr); return 1; }} return 3; }}\n'
    # Independent canonical-byte checks before claiming the lane: status 1 and
    # unchanged output for both two distinct invalid Bool representations.
    body += f'case {len(rows)}: {{ uint8_t out=9; if(dur8_flip(2,&out)!=1||out!=9)return 3; if(dur8_flip(255,&out)!=1||out!=9)return 3; int64_t i=9; if(dur8_choose(1,2,2,&i)!=1||i!=9)return 3; puts("ok");return 0; }}\n'
    body += 'default: return 2; } }\n'
    harness.write_text(body,encoding='ascii')
    run([cc,'-std=c11','-O2',harness,obj,'-o',exe],root)
    if run([exe,len(rows)],root) != b'ok\n':
        raise ValueError('native LLVM canonical Bool ABI failed')
    values=[]
    for i,row in enumerate(rows):
        p = subprocess.run([str(exe),str(i)],cwd=root,capture_output=True,timeout=10)
        if p.returncode==1 and p.stderr==b'DUR: arithmetic trap\n' and not p.stdout:
            values.append('arithmetic_trap')
        elif p.returncode or p.stderr:
            raise ValueError(f'LlVM invalid native status: {row} {p.returncode} {p.stdout!r} {p.stderr!r}')
        elif row.name in BOOL_FNS:
            if p.stdout not in (b'true\n',b'false\n'): raise ValueError('invalid native Bool')
            values.append(p.stdout==b'true\n')
        else:
            v=int(p.stdout)
            if not MIN<=v<=MAX: raise ValueError('invalid native Int')
            values.append(v)
    return values


def mutant_expected(case):
    if case.name == 'flip':
        return not case.result
    if case.name == 'localcall':
        return not case.result
    if case.name == 'main':
        return 0
    return case.result


def collapse(value):
    return 'arithmetic_trap' if type(value) is str else value


def suite(binary, cc, rustc, go, mutant=False, without_go=False, llvm_bin=None):
    import hashlib
    from collections import Counter
    rows = cases()
    original = [row.result for row in rows]
    altered = [mutant_expected(row) if mutant else row.result for row in rows]
    report = {'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
              'profile': 'genesis-trinity-ir8-finite-v1', 'vectors': len(rows),
              'oracle_traps': dict(Counter(x for x in original if type(x) is str)),
              'oracle_types': dict(Counter(type(x).__name__ for x in original)),
              'negative_control': mutant, 'observations': {}, 'proof': False, 'passed': True}
    def compare(key, values, collapsed=False):
        ref = [collapse(x) if collapsed else x for x in original]
        want = [collapse(x) if collapsed else x for x in altered]
        intended = {i for i, (x, y) in enumerate(zip(ref, want)) if not same_value(x, y)}
        differences = {i for i, (x, y) in enumerate(zip(ref, values)) if not same_value(x, y)}
        wrong = {i for i, (x, y) in enumerate(zip(want, values)) if not same_value(x, y)}
        ok = len(values) == len(rows) and differences == intended and not wrong
        report['observations'][key] = {'tested': len(values), 'expected_mismatches': len(intended),
                                       'mismatches': len(differences), 'unexpected_indices': sorted(wrong | (differences ^ intended))[:10],
                                       'passed': ok}
        report['passed'] &= ok
    with tempfile.TemporaryDirectory(prefix='dur-ir8-') as tmp:
        root = Path(tmp)
        src = root/'fixture.dur'
        src.write_text(mutant_source() if mutant else SOURCE, encoding='ascii')
        ir = root/'fixture.durir'
        ir.write_bytes(run([binary, 'typed', 'ir', src], root))
        if not ir.read_bytes().startswith(b'DURIR 8 i64-bool-checked\n'):
            raise ValueError('not typed canonical IR8')
        if run([binary,'typed','ir',ir],root) != ir.read_bytes():
            raise ValueError('typed canonical IR differs')
        restored = root/'recovered.dur'
        run([binary, 'typed', 'recover', ir, '--out', restored], root)
        report['recovery_structure'] = structural_ir(run([binary, 'typed', 'ir', restored], root)) == structural_ir(ir.read_bytes())
        report['passed'] &= report['recovery_structure']
        for path, key in [(src,'vm_source'), (ir,'vm_ir'), (restored,'vm_recovered')]:
            compare(key, [vm(binary, path, row) for row in rows])
        for target in ['c','rust','python'] + ([] if without_go else ['go']):
            compare('native_'+target, native_results(binary, ir, rows, target, cc, rustc, go), True)
        if llvm_bin is not None:
            compare('llvm_host', llvm_results(binary, ir, rows, cc, llvm_bin), True)
            report['llvm_abi_noncanonical_bool_rejected'] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dur', type=Path, required=True)
    parser.add_argument('--cc', default='cc')
    parser.add_argument('--rustc', default='rustc')
    parser.add_argument('--go', default='go')
    parser.add_argument('--without-go', action='store_true', help='explicitly omit unavailable Go qualification')
    parser.add_argument('--llvm-bin', type=Path, help='optional verified native LLVM tool directory')
    parser.add_argument('--negative-control', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = suite(args.dur.resolve(strict=True), args.cc, args.rustc, args.go, args.negative_control, args.without_go, args.llvm_bin.resolve(strict=True) if args.llvm_bin else None)
    output = json.dumps(report, sort_keys=True, indent=2)+'\n'
    if args.report:
        with args.report.open('x', encoding='utf-8') as fp:
            fp.write(output)
    print(output, end='')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
