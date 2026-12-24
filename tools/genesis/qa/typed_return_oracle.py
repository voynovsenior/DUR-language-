"""Independent recursive precedence parser, static types and Python bigint oracle."""
import argparse,itertools,operator,os,random,subprocess,tempfile
from pathlib import Path
from selfhost_lexer_oracle import oracle as lex_oracle
from return_static_oracle import LOW,HIGH

OPS={b'+':('ADD',operator.add),b'-':('SUB',operator.sub),b'*':('MUL',operator.mul),b'==':('EQ',operator.eq),b'!=':('NE',operator.ne),b'<':('LT',operator.lt),b'<=':('LE',operator.le),b'>':('GT',operator.gt),b'>=':('GE',operator.ge)}
LEVELS=((b'==',b'!='),(b'<',b'<=',b'>',b'>='),(b'+',b'-'),(b'*',))
def oracle(data):
    if len(data)>512:return 'ERR limit'
    lex=lex_oracle(data)
    if lex.startswith('ERR'):return lex
    tokens=[(data[int(a):int(b)],int(a),tag) for tag,a,b in (line.split() for line in lex.splitlines()[1:])]
    i=0; count=0; ir=[]
    class Reject(Exception):pass
    def fail(pos=None):raise Reject(f'ERR syntax {tokens[i][1] if pos is None else pos}')
    def take():
        nonlocal i
        t=tokens[i];i+=1;return t
    def eat(text):
        if tokens[i][0]!=text:fail()
        return take()
    def atom():
        nonlocal count
        text,at,tag=tokens[i]
        if text==b'(':
            take();count+=1;expr(0);eat(b')');count+=1
        elif tag=='decimal':
            if len(text)>9:fail(at+9)
            take();count+=1;ir.append(('I64',int(text)))
        elif text in (b'true',b'false'):
            take();count+=1;ir.append(('BOOL',text==b'true'))
        else:fail()
    def expr(level):
        nonlocal count
        if level==len(LEVELS):atom();return
        expr(level+1)
        while tokens[i][0] in LEVELS[level]:
            op=take()[0];count+=1;expr(level+1);ir.append((op,None))
    try:
        eat(b'return');expr(0);eat(b';')
        if tokens[i][2]!='eof':fail()
        if count>64:return 'ERR token_limit'
    except Reject as err:return str(err)
    types=[];lines=['TYPED-RETURN-IR-v1']
    for i,(op,arg) in enumerate(ir):
        if op in ('I64','BOOL'):
            types.append(op)
            lines.append(f'PUSH_{op} '+(str(arg).lower() if op=='BOOL' else str(arg)))
        else:
            b,a=types.pop(),types.pop()
            if a!=b or (a!='I64' and op not in (b'==',b'!=')):return f'ERR type {i}'
            lines.append(OPS[op][0]+'_'+a)
            types.append('I64' if op in (b'+',b'-',b'*') else 'BOOL')
    ty=types[0]
    stack=[]
    for i,(op,arg) in enumerate(ir):
        if op in ('I64','BOOL'):stack.append(arg)
        else:
            b,a=stack.pop(),stack.pop();result=OPS[op][1](a,b)
            if op in (b'+',b'-',b'*') and not LOW<=result<=HIGH:return '\n'.join(lines+[f'TRAP overflow {i}'])
            stack.append(result)
    return '\n'.join(lines+[f'RESULT {ty} '+str(stack[0]).lower()])

def main():
    parser=argparse.ArgumentParser();parser.add_argument('binary',type=Path);p=parser.parse_args().binary.resolve()
    cases={b'',b'return;',b'return 1+;',b'return true&&false;',b'return true||false;',b'return !false;',b'return (true;',b'return 1);',b'return false;return true;',b'return true<false;',b'return 1==true;',b'return 2097152*2097152*2097152+true;',b'return 2097152*2097152*2097152==0;',b'return (0-2097152)*2097152*2097152<0;',b'return (1<2)==true;',b'return 1<2<3;',b'return true==false==false;',b'return /*x*/true;',b'return 12abc;',b'return 1/*',b'return false\x00;',b'return 1234567890;',b'return true==1<2;'}
    atoms=(b'0',b'1',b'2',b'2097152',b'999999999',b'(0-1)',b'true',b'false')
    for a,b,op in itertools.product(atoms,atoms,OPS):cases.add(b'return '+a+op+b+b';')
    extremes=(b"(2097152*2097152*2097152)",b"((0-2097152)*2097152*2097152)",b"((0-2097152)*2097152*2097152-1)",b"(999999999*999999999*999999999)")
    for a,b,op in itertools.product(extremes,(b'0',b'1',b'(0-1)'),OPS):
        cases.add(b'return '+a+op+b+b';')
    for a,b,op in itertools.product(extremes,extremes,(b'==',b'<',b'>=')):
        cases.add(b'return '+a+op+b+b';')
    rng=random.Random(44)
    def expr(depth):
        if depth==0 or rng.randrange(3)==0:return rng.choice(atoms)
        return b'('+expr(depth-1)+rng.choice(tuple(OPS))+expr(depth-1)+b')'
    for _ in range(600):cases.add(b'return '+expr(3)+b';')
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None)
    def run(e):
        v=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not v.stderr,v.stderr
        return v.stdout
    with tempfile.TemporaryDirectory() as td:
        assert run(env)==b'-1\n';env['DUR_STORAGE_ROOT']=td;assert run(env)==b'-2\n'
        path=Path(td)/'source.dur'
        def check(data):
            path.write_bytes(data);got=run(env)
            assert path.read_bytes()==data
            assert got.endswith(b'\n0\n'),(data,got)
            return got[:-3].decode()
        ints=bools=traps=types=refused=0
        for data in sorted(cases):
            want=oracle(data);got=check(data);assert got==want,(data,want,got)
            if got.startswith('ERR type '):types+=1
            elif got.startswith('ERR'):refused+=1
            elif '\nTRAP overflow ' in got:traps+=1
            elif '\nRESULT BOOL ' in got:bools+=1
            else:ints+=1
        for data,want in [(b' '*504+b'return 0;','ERR limit'),(b'return '+b'('*13+b'true'+b')'*13+b';','ERR stack_limit'),(b'return '+b'1+'*32+b'1;','ERR token_limit')]:
            assert check(data)==want
        print(f'{ints} exact i64+IR, {bools} exact bool+IR, {traps} ordered overflow, {types} exact type refusals, {refused} syntax/lexer refusals, 3 limits, 2 authority checks')
if __name__=='__main__':main()
