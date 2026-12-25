"""Independent recursive parser, name table, static types and bigint constant fold."""
import argparse, itertools, os, random, subprocess, tempfile
from pathlib import Path
from selfhost_lexer_oracle import oracle as lex_oracle
from typed_return_oracle import OPS,LEVELS
from return_static_oracle import LOW,HIGH

def oracle(data):
    if len(data)>512:return 'ERR limit'
    lex=lex_oracle(data)
    if lex.startswith('ERR'):return lex
    tokens=[(data[int(a):int(b)],int(a),tag) for tag,a,b in (line.split() for line in lex.splitlines()[1:])]
    i=0; count=0; ir=[]; names={}
    class Reject(Exception):pass
    def fail(reason='syntax',pos=None):raise Reject(f'ERR {reason} {tokens[i][1] if pos is None else pos}')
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
            if len(text)>9:fail(pos=at+9)
            take();count+=1;ir.append(('I64',int(text)))
        elif text in (b'true',b'false'):
            take();count+=1;ir.append(('BOOL',text==b'true'))
        elif tag=='name':
            if text not in names:fail('unknown',at)
            take();count+=1;ir.append(('LOAD',names[text]))
        else:fail()
    def expr(level):
        nonlocal count
        if level==len(LEVELS):atom();return
        expr(level+1)
        while tokens[i][0] in LEVELS[level]:
            op=take()[0];count+=1;expr(level+1);ir.append((op,None))
    try:
        while tokens[i][0] in (b'int',b'bool'):
            if len(names)==8:return 'ERR binding_limit'
            ty=take()[0]; name,at,tag=tokens[i]
            if tag!='name':fail()
            if name in names:fail('duplicate',at)
            take();eat(b'=');expr(0);eat(b';')
            ir.append(('BIND_I64' if ty==b'int' else 'BIND_BOOL',len(names)));names[name]=len(names)
        eat(b'return');expr(0);eat(b';')
        if tokens[i][2]!='eof':fail()
        if count>64:return 'ERR token_limit'
        ir.append(('RETURN',None))
    except Reject as err:return str(err)
    types=[];slots=[];lines=['TYPED-BIND-IR-v1']
    for i,(op,arg) in enumerate(ir):
        if op in ('I64','BOOL'):
            types.append(op);lines.append(f'PUSH_{op} '+str(arg).lower())
        elif op=='LOAD':
            ty=slots[arg];types.append(ty);lines.append(f'LOAD_{ty} {arg}')
        elif op.startswith('BIND_') if isinstance(op,str) else False:
            ty=op[5:];current=types.pop()
            if current!=ty:return f'ERR type {i}'
            slots.append(ty);lines.append(f'{op} {arg}')
        elif op=='RETURN':
            ty=types[0];lines.append(f'RETURN_{ty}')
        else:
            b,a=types.pop(),types.pop()
            if a!=b or (a!='I64' and op not in (b'==',b'!=')):return f'ERR type {i}'
            lines.append(OPS[op][0]+'_'+a)
            types.append('I64' if op in (b'+',b'-',b'*') else 'BOOL')
    stack=[];values=[]
    for i,(op,arg) in enumerate(ir):
        if op in ('I64','BOOL'):stack.append(arg)
        elif op=='LOAD':stack.append(values[arg])
        elif op.startswith('BIND_') if isinstance(op,str) else False:values.append(stack.pop())
        elif op=='RETURN':return '\n'.join(lines+[f'RESULT {ty} '+str(stack[0]).lower()])
        else:
            b,a=stack.pop(),stack.pop();result=OPS[op][1](a,b)
            if op in (b'+',b'-',b'*') and not LOW<=result<=HIGH:return '\n'.join(lines+[f'TRAP overflow {i}'])
            stack.append(result)
    raise AssertionError('missing return')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('binary',type=Path);p=parser.parse_args().binary.resolve()
    cases={b'int x=20; bool y=x<42; return y==true;',b'bool x=true; bool y=x!=false; return x==y;',b'bool x=1;return x;',b'int x=true;return x;',b'int x=1;bool x=false;return x;',b'bool x=x;return x;',b'int x=y;bool y=true;return x;',b'int x=1;return X;',b'bool x=true;return x+1;',b'bool x=true;return x<false;',b'int x=2097152*2097152*2097152;bool y=1;return y;',b'int x=2097152*2097152*2097152;bool y=x==1;return y;',b'int x=(0-2097152)*2097152*2097152;bool y=x<0;return y;',b'int x=1;bool y=x>0;return x+y;',b'bool x=true;return true&&x;',b'int x=1;bool y=x==1;return y==false;',b'int x=1;bool y=true;bool z=x==1;return z==y;',b'bool _x=true; bool X=_x==true;return X;',b'int x=1;return y;',b'int x=;return 0;',b'bool int=true;return false;',b'int x=1;',b'return 1;bool x=true;',b'',b'bool',b'bool x',b'bool x=',b'return;',b'int x=1\x00;return x;',b'bool a=true;return a/* comment */;',b'return 123abc;'}
    rng=random.Random(45)
    names=[b'alpha',b'beta',b'gamma',b'delta',b'epsilon',b'zeta',b'eta',b'theta']
    for a,b,op in itertools.product((b'0',b'1',b'(0-1)',b'true',b'false'),(b'0',b'1',b'true',b'false'),OPS):
        for ty in (b'int',b'bool'):
            cases.add(ty+b' x='+a+op+b+b';return x;')
    for _ in range(500):
        slots=[]; parts=[]
        def expr(depth):
            atoms=[b'0',b'1',b'2',b'999999999',b'2097152',b'true',b'false']+slots
            if depth==0 or rng.randrange(3)==0:return rng.choice(atoms)
            return b'('+expr(depth-1)+rng.choice(tuple(OPS))+expr(depth-1)+b')'
        for name in names[:rng.randrange(5)]:
            parts.extend([rng.choice((b'int ',b'bool ')),name,b'=',expr(1),b';'])
            slots.append(name)
        parts.extend([b'return ',expr(2),b';'])
        data=b''.join(parts);cases.add(data)
        if slots:cases.add(data[:-1]+b'==missing;')
    # Type-directed programs exercise successful mixed-slot reads, not just rejection.
    for _ in range(300):
        slots={'I64':[],'BOOL':[]};parts=[]
        def typed_expr(ty,depth):
            atoms=([b'0',b'1',b'2',b'999999999',b'2097152'] if ty=='I64' else [b'true',b'false'])+slots[ty]
            if depth==0 or rng.randrange(3)==0:return rng.choice(atoms)
            if ty=='I64':
                return b'('+typed_expr('I64',depth-1)+rng.choice((b'+',b'-',b'*'))+typed_expr('I64',depth-1)+b')'
            if rng.randrange(2):
                return b'('+typed_expr('I64',depth-1)+rng.choice((b'==',b'!=',b'<',b'<=',b'>',b'>='))+typed_expr('I64',depth-1)+b')'
            return b'('+typed_expr('BOOL',depth-1)+rng.choice((b'==',b'!='))+typed_expr('BOOL',depth-1)+b')'
        for name in names[:rng.randrange(1,4)]:
            ty=rng.choice(('I64','BOOL'))
            parts.extend([b'int ' if ty=='I64' else b'bool ',name,b'=',typed_expr(ty,1),b';'])
            slots[ty].append(name)
        parts.extend([b'return ',typed_expr(rng.choice(('I64','BOOL')),2),b';'])
        cases.add(b''.join(parts))
    extremes=(b"(2097152*2097152*2097152)",b"((0-2097152)*2097152*2097152)",b"((0-2097152)*2097152*2097152-1)",b"(999999999*999999999*999999999)")
    for a,b,op in itertools.product(extremes,(b'0',b'1',b'(0-1)'),OPS):
        cases.add(b'int a='+a+b';int b='+b+b';return a'+op+b'b;')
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
        eight=b''.join(b'bool '+x+b'=true;' for x in names)
        for data,want in [(eight+b'return theta;',oracle(eight+b'return theta;')),(eight+b'int iota=1;return iota;','ERR binding_limit'),(b' '*504+b'return 0;','ERR limit'),(b'return '+b'('*13+b'true'+b')'*13+b';','ERR stack_limit'),(b'return '+b'1+'*32+b'1;','ERR token_limit')]:
            assert check(data)==want
        print(f'{ints} exact i64+IR, {bools} exact bool+IR, {traps} ordered overflow, {types} exact type refusals, {refused} syntax/lexer/name refusals, 5 limits, 2 authority checks')
if __name__=='__main__':main()
