"""Independent CIB2 wire encoding, bounded decode/type checks and static results."""
import argparse,itertools,os,random,struct,subprocess,tempfile
from pathlib import Path
from typed_binding_oracle import oracle as source_oracle
from typed_return_oracle import OPS
OP={'ADD_I64':2,'SUB_I64':3,'MUL_I64':4,'EQ_I64':6,'EQ_BOOL':6,'NE_I64':7,'NE_BOOL':7,'LT_I64':8,'LE_I64':9,'GT_I64':10,'GE_I64':11}
def encode_report(report):
    if report.startswith('ERR'):return report
    lines=report.splitlines()[1:-1]
    result=bytearray(b'CIB2'+bytes([len(lines)]))
    for line in lines:
        parts=line.split();name=parts[0]
        if name=='PUSH_I64':result.extend(b'\x01'+struct.pack('<q',int(parts[1])))
        elif name=='PUSH_BOOL':result.extend(bytes([5,int(parts[1]=='true')]))
        elif name.startswith('LOAD_'):result.extend(bytes([12,int(parts[1])]))
        elif name.startswith('BIND_'):result.extend(bytes([13 if name.endswith('I64') else 14,int(parts[1])]))
        elif name.startswith('RETURN_'):result.append(15)
        else:result.append(OP[name])
    return bytes(result)

def wire_oracle(wire):
    if not 5<=len(wire)<=662:return 'ERR wire length'
    if wire[:4]!=b'CIB2':return 'ERR wire magic'
    count=wire[4]
    if not 2<=count<=73:return 'ERR wire count'
    pos=5;ir=[]
    for _ in range(count):
        if pos>=len(wire):return 'ERR wire truncated'
        op=wire[pos];pos+=1;arg=0
        if not 1<=op<=15:return 'ERR wire opcode'
        if op==1:
            if len(wire)-pos<8:return 'ERR wire truncated'
            arg=struct.unpack_from('<q',wire,pos)[0];pos+=8
        elif op in (5,12,13,14):
            if pos>=len(wire):return 'ERR wire truncated'
            arg=wire[pos];pos+=1
        ir.append((op,arg))
    if pos!=len(wire):return 'ERR wire trailing'
    stack=[];slots=[];returned=False
    for i,(op,arg) in enumerate(ir):
        if op in (1,5,12):
            if len(stack)>=32:return 'ERR IR stack'
            if op==1:
                if not 0<=arg<=999999999:return 'ERR IR literal'
                stack.append('I64')
            elif op==5:
                if arg not in (0,1):return 'ERR IR literal'
                stack.append('BOOL')
            else:
                if not 0<=arg<len(slots):return 'ERR IR load'
                stack.append(slots[arg])
        elif 2<=op<=11:
            if len(stack)<2:return 'ERR IR arithmetic'
            b,a=stack.pop(),stack.pop()
            if a!=b or (a!='I64' and op not in (6,7)):return f'ERR type {i}'
            stack.append('I64' if op<=4 else 'BOOL')
        elif op in (13,14):
            if arg!=len(slots) or arg>=8 or len(stack)!=1:return 'ERR IR bind'
            ty='I64' if op==13 else 'BOOL'
            if stack.pop()!=ty:return f'ERR type {i}'
            slots.append(ty)
        elif op==15:
            if len(stack)!=1 or i!=len(ir)-1:return 'ERR IR return'
            returned=True
        else:return 'ERR IR opcode'
    if not returned:return 'ERR IR return'
    return None

def main():
    parser=argparse.ArgumentParser();parser.add_argument('emit',type=Path);parser.add_argument('inspect',type=Path);opt=parser.parse_args()
    emit,inspect=opt.emit.resolve(),opt.inspect.resolve()
    cases={b'int x=20; bool y=x<42; return y==true;',b'bool x=true;bool y=x;return y;',b'int x=1;bool x=false;return x;',b'int x=true;return x;',b'bool x=1;return x;',b'int x=x;return x;',b'int x=y;int y=1;return x;',b'int x=2097152*2097152*2097152;bool y=1;return y;',b'int x=2097152*2097152*2097152;bool y=x<0;return y;',b'int x=(0-2097152)*2097152*2097152;return x;',b'bool x=true;return x+1;',b'int x=1;return X;',b'bool x=true;return x&&false;',b'int x=1;bool y=x==1;return y;',b'return 1+;',b'return 12abc;',b'',b'bool x=;',b'int x=1;',b'int x=1;return x; extra',b' '*504+b'return 0;'}
    rng=random.Random(46)
    names=[b'alpha',b'beta',b'gamma',b'delta']
    for a,b,op,ty in itertools.product((b'0',b'1',b'(0-1)',b'true',b'false'),(b'0',b'1',b'true',b'false'),OPS,(b'int',b'bool')):
        cases.add(ty+b' x='+a+op+b+b';return x;')
    for _ in range(300):
        slots={'I64':[],'BOOL':[]};parts=[]
        def expr(ty,depth):
            atoms=([b'0',b'1',b'2',b'999999999',b'2097152'] if ty=='I64' else [b'true',b'false'])+slots[ty]
            if depth==0 or rng.randrange(3)==0:return rng.choice(atoms)
            if ty=='I64':return b'('+expr('I64',depth-1)+rng.choice((b'+',b'-',b'*'))+expr('I64',depth-1)+b')'
            if rng.randrange(2):return b'('+expr('I64',depth-1)+rng.choice(tuple(OPS)[3:])+expr('I64',depth-1)+b')'
            return b'('+expr('BOOL',depth-1)+rng.choice((b'==',b'!='))+expr('BOOL',depth-1)+b')'
        for name in names[:rng.randrange(1,4)]:
            ty=rng.choice(('I64','BOOL'))
            parts.extend([b'int ' if ty=='I64' else b'bool ',name,b'=',expr(ty,1),b';']);slots[ty].append(name)
        parts.extend([b'return ',expr(rng.choice(('I64','BOOL')),2),b';']);cases.add(b''.join(parts))
    extremes=(b"(2097152*2097152*2097152)",b"((0-2097152)*2097152*2097152)",b"((0-2097152)*2097152*2097152-1)",b"(999999999*999999999*999999999)")
    for a,b,op in itertools.product(extremes,(b'0',b'1',b'(0-1)'),OPS):cases.add(b'int a='+a+b';int b='+b+b';return a'+op+b'b;')
    env=os.environ.copy();env.pop('DUR_STORAGE_ROOT',None)
    def run(p,e):
        v=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not v.stderr,v.stderr
        return v.stdout
    with tempfile.TemporaryDirectory() as td:
        for p in (emit,inspect):assert run(p,env)==b'-1\n'
        env['DUR_STORAGE_ROOT']=td
        for p in (emit,inspect):assert run(p,env)==b'-2\n'
        def check(p,name,data):
            src=Path(td)/name;src.write_bytes(data);got=run(p,env)
            assert src.read_bytes()==data
            assert got.endswith(b'\n0\n'),(data,got)
            return got[:-3].decode()
        ints=bools=traps=refused=0
        for data in sorted(cases):
            report=source_oracle(data);want=encode_report(report);got=check(emit,'source.dur',data)
            if isinstance(want,str):
                assert got==want,(data,want,got);refused+=1
            else:
                assert got=='CIB2 '+want.hex(),(data,want.hex(),got)
                assert wire_oracle(want) is None
                inspected=check(inspect,'program.cib2',want);assert inspected==report,(data,report,inspected)
                if '\nTRAP overflow ' in report:traps+=1
                elif '\nRESULT BOOL ' in report:bools+=1
                else:ints+=1
        push=lambda n:b'\x01'+struct.pack('<q',n)
        base=encode_report(source_oracle(b'int x=20;bool y=x<42;return y;'))
        malformed={base[:n] for n in range(len(base))}
        malformed.update(base[:4]+bytes([i])+base[5:] for i in range(256) if i!=base[4])
        malformed.update(b'CIB2\x02'+bytes([i])+b'\x0f' for i in range(256) if not 1<=i<=15)
        malformed.update({base+b'\x00',b'CIB1'+base[4:],b'CIB2'+b'\x00'*659,b'CIB2\x02'+push(-1)+b'\x0f',b'CIB2\x02'+push(1000000000)+b'\x0f',b'CIB2\x02\x05\x02\x0f',b'CIB2\x02\x0c\x00\x0f',b'CIB2\x03\x05\x01\x0d\x00\x0f',b'CIB2\x03'+push(0)+b'\x0e\x00\x0f',b'CIB2\x03'+push(0)+b'\x0d\x01\x0f',b'CIB2\x04\x05\x01'+push(1)+b'\x06\x0f',b'CIB2\x04\x05\x01\x05\x00\x08\x0f',b'CIB2\x02\x02\x0f',b'CIB2\x03\x05\x01\x0f\x0f',b'CIB2\x02\x05\x01\x05\x00'})
        n=0
        for wire in sorted(malformed):
            want=wire_oracle(wire);assert want is not None,wire
            got=check(inspect,'program.cib2',wire);assert got==want,(wire,want,got);n+=1
        print(f'{ints} exact wire+i64, {bools} exact wire+Bool, {traps} exact wire+ordered trap, {refused} source refusals, {n} exact malformed wire refusals, 4 authority checks')
if __name__=='__main__':main()
