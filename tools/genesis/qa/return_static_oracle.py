"""Independent recursive parser + Python bigint constant-expression oracle."""
import argparse, itertools, os, random, re, subprocess, tempfile
from pathlib import Path
from return_pipeline_oracle import oracle as postfix_oracle

LOW,HIGH=-(2**63),2**63-1
OP={'+':('ADD_I64',lambda a,b:a+b),'-':('SUB_I64',lambda a,b:a-b),'*':('MUL_I64',lambda a,b:a*b)}
def expected(data):
    postfix=postfix_oracle(data).decode()
    if postfix.startswith('ERR'): return postfix
    tokens=postfix.split()[1:]
    lines=['CONST-IR-v1 i64']
    for token in tokens:
        lines.append(OP[token][0] if token in OP else 'PUSH_I64 '+token)
    stack=[]
    for i,token in enumerate(tokens):
        if token not in OP:
            stack.append(int(token))
            continue
        b,a=stack.pop(),stack.pop()
        result=OP[token][1](a,b)
        if not LOW<=result<=HIGH:
            return '\n'.join(lines+[f'TRAP overflow {i}'])
        stack.append(result)
    assert len(stack)==1
    return '\n'.join(lines+[f'RESULT {stack[0]}'])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('binary',type=Path)
    p=parser.parse_args().binary.resolve()
    cases={b'',b'return 1+;',b'return 1/2;',b'return 12abc;',b'return 1/*',b'return 1;return 0;',b'return\xff 0;',b'return 1234567890;',b'return 1+2*3;',b'return(1+2)*3;',b'return 8-4-2;',b'return /*x*/ 3+4;',b'return(0-2097152)*2097152*2097152;', b'return(0-2097152)*2097152*2097152-1;',b'return 0-(0-2097152)*2097152*2097152;',b'return (0-2097152)*2097152*2097152*(0-1);',b'return (0-2097152)*2097152*2097152*0;',b'return (0-2097152)*2097152*2097152+1;',b'return 2097152*2097152*2097152-1;',b'return 2097152*2097152*2097152+(999999999*999999999*999999999);',b'return (2097152*2097152*2097152)+(999999999*999999999*999999999);'}
    atoms=(b'0',b'1',b'2',b'2097152',b'999999999',b'(0-1)',b'(0-2097152)',b'(0-999999999)')
    for a,b,c in itertools.product(atoms, repeat=3):
        cases.add(b'return '+a+b'*'+b+b'*'+c+b';')
    rng=random.Random(41)
    def expr(depth):
        if depth==0 or rng.randrange(3)==0: return rng.choice(atoms)
        return b'('+expr(depth-1)+rng.choice((b'+',b'-',b'*'))+expr(depth-1)+b')'
    for _ in range(500):
        cases.add(b'return '+expr(3)+b';')
    env=os.environ.copy(); env.pop('DUR_STORAGE_ROOT',None)
    def run(e):
        v=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not v.stderr,v.stderr
        return v.stdout
    with tempfile.TemporaryDirectory() as td:
        assert run(env)==b'-1\n'
        env['DUR_STORAGE_ROOT']=td
        assert run(env)==b'-2\n'
        path=Path(td)/'source.dur'
        def check(data):
            path.write_bytes(data)
            got=run(env)
            assert path.read_bytes()==data
            assert got.endswith(b'\n0\n'),(data,got)
            return got[:-3].decode()
        valid=traps=refused=0
        for data in sorted(cases):
            try: want=expected(data)
            except ValueError: want=None
            got=check(data)
            if want is None:
                assert re.fullmatch(r'ERR [0-9]+',got),(data,want,got)
                refused+=1
            else:
                assert want==got,(data,want,got)
                if want.startswith('ERR'): refused+=1
                elif '\nTRAP overflow ' in want: traps+=1
                else: valid+=1
        for data,want in [(b' '*504+b'return 0;', 'ERR limit'),(b'return '+b'('*13+b'1'+b')'*13+b';','ERR stack_limit'),(b'return '+b'1+'*32+b'1;','ERR token_limit')]:
            assert check(data)==want
        print(f'{valid} exact result+IR, {traps} exact ordered overflow+IR, {refused} refusals, 3 limits, 2 authority checks')
if __name__=='__main__': main()
