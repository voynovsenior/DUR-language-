"""Exercise a previously built DUR return parser; fixture input never executed."""
import argparse, itertools, os, random, re, subprocess, tempfile
from pathlib import Path

from selfhost_lexer_oracle import oracle as lex_oracle

def oracle(data):
    if len(data)>512: return b"ERR limit"
    lex = lex_oracle(data)
    if lex.startswith("ERR"): return lex.encode()
    # Remove comments via independent lexical spans; preserve token boundaries.
    data = b" ".join(data[int(a):int(b)] for _,a,b in (line.split() for line in lex.splitlines()[1:-1]))
    # Joining tokens must not accidentally admit a forbidden split keyword.
    if not data.startswith(b"return "): raise ValueError()
    # Independent recursive descent, not shunting yard; bounds tested separately.
    match = re.fullmatch(rb'[ \t-\r]*return(?![0-9])([^;]*);[ \t-\r]*', data)
    if not match:
        raise ValueError()
    body = match[1]
    tokens = re.findall(rb'[0-9]+|[^ \t-\r]', body)
    it = iter(tokens)
    token = next(it, None)
    def take():
        nonlocal token
        t = token
        token = next(it, None)
        return t
    def atom():
        t = take()
        if t == b'(':
            out = expr()
            if take() != b')':
                raise ValueError()
            return out
        if not t or not t.isdigit() or len(t)>9:
            raise ValueError()
        return [str(int(t))]
    def term():
        out = atom()
        while token == b'*':
            take()
            out += atom() + ['*']
        return out
    def expr():
        out = term()
        while token in (b'+', b'-'):
            op = take().decode()
            out += term() + [op]
        return out
    out = expr()
    if token is not None:
        raise ValueError()
    return ('POSTFIX '+' '.join(out)).encode()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('binary', type=Path)
    opt = parser.parse_args()
    binary = opt.binary.resolve()
    cases = {b'return 1+2*3;',b'return (1+2)*3;',b'return 8-4-2;',b'return 00;',b'return(123);',b' return\r\n123456789 ;\v',b'return 1234567890;',b'',b'return1;',b'return -1;',b'return 1/2;',b'return 1;return 2;',b'return ();',b'return (1;',b'return 1);',b'return 1',b'int main(){return 42;}'}
    for size in range(1,4):
        for pieces in itertools.product((b'2',b'+',b'*',b'(',b')'),repeat=size):
            cases.add(b'return '+b''.join(pieces)+b';')
    rng = random.Random(39)
    def gen(level):
        if not level or rng.randrange(3)==0: return str(rng.randrange(1000)).encode()
        expr = gen(level-1)+rng.choice((b'+',b'-',b'*'))+gen(level-1)
        return b'('+expr+b')' if rng.randrange(2) else expr
    for _ in range(200):
        e = gen(3)
        cases.add(b'return '+e+b';')
        j = rng.randrange(len(e))
        cases.add(b'return '+e[:j]+b'?'+e[j:]+b';')
    cases.update(b'return 1'+bytes([b])+b'2;' for b in range(256))
    env = os.environ.copy()
    env.pop('DUR_STORAGE_ROOT',None)
    def run(ev):
        p = subprocess.run([binary],capture_output=True,env=ev,timeout=5,check=True)
        assert not p.stderr, p.stderr
        return p.stdout
    with tempfile.TemporaryDirectory() as td:
        assert run(env)==b'-1\n'
        env['DUR_STORAGE_ROOT']=td
        assert run(env)==b'-2\n'
        path = Path(td)/'source.dur'
        def checked(data):
            path.write_bytes(data)
            out = run(env)
            assert out.endswith(b'\n0\n'), (data,out)
            return out[:-3]
        cases.update({b"/*abc*/return /*x*/ 2+3*4; //done",b"return 1/*x*/2;",b"ret/**/urn 2;",b"return 1/*was not closed",b"return 12abc;",b"return(4/*abc*/+2);",b"return/*x*/ 1;",b"return 1; //after",b"return 1==2;", b"return 1<<2;"})
        yes = no = lexical = 0
        for data in sorted(cases):
            try: want = oracle(data)
            except ValueError: want = None
            got = checked(data)
            if want is None:
                assert re.fullmatch(rb'ERR [0-9]+',got), (data,want,got)
                no += 1
            else:
                assert want==got, (data,want,got)
                if want.startswith(b"ERR"): lexical += 1
                else: yes += 1
        for data,want in [(b' '*503+b'return 0;',b'POSTFIX 0'),(b' '*504+b'return 0;',b'ERR limit'),(b'return '+b'('*12+b'1'+b')'*12+b';',b'POSTFIX 1'),(b'return '+b'('*13+b'1'+b')'*13+b';',b'ERR stack_limit'),(b'return '+b'1+'*31+b'1;',b'POSTFIX 1'+b' 1 +'*31),(b'return '+b'1+'*32+b'1;',b'ERR token_limit')]:
            assert checked(data)==want,(data,want)
        print(f'{yes} exact postfix outputs, {no} syntax refusals, {lexical} exact lexer refusals, 6 exact resource boundaries, 2 authority/file checks')
if __name__ == '__main__': main()
