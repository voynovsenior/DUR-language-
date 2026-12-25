"""Independent recursive parser, typed branches and selected-only bigint evaluation."""
import argparse, itertools, os, random, subprocess, tempfile
from pathlib import Path
from selfhost_lexer_oracle import oracle as lex_oracle
from typed_return_oracle import OPS,LEVELS
from return_static_oracle import LOW,HIGH

def oracle(data,args):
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
        if text in (b'-',b'!'):
            take();count+=1;atom();ir.append(('NEG' if text==b'-' else 'NOT',None))
        elif text==b'(':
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
        eat(b'pure');ret=take()[0]
        if ret not in (b'int',b'bool'):return 'ERR entry header'
        eat(b'main');eat(b'(')
        while tokens[i][0]!=b')':
            if len(names)>=4:return 'ERR parameter_limit'
            typ=take()[0]
            if typ not in (b'int',b'bool'):return 'ERR entry parameter'
            name,at,tag=tokens[i]
            if tag!='name':return 'ERR entry parameter'
            if name in names:fail('duplicate',at)
            take();ir.append(('PARAM_I64' if typ==b'int' else 'PARAM_BOOL',len(names)));names[name]=len(names)
            if tokens[i][0]==b')':break
            eat(b',')
            if tokens[i][0]==b')':return 'ERR entry parameter'
        eat(b')');eat(b'{')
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
        eat(b'}')
        if tokens[i][2]!='eof':fail()
        if count>64:return 'ERR token_limit'
        ir.append(('RETURN',1 if ret==b'int' else 2))
    except Reject as err:return str(err)
    types=[];slots=[];lines=['TYPED-ENTRY-IR-v1']
    for i,(op,arg) in enumerate(ir):
        if op in ('I64','BOOL'):
            types.append(op);lines.append(f'PUSH_{op} '+str(arg).lower())
        elif op=='LOAD':
            ty=slots[arg];types.append(ty);lines.append(f'LOAD_{ty} {arg}')
        elif isinstance(op,str) and op.startswith('PARAM_'):
            slots.append(op[6:]);lines.append(f'{op} {arg}')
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
        elif op in ('NEG','NOT'):
            t='I64' if op=='NEG' else 'BOOL'
            if types[-1]!=t:return f'ERR type {i}'
            lines.append(op+'_'+t)
        elif op=='RETURN':
            ty=types[0]
            if arg!=(1 if ty=='I64' else 2):return f'ERR type {i}'
            lines.append(f'RETURN_{ty}')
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
            elif isinstance(op,str) and op.startswith('PARAM_'):values.append(args[arg])
            elif isinstance(op,str) and op.startswith('BIND_'):values.append(stack.pop())
            elif op in ('NEG','NOT'):
                v=stack.pop();result=-v if op=='NEG' else not v
                if op=='NEG' and not LOW<=result<=HIGH:return '\n'.join(lines+[f'TRAP overflow {i}'])
                stack.append(result)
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

import struct,sys
from typed_binding_bytecode_oracle import OP
def encode(report):
    ops=[]
    for line in report.splitlines()[1:-1]:
        name,*operand=line.split()
        if name=='PUSH_I64': b=bytes([1])+struct.pack('<q',int(operand[0]))
        elif name=='PUSH_BOOL': b=bytes([5,int(operand[0]=='true')])
        elif name.startswith('LOAD_'): b=bytes([12,int(operand[0])])
        elif name.startswith('BIND_'): b=bytes([13 if name.endswith('I64') else 14,int(operand[0])])
        elif name.startswith('RETURN_'): b=bytes([15,1 if name.endswith('I64') else 2])
        elif name.startswith('PARAM_'): b=bytes([21 if name.endswith('I64') else 22,int(operand[0])])
        elif name=='IF_BOOL': b=bytes([16])
        elif name=='ELSE': b=bytes([17])
        elif name.startswith('END_IF_'): b=bytes([18])
        elif name=='NEG_I64': b=bytes([19])
        elif name=='NOT_BOOL': b=bytes([20])
        else: b=bytes([OP[name]])
        ops.append(b)
    return b'CIB5'+bytes([len(ops)])+b''.join(ops)

def args_wire(values):
    out=b'CIA5'+bytes([len(values)])
    for value in values:
        out+=bytes([2,int(value)]) if isinstance(value,bool) else bytes([1])+struct.pack('<q',value)
    return out

def main(emit,run):
    emit,run=Path(emit).resolve(),Path(run).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (emit,run):assert call(p,env)==b'-1\n'
    values=(-2**63,-2**63+1,-100,-2,-1,0,1,2,100,2**63-2,2**63-1)
    cases=[]
    for op,a,b in itertools.product(("+","-","*","<",">","==","!="),values,values):
        ty='int' if op in "+-*" else 'bool'
        cases.append((f'pure {ty} main(int a,int b){{return a{op}b;}}',(a,b)))
    for a,b,c in itertools.product(values,values,(False,True)):
        cases.append(('pure int main(int a,bool c,int b){int x=a;if(!c){return -x;}else{return a+b;}}',(a,c,b)))
    for a,b,c,d in itertools.product((False,True),repeat=4):
        cases.append(('pure bool main(bool a,bool b,bool c,bool d){if(a){return b==c;}else{return !d;}}',(a,b,c,d)))
    for a in values:
        cases.append(('pure bool main(int a){return a>0;}',(a,)))
    cases += [('pure int main(){return 42;}',()),('pure bool main(){return !false;}',()),
              ('pure int main(int a){return !true;}',(1,)),
              ('pure bool main(int a){if(true){return true;}else{return a;}}',(1,)),
              ('pure int main(bool a){return -a;}',(True,)),
              ('pure bool main(bool a){return a+1;}',(True,)),
              ('pure bool main(bool a,bool a){return a;}',(True,False)),
              ('pure int main(int a,int b,int c,int d,int e){return a;}',(1,2,3,4,5)),
              ('pure int main(int a,){return a;}',(1,))]
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td
        for p in (emit,run):assert call(p,env)==b'-2\n'
        src=Path(td)/'source.dur';program=Path(td)/'program.cib5';arguments=Path(td)/'args.cia5'
        program.write_bytes(b'')
        assert call(run,env)==b'-3\n'
        def check(p):
            originals=[(f,f.read_bytes()) for f in (src,program,arguments) if f.exists()]
            result=call(p,env);assert all(f.read_bytes()==v for f,v in originals)
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        totals={"I64":0,"BOOL":0,"overflow":0};refused=0;compiled={}
        for s,args in cases:
            expected=oracle(s.encode(),args)
            if s not in compiled:
                src.write_bytes(s.encode());compiled[s]=check(emit)
            got=compiled[s]
            if expected.startswith('ERR'):
                assert got==expected,(s,got,expected);refused+=1;continue
            raw=encode(expected);assert got=='CIB5 '+raw.hex(),(s,got,raw.hex())
            terminal=expected.splitlines()[-1]
            program.write_bytes(raw);arguments.write_bytes(args_wire(args));actual=check(run)
            assert actual==terminal,(s,args,terminal,actual)
            totals[terminal.split()[1]]+=1
        prefix=b'pure int main(int a,bool b){if(b){return -a;}else{return a;}}'
        for n in range(len(prefix)):
            src.write_bytes(prefix[:n])
            got=check(emit)
            assert got.startswith('ERR '),(n,got)
        raw=encode(oracle(b'pure int main(int a,bool b){if(b){return -a;}else{return a;}}',(0,True)))
        program.write_bytes(raw)
        b=args_wire((0,True))
        malformed={b'CIA4'+b[4:]:'ERR args magic',b+b'\x00':'ERR args trailing',
                   b'CIA5\x01'+b[5:]:'ERR args count',
                   b'CIA5\x02\x02'+b[6:]:'ERR args type',
                   b[:-1]+b'\x02':'ERR args bool'}
        for i in range(len(b)):
            malformed[b[:i]]='ERR args length' if i<5 else 'ERR args truncated'
        for data,expected in malformed.items():
            arguments.write_bytes(data);got=check(run);assert got==expected,(data,got,expected)
        arguments.write_bytes(b)
        bad_programs={b'CIB4'+raw[4:]:'ERR wire magic',raw+b'\x00':'ERR wire trailing',
                      b'CIB5\x03\x05\x01\x15\x00\x0f\x02':'ERR IR parameter',
                      b'CIB5\x02\x05\x01\x0f\x01':'ERR type 1',
                      b'CIB5\x03\x15\x01\x0c\x00\x0f\x01':'ERR IR parameter'}
        for data,expected in bad_programs.items():
            program.write_bytes(data);got=check(run);assert got==expected,(data,got,expected)
        print(f'{totals}; {len(compiled)} compiled unique function sources; {refused} source refusals; {len(malformed)} malformed arguments; {len(bad_programs)} malformed programs; {len(prefix)} truncated source prefix refusals; 5 scope/input checks')
if __name__=='__main__':main(*sys.argv[1:])
