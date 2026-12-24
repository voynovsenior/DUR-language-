"""Independent recursive parser and bigint oracle for immutable local i64 bindings."""
import argparse, os, random, re, subprocess, tempfile
from pathlib import Path
from selfhost_lexer_oracle import oracle as lex_oracle
from return_static_oracle import LOW,HIGH,OP

def oracle(data):
    if len(data)>512:return 'ERR limit'
    lex=lex_oracle(data)
    if lex.startswith('ERR'):return lex
    tokens=[(data[int(a):int(b)],int(a),tag) for tag,a,b in (line.split() for line in lex.splitlines()[1:])]
    i=0; slots={}; instructions=[]; count=0
    class Reject(Exception):pass
    def fail(reason='syntax', pos=None):
        raise Reject(f'ERR {reason} {tokens[i][1] if pos is None else pos}')
    def take():
        nonlocal i
        t=tokens[i]; i+=1
        return t
    def eat(text):
        if tokens[i][0]!=text:fail()
        return take()
    def atom():
        nonlocal count
        text,at,tag=tokens[i]
        if text==b'(':
            take(); count+=1; expr(); eat(b')'); count+=1
        elif tag=='decimal':
            if len(text)>9:fail(pos=at+9)
            take(); count+=1; instructions.append(('PUSH_I64',int(text)))
        elif tag=='name':
            if text not in slots:fail('unknown',at)
            take(); count+=1; instructions.append(('LOAD_I64',slots[text]))
        else:fail()
    def term():
        nonlocal count
        atom()
        while tokens[i][0]==b'*':
            take(); count+=1; atom(); instructions.append(('MUL_I64',None))
    def expr():
        nonlocal count
        term()
        while tokens[i][0] in (b'+',b'-'):
            op=take()[0]; count+=1; term(); instructions.append(('ADD_I64' if op==b'+' else 'SUB_I64',None))
    try:
        while tokens[i][0]==b'int':
            if len(slots)==8:return 'ERR binding_limit'
            take(); name,at,tag=tokens[i]
            if tag!='name':fail()
            if name in slots:fail('duplicate',at)
            take(); eat(b'='); expr(); eat(b';')
            instructions.append(('BIND_I64',len(slots)));slots[name]=len(slots)
        eat(b'return'); expr();eat(b';')
        if tokens[i][2]!='eof':fail()
        if count>64:return 'ERR token_limit'
        instructions.append(('RETURN_I64',None))
    except Reject as err:return str(err)
    lines=['BIND-IR-v1 i64']+[op+(f' {arg}' if arg is not None else '') for op,arg in instructions]
    values=[];stack=[]
    operations={s:f for s,f in OP.values()}
    for index,(op,arg) in enumerate(instructions):
        if op=='PUSH_I64':stack.append(arg)
        elif op=='LOAD_I64':stack.append(values[arg])
        elif op=='BIND_I64':values.append(stack.pop());assert not stack
        elif op=='RETURN_I64':return '\n'.join(lines+[f'RESULT {stack[0]}'])
        else:
            b,a=stack.pop(),stack.pop();result=operations[op](a,b)
            if not LOW<=result<=HIGH:return '\n'.join(lines+[f'TRAP overflow {index}'])
            stack.append(result)
    raise AssertionError('missing return')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('binary', type=Path)
    p=parser.parse_args().binary.resolve()
    cases={b'int x=20;int y=x+1;return y*2;',b'int x=1;int y=x+x; return x-y;',b'int x=0-2097152; int y=x*2097152*2097152;return y-1;',b'int x=999999999*999999999*999999999;return 0;',b'int x=1;int y=x;int z=y;return z;',b'int /*x*/ alpha=42;return alpha;',b'int x=1;int x=2;return x;',b'int x=x;return x;',b'int x=y;int y=1;return y;',b'int x=1;return X;',b'int int=1;return 1;',b'int x=;return 1;',b'int x=1;',b'return 1;int x=2;',b'int x=1;return x+x*2;',b'int x=1;return x/2;',b'int x=1;return x+=1;',b'bool x=true;return x;',b'int x=1\x00;return x;',b'int _x=4; int X=_x+1;return X;',b'',b'int',b'int a',b'int a=',b'int a=1',b'return',b'return;',b'int a=1; return 0; extra',b'int a=1;int b=a/*x*/a;return b;',b'int a=1;return a+*2;',b'int a=1;return (a;',b'int a=1;return a);',b'int a=1234567890;return a;'}
    rng=random.Random(43)
    names=[b'alpha',b'beta',b'gamma',b'delta',b'epsilon',b'zeta',b'eta',b'theta']
    for _ in range(500):
        slots=[]; parts=[]
        def expr(depth):
            atoms=[b'0',b'1',b'2',b'999999999',b'2097152']+slots
            if depth==0 or rng.randrange(3)==0:return rng.choice(atoms)
            return b'('+expr(depth-1)+rng.choice((b'+',b'-',b'*'))+expr(depth-1)+b')'
        for name in names[:rng.randrange(5)]:
            parts.extend([b'int ',name,b'=',expr(1),b';'])
            slots.append(name)
        parts.extend([b'return ',expr(2),b';'])
        data=b''.join(parts);cases.add(data)
        if slots:cases.add(data[:-1]+b'+missing;')
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None)
    def run(e):
        v=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not v.stderr,v.stderr
        return v.stdout
    with tempfile.TemporaryDirectory() as td:
        assert run(env)==b'-1\n'
        env['DUR_STORAGE_ROOT']=td;assert run(env)==b'-2\n'
        path=Path(td)/'source.dur'
        def check(data):
            path.write_bytes(data);got=run(env)
            assert path.read_bytes()==data
            assert got.endswith(b'\n0\n'),(data,got)
            return got[:-3].decode()
        valid=traps=refused=0
        for data in sorted(cases):
            want=oracle(data);got=check(data)
            assert want==got,(data,want,got)
            if want.startswith('ERR'):refused+=1
            elif '\nTRAP overflow ' in want:traps+=1
            else:valid+=1
        eight=b''.join(b'int '+x+b'=1;' for x in names)
        for data,want in [(eight+b'return theta;',oracle(eight+b'return theta;')),(eight+b'int iota=1;return iota;','ERR binding_limit'),(b' '*504+b'return 0;','ERR limit'),(b'return '+b'('*13+b'1'+b')'*13+b';','ERR stack_limit'),(b'return '+b'1+'*32+b'1;','ERR token_limit')]:
            assert check(data)==want,(data,want)
        print(f'{valid} exact result+binding IR, {traps} ordered overflow+IR, {refused} exact diagnostic refusals, 5 limit edges, 2 authority checks')
if __name__=='__main__':main()
