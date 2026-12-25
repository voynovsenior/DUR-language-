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
    types=[];slots=[];lines=['TYPED-UNARY-IR-v1']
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
        elif op in ('NEG','NOT'):
            t='I64' if op=='NEG' else 'BOOL'
            if types[-1]!=t:return f'ERR type {i}'
            lines.append(op+'_'+t)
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
        elif name.startswith('RETURN_'): b=bytes([15])
        elif name=='IF_BOOL': b=bytes([16])
        elif name=='ELSE': b=bytes([17])
        elif name.startswith('END_IF_'): b=bytes([18])
        elif name=='NEG_I64': b=bytes([19])
        elif name=='NOT_BOOL': b=bytes([20])
        else: b=bytes([OP[name]])
        ops.append(b)
    return b'CIB4'+bytes([len(ops)])+b''.join(ops)

def main(emit,run):
    emit,run=Path(emit).resolve(),Path(run).resolve()
    env=dict(os.environ);env.pop("DUR_STORAGE_ROOT",None)
    def call(p,e):
        r=subprocess.run([p],capture_output=True,check=True,env=e,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    for p in (emit,run):assert call(p,env)==b'-1\n'
    values=('0','1','42','true','false','-1','!true','-(-1)','!(!false)','(0-1)','(-2097152)*2097152*2097152','-((-2097152)*2097152*2097152)','(999999999*999999999)*999999999')
    cases=set()
    for a,b,op in itertools.product(values,values,("+","*","<","==")):
        cases.add(f'return {a}{op}{b};')
    for a,prefix in itertools.product(values,("-","!","--","!!","-!","!-")):
        cases.add(f'return {prefix}({a});')
    for c,a,b in itertools.product(('!true','!false','!!true','-1'),values[:10],values[:10]):
        cases.add(f'if({c}){{return {a};}}else{{return {b};}}')
    for s in ('int x=-3;return --x;','bool x=!false;return !x;','int x=-(1+2)*3;return -x;',
              'if(!false){return 9;}else{return -((-2097152)*2097152*2097152);}',
              'if(!true){return 9;}else{return -((-2097152)*2097152*2097152);}',
              'if(!false){return 9;}else{return !1;}', 'return !;', 'return -;', 'return !true<false;',
              'return -1*2+3;', 'return -(1*2)+3;'):
        cases.add(s)
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td
        for p in (emit,run):assert call(p,env)==b'-2\n'
        def check(p,name,data):
            src=Path(td)/name;src.write_bytes(data);result=call(p,env);assert src.read_bytes()==data
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        totals={"I64":0,"BOOL":0,"overflow":0};refused=0
        for s in sorted(cases):
            expected=oracle(s.encode())
            got=check(emit,'source.dur',s.encode())
            if expected.startswith('ERR'):
                assert got==expected,(s,got,expected);refused+=1;continue
            raw=encode(expected);assert got=='CIB4 '+raw.hex(),(s,got,raw.hex())
            terminal=expected.splitlines()[-1]
            actual=check(run,'program.cib4',raw)
            assert actual==terminal,(s,terminal,actual)
            totals[terminal.split()[1]]+=1
        b=encode(oracle(b'return !false;'))
        malformed={b'CIB3'+b[4:]:'ERR wire magic',b+b'\x00':'ERR wire trailing',
                   b'CIB4\x02\x13\x0f':'ERR IR unary',
                   b'CIB4\x03\x05\x01\x13\x0f':'ERR type 1',
                   b'CIB4\x03\x01'+struct.pack('<q',1)+b'\x14\x0f':'ERR type 1'}
        for i in range(len(b)):
            malformed[b[:i]]='ERR wire length' if i<5 else 'ERR wire truncated'
        for data,expected in malformed.items():
            got=check(run,'program.cib4',data);assert got==expected,(data,got,expected)
        print(f'{totals}; {refused} source refusals; {len(malformed)} malformed wire refusals; 4 scope checks')
if __name__=='__main__':main(*sys.argv[1:])
