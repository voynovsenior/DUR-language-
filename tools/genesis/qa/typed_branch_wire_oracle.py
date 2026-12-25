"""CIB3 source/wire differential test against independent Phase47 semantics."""
import itertools, os, struct, subprocess, sys, tempfile
from pathlib import Path
from typed_branch_oracle import oracle
from typed_binding_bytecode_oracle import OP

def wire(report):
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
        else: b=bytes([OP[name]])
        ops.append(b)
    return b'CIB3'+bytes([len(ops)])+b''.join(ops)

def main(emit,inspect):
    ex,ix=map(lambda p:Path(p).resolve(),(emit,inspect))
    with tempfile.TemporaryDirectory() as d:
        env=dict(os.environ,DUR_STORAGE_ROOT=d)
        def run(p,f,data):
            (Path(d)/f).write_bytes(data)
            r=subprocess.run([p],capture_output=True,env=env,check=True,timeout=5)
            assert not r.stderr and r.stdout.endswith(b'\n0\n')
            return r.stdout[:-3].decode()
        def decode(data): return run(ix,'program.cib3',data)
        checked=refused=traps=0
        for cond,x,y in itertools.product(('b','b==false','a','a<3'),*(('a','a+2','b','b==false','2097152*2097152*2097152'),)*2):
            s=f'int a=2;bool b=true;if({cond}){{return {x};}}else{{return {y};}}'.encode()
            expected=oracle(s)
            result=run(ex,'source.dur',s)
            if expected.startswith('ERR'):
                assert result==expected,(s,result,expected)
                refused+=1
                continue
            data=wire(expected)
            assert result=='CIB3 '+data.hex(),(s,result)
            assert decode(data)==expected,(s,expected)
            checked+=1
            traps+=int('TRAP overflow' in expected)
        # independent byte-level fixtures, checked for specific diagnostics
        v=b'\x05\x01'; i=b'\x01'+struct.pack('<q',1)
        cases=[(v+b'\x10'+v+b'\x11'+v+b'\x0f',6,'ERR IR return'),
          (i+b'\x10'+v+b'\x11'+v+b'\x12\x0f',7,'ERR type 1'),
          (v+b'\x10'+i+b'\x11'+v+b'\x12\x0f',7,'ERR type 5'),
          (v+b'\x11\x0f',3,'ERR IR branch'),(v+b'\x12\x0f',3,'ERR IR branch'),
          (v+b'\x10'+v+b'\x10\x0f',5,'ERR IR branch'),
          (v+b'\x10'+v+b'\x0e\x00\x0f',5,'ERR IR bind'),
          (v+b'\x10'+v+b'\x11'+v+b'\x12'+v+b'\x0f',8,'ERR IR branch')]
        for body,count,msg in cases:
            got=decode(b'CIB3'+bytes([count])+body);assert got==msg,(got,msg)
        canonical=wire(oracle(b'if(true){return 1;}else{return 2;}'))
        for n in range(len(canonical)):
            assert decode(canonical[:n])==('ERR wire length' if n<5 else 'ERR wire truncated')
        assert decode(canonical+b'x')=='ERR wire trailing'
        assert decode(b'CIB2'+canonical[4:])=='ERR wire magic'
        print(f'{checked} canonical encode/decode/selected results (including {traps} traps), {refused} source refusals, {len(cases)} invalid branch programs, {len(canonical)} truncations, 2 framing refusals')
if __name__=='__main__': main(*sys.argv[1:])
