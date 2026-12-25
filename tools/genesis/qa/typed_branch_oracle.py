"""Independent recursive parser, typed branches and selected-only bigint evaluation."""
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
        if tokens[i][0]==b'if':
            take();eat(b'(');expr(0);eat(b')');ir.append(('IF',None))
            eat(b'{');eat(b'return');expr(0);eat(b';');eat(b'}');ir.append(('ELSE',None))
            eat(b'else');eat(b'{');eat(b'return');expr(0);eat(b';');eat(b'}');ir.append(('END_IF',None))
        else:
            eat(b'return');expr(0);eat(b';')
        if tokens[i][2]!='eof':fail()
        if count>64:return 'ERR token_limit'
        ir.append(('RETURN',None))
    except Reject as err:return str(err)
    types=[];slots=[];lines=['TYPED-BRANCH-IR-v1']
    for i,(op,arg) in enumerate(ir):
        if op in ('I64','BOOL'):
            types.append(op);lines.append(f'PUSH_{op} '+str(arg).lower())
        elif op=='LOAD':
            ty=slots[arg];types.append(ty);lines.append(f'LOAD_{ty} {arg}')
        elif op.startswith('BIND_') if isinstance(op,str) else False:
            ty=op[5:];current=types.pop()
            if current!=ty:return f'ERR type {i}'
            slots.append(ty);lines.append(f'{op} {arg}')
        elif op=='IF':
            if types.pop()!='BOOL':return f'ERR type {i}'
            lines.append('IF_BOOL')
        elif op=='ELSE':
            then_ty=types.pop();lines.append('ELSE')
        elif op=='END_IF':
            if types[0]!=then_ty:return f'ERR type {i}'
            lines.append(f'END_IF_{then_ty}')
        elif op=='RETURN':
            ty=types[0];lines.append(f'RETURN_{ty}')
        else:
            b,a=types.pop(),types.pop()
            if a!=b or (a!='I64' and op not in (b'==',b'!=')):return f'ERR type {i}'
            lines.append(OPS[op][0]+'_'+a)
            types.append('I64' if op in (b'+',b'-',b'*') else 'BOOL')
    stack=[];values=[]
    def execute(instructions):
        for i,(op,arg) in instructions:
            if op in ('I64','BOOL'):stack.append(arg)
            elif op=='LOAD':stack.append(values[arg])
            elif isinstance(op,str) and op.startswith('BIND_'):values.append(stack.pop())
            elif op=='RETURN':return '\n'.join(lines+[f'RESULT {ty} '+str(stack[0]).lower()])
            else:
                b,a=stack.pop(),stack.pop();result=OPS[op][1](a,b)
                if op in (b'+',b'-',b'*') and not LOW<=result<=HIGH:return '\n'.join(lines+[f'TRAP overflow {i}'])
                stack.append(result)
        return None
    indexed=list(enumerate(ir))
    if ('IF',None) not in ir:return execute(indexed)
    iff=ir.index(('IF',None));els=ir.index(('ELSE',None));end=ir.index(('END_IF',None))
    result=execute(indexed[:iff])
    if result is not None:return result
    choice=stack.pop();assert not stack
    result=execute(indexed[iff+1:els] if choice else indexed[els+1:end])
    if result is not None:return result
    return execute(indexed[end+1:])

def main():
    parser=argparse.ArgumentParser();parser.add_argument('binary',type=Path);p=parser.parse_args().binary.resolve()
    cases={b'if(true){return 1;}else{return 2;}',b'if(false){return 1;}else{return 2;}',b'int x=20; bool flag=x>10; if(flag){return x*2;}else{return x+2;}',b'if(1){return 1;}else{return 2;}',b'if(true){return false;}else{return true;}',b'if(true){return 1;}else{return false;}',b'if(false){return 2097152*2097152*2097152;}else{return 42;}',b'if(true){return 42;}else{return 2097152*2097152*2097152;}',b'if(true){return 2097152*2097152*2097152;}else{return 42;}',b'if(false){return 42;}else{return 2097152*2097152*2097152;}',b'if(2097152*2097152*2097152>0){return 1;}else{return 2;}',b'int x=2097152*2097152*2097152; if(true){return 1;}else{return 2;}',b'if(true){return 2097152*2097152*2097152;}else{return false;}',b'if(false){return true+1;}else{return 42;}',b'int x=1; if(true){return missing;}else{return x;}',b'int x=1; if(false){return 1;}else{return X;}',b'if(true){return 1;}',b'if(true)return 1;else return 2;',b'if(true){return 1;}else{return 2;}return 3;',b'if(true){return 1;}else{int x=1;return x;}',b'if(true){if(false){return 1;}else{return 2;}}else{return 3;}',b'if(true){return 1;}else{return 2;',b'if(true){return 1;}else',b'if(true){return 1;}else{',b'if(true){return 1;}else{return',b'if(',b'if',b'if(true',b'if(true)',b'if(){return 1;}else{return 2;}',b'return 42;',b'bool x=true;return x;',b'int x=1;return x+2;',b'',b'if(true){return 1;}else{return 2;}\x00'}
    cond=(b'true',b'false',b'1<2',b'1>2',b'(1<2)==true',b'(1==2)!=false',b'1',b'2097152*2097152*2097152>0')
    arms=(b'0',b'1',b'42',b'true',b'false',b'(0-2097152)*2097152*2097152',b'2097152*2097152*2097152',b'1<2',b'1+false')
    for c,a,b in itertools.product(cond,arms,arms):cases.add(b'if('+c+b'){return '+a+b';}else{return '+b+b';}')
    rng=random.Random(47)
    names=[b'alpha',b'beta',b'gamma']
    for _ in range(300):
        slots={'I64':[],'BOOL':[]};parts=[]
        def typed_expr(ty,depth):
            atoms=([b'0',b'1',b'2',b'999999999',b'2097152'] if ty=='I64' else [b'true',b'false'])+slots[ty]
            if depth==0 or rng.randrange(3)==0:return rng.choice(atoms)
            if ty=='I64':return b'('+typed_expr('I64',depth-1)+rng.choice((b'+',b'-',b'*'))+typed_expr('I64',depth-1)+b')'
            if rng.randrange(2):return b'('+typed_expr('I64',depth-1)+rng.choice((b'==',b'!=',b'<',b'<=',b'>',b'>='))+typed_expr('I64',depth-1)+b')'
            return b'('+typed_expr('BOOL',depth-1)+rng.choice((b'==',b'!='))+typed_expr('BOOL',depth-1)+b')'
        for name in names[:rng.randrange(1,3)]:
            ty=rng.choice(('I64','BOOL'));parts.extend([b'int ' if ty=='I64' else b'bool ',name,b'=',typed_expr(ty,1),b';']);slots[ty].append(name)
        ty=rng.choice(('I64','BOOL'))
        parts.extend([b'if(',typed_expr('BOOL',1),b'){return ',typed_expr(ty,1),b';}else{return ',typed_expr(ty,1),b';}'])
        cases.add(b''.join(parts))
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
        for data,want in [(b' '*504+b'return 0;','ERR limit'),(b'if('+b'('*13+b'true'+b')'*13+b'){return 1;}else{return 2;}','ERR stack_limit'),(b'if(true){return '+b'1+'*32+b'1;}else{return 2;}','ERR token_limit')]:
            assert check(data)==want,(data,want)
        skip_probes=trap_probes=0
        hazards=(b'2097152*2097152*2097152',b'999999999*999999999*999999999',b'(0-2097152)*2097152*2097152-1',b'(0-2097152)*2097152*2097152*(0-1)')
        for hazard in hazards:
            for c,a,b,skip in [(b'true',b'42',hazard,True),(b'false',hazard,b'42',True),(b'true',hazard,b'42',False),(b'false',b'42',hazard,False)]:
                data=b'if('+c+b'){return '+a+b';}else{return '+b+b';}'
                want=oracle(data);got=check(data);assert got==want
                if skip:
                    assert got.endswith('RESULT I64 42');skip_probes+=1
                else:
                    assert '\nTRAP overflow ' in got;trap_probes+=1
        print(f'{skip_probes} directed skipped-overflow probes, {trap_probes} directed selected-overflow probes')
        print(f'{ints} exact i64+IR, {bools} exact bool+IR, {traps} selected/eager ordered overflow, {types} exact type refusals, {refused} syntax/lexer/name refusals, 3 limits, 2 authority checks')
if __name__=='__main__':main()
