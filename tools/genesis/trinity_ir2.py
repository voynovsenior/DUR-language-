"""Independent IR2 source-level oracle. No dependency on compiler IR."""
import itertools
import re
import subprocess
from dataclasses import dataclass
from trinity import MIN, MAX, EDGES


@dataclass(frozen=True)
class Function:
    params: str
    bindings: tuple
    returns: object


# Insertion order intentionally interleaves callers and callees.
FUNCS = {
    'first': Function('x', (('a', ('call','square','x')),), ('+', 'a', 1)),
    'square': Function('x', (), ('*','x','x')),
    'repeatlocal': Function('x', (('a', ('+', 'x', 1)), ('b', ('-', 'a', 1))),
                            ('+', ('-', 'b', 'x'), ('-', 'a', 'a'))),
    'ordercall': Function('xy', (('a', ('call','difference','x','y')),), 'a'),
    'negate': Function('x', (), ('-', 'x')),
    'deepcall': Function('xy', (('a', ('call','negate','y')),), ('call','difference','x','a')),
    'difference': Function('xy', (), ('-', 'x','y')),
    'otherdifference': Function('xy', (), ('-', 'x','y')),
    'ignoredlocal': Function('x', (('a', ('+', 'x', 1)),), 0),
    'ignorearg': Function('xy', (), 'y'),
    'argtrap': Function('xy', (), ('call','ignorearg', ('+', 'x',1), 'y')),
    'nested': Function('xy', (('a', ('call', 'square', 'x')), ('b', ('call','negate','y'))), ('call','difference','a','b')),
    'fixedsquare': Function('', (), ('call','square',7)),
    'bindtrap': Function('x', (('a', ('call','negate','x')),), 0),
    'twocalls': Function('xy', (), ('+', ('call','square','x'), ('call','square','y'))),
}


def evaluate(tree, env):
    if isinstance(tree, int):
        return tree
    if isinstance(tree, str):
        return env[tree]
    operator, *children = tree
    if operator == 'call':
        name, *args = children
        # Evaluation of arguments is eagerly ordered, even if they are unused.
        values = [evaluate(a, env) for a in args]
        return invoke(name, values)
    values = [evaluate(a, env) for a in children]
    if len(values) == 1:
        v = -values[0]
    else:
        a, b = values
        v = {'+': lambda: a+b, '-': lambda: a-b, '*': lambda: a*b}[operator]()
    if not MIN <= v <= MAX:
        raise OverflowError
    return v


def invoke(name, args):
    fn = FUNCS[name]
    if len(args) != len(fn.params):
        raise ValueError('oracle arity mismatch')
    env = dict(zip(fn.params, args))
    for local, value in fn.bindings:
        env[local] = evaluate(value, env)
    return evaluate(fn.returns, env)


def expression(t):
    if not isinstance(t, tuple):
        return str(t)
    op, *kids = t
    if op == 'call':
        name, *args = kids
        return name + '(' + ', '.join(map(expression, args)) + ')'
    if len(kids) == 1:
        return '(-' + expression(kids[0]) + ')'
    return '(' + expression(kids[0]) + ' ' + op + ' ' + expression(kids[1]) + ')'


def source(mutate=False):
    lines = ['int main() { return 0; }']
    for name, f in FUNCS.items():
        bindings, ret = f.bindings, f.returns
        if mutate:
            if name == 'ordercall':
                bindings = (('a', ('call','otherdifference','y','x')),)
            elif name == 'difference':
                ret = ('-', 'y', 'x')
        args = ', '.join('int ' + x for x in f.params)
        body = ' '.join('int ' + n + ' = ' + expression(t) + ';' for n,t in bindings)
        lines.append('pure int %s(%s) { %s return %s; }' % (name,args,body,expression(ret)))
    return '\n'.join(lines) + '\n'


def fixtures():
    out = []
    for name, f in FUNCS.items():
        for args in itertools.product(EDGES, repeat=len(f.params)):
            try:
                exp = {'value': str(invoke(name, args))}
            except OverflowError:
                exp = {'trap': 'i64_overflow'}
            out.append((name,args,exp))
    return out


# Every malformed case must fail at actual frontend lowering before emitting IR.
BAD = {
    'unknown_call': 'int main(){return missing(1);}',
    'wrong_arity': 'pure int a(int x){return x;} int main(){return a();}',
    'self_recursion': 'pure int a(int x){return a(x);} int main(){return a(1);}',
    'mutual_recursion': 'pure int a(int x){return b(x);} pure int b(int x){return a(x);} int main(){return a(1);}',
    'duplicate_local': 'int main(){int a=1; int a=2; return a;}',
    'read_before_binding': 'int main(){int a=b; int b=2; return a;}',
    'mutation': 'int main(){mut int x=1; x=2; return x;}',
}


def check_rejections(binary, wd):
    rows = []
    for label, src in BAD.items():
        (wd / 'bad.dur').write_text(src, encoding='utf-8')
        out = wd / (label + '.durir')
        p = subprocess.run([binary, 'ir', 'bad.dur', '--out', str(out)], cwd=wd,
                           capture_output=True, timeout=30)
        rows.append({'case': label, 'source': src, 'exit': p.returncode,
                     'diagnostic': p.stderr.decode(errors='replace')[-1000:],
                     'rejected': p.returncode > 0 and not out.exists()})
    # Mutate canonical IR from the actual compiler rather than inventing a
    # possibly unrelated wire. Each mutation preserves all other bytes.
    (wd / 'wire-source.dur').write_text(source(), encoding='utf-8')
    wire = subprocess.run([binary, 'ir', 'wire-source.dur'], cwd=wd,
                          capture_output=True, timeout=30, check=True).stdout.decode('ascii')
    header, rest = wire.split('\n', 1)
    if not header.startswith('DURIR 2 '):
        raise ValueError(f'not an IR2 header: {header}')
    mutations = {
        'wire_unknown_call': re.sub(r'(?m)^call \d+$', 'call 99999', wire, count=1),
        'wire_uninitialized_local': re.sub(r'(?m)^local \d+$', 'local 99', wire, count=1),
        'wire_nonsequential_bind': re.sub(r'(?m)^bind \d+$', 'bind 99', wire, count=1),
        'wire_downgrade': header.replace('DURIR 2 ', 'DURIR 1 ') + '\n' + rest,
    }
    for label, src in mutations.items():
        if src == wire:
            raise ValueError(f'wire mutation not applied: {label}')
        (wd / 'bad.durir').write_text(src, encoding='ascii')
        out = wd / (label + '.durir')
        p = subprocess.run([binary, 'ir', 'bad.durir', '--out', str(out)], cwd=wd,
                           capture_output=True, timeout=30)
        rows.append({'case': label, 'source': src, 'exit': p.returncode,
                     'diagnostic': p.stderr.decode(errors='replace')[-1000:],
                     'rejected': p.returncode > 0 and not out.exists()})
    return rows
