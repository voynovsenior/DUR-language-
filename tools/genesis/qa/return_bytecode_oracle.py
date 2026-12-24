"""Independent CIB1 encode/decode and strict constant-profile checks."""
import argparse, itertools, os, random, re, struct, subprocess, tempfile
from pathlib import Path
from return_pipeline_oracle import oracle as postfix_oracle
from return_static_oracle import expected
OP={'+':2,'-':3,'*':4}
def encode_source(data):
    got=postfix_oracle(data).decode()
    if got.startswith('ERR'): return got
    tokens=got.split()[1:]
    if len(tokens)>64: return "ERR token_limit"
    return b'CIB1'+bytes([len(tokens)])+b''.join(bytes([OP[t]]) if t in OP else b'\x01'+struct.pack('<q',int(t)) for t in tokens)

def wire_oracle(wire):
    if not 5<=len(wire)<=581: return 'ERR wire length'
    if wire[:4]!=b'CIB1': return 'ERR wire magic'
    count=wire[4]
    if not 1<=count<=64: return 'ERR wire count'
    pos=5; depth=0; tokens=[]
    for _ in range(count):
        if pos>=len(wire): return 'ERR wire truncated'
        op=wire[pos]; pos+=1
        if op==1:
            if len(wire)-pos<8: return 'ERR wire truncated'
            num=struct.unpack_from('<q',wire,pos)[0]; pos+=8
            if not 0<=num<=999999999: return 'ERR wire literal'
            tokens.append(num); depth+=1
        elif op in (2,3,4):
            if depth<2: return 'ERR wire stack'
            tokens.append(op); depth-=1
        else: return 'ERR wire opcode'
    if pos!=len(wire): return 'ERR wire trailing'
    if depth!=1: return 'ERR wire stack'
    return None

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('emit',type=Path); parser.add_argument('inspect',type=Path)
    opt=parser.parse_args(); emit=opt.emit.resolve(); inspect=opt.inspect.resolve()
    cases={b'',b'return 1+;',b'return 1/2;',b'return 12abc;',b'return 1/*',b'return 1;return 0;',b'return\xff 0;',b'return 1234567890;',b'return (3+4)*6;',b'return 2097152*2097152*2097152;',b'return (0-2097152)*2097152*2097152;',b'return '+b'1+'*31+b'1;',b'return '+b'1+'*32+b'1;',b' '*504+b'return 0;'}
    rng=random.Random(42)
    atoms=(b'0',b'1',b'2',b'2097152',b'999999999',b'(0-1)',b'(0-2097152)',b'(0-999999999)')
    for a,b,c in itertools.product(atoms,repeat=3):
        cases.add(b'return '+a+b'*'+b+b'*'+c+b';')
    def expr(depth):
        if depth==0 or rng.randrange(3)==0: return rng.choice(atoms)
        return b'('+expr(depth-1)+rng.choice((b'+',b'-',b'*'))+expr(depth-1)+b')'
    for _ in range(300): cases.add(b'return '+expr(3)+b';')
    env=os.environ.copy(); env.pop('DUR_STORAGE_ROOT',None)
    def run(p,e):
        v=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not v.stderr,v.stderr
        return v.stdout
    with tempfile.TemporaryDirectory() as td:
        for p in (emit,inspect): assert run(p,env)==b'-1\n'
        env['DUR_STORAGE_ROOT']=td
        for p in (emit,inspect): assert run(p,env)==b'-2\n'
        def check(p,name,data):
            src=Path(td)/name; src.write_bytes(data); got=run(p,env)
            assert src.read_bytes()==data
            assert got.endswith(b'\n0\n'),(data,got)
            return got[:-3].decode()
        valid=traps=refused=0
        for data in sorted(cases):
            try: want=encode_source(data)
            except ValueError: want=None
            got=check(emit,'source.dur',data)
            if want is None:
                assert re.fullmatch(r'ERR [0-9]+',got),(data,want,got)
                refused+=1
            elif isinstance(want,str):
                assert got==want,(data,want,got)
                refused+=1
            else:
                assert got=='CIB1 '+want.hex(),(data,want.hex(),got)
                assert wire_oracle(want) is None
                inspected=check(inspect,'program.cib',want)
                intended=expected(data)
                assert inspected==intended,(data,intended,inspected)
                if '\nTRAP overflow ' in intended: traps+=1
                else: valid+=1
        # Independent malformed-wire test generator. Every expected refusal exact.
        push=lambda n:b'\x01'+struct.pack('<q',n)
        base=b'CIB1\x03'+push(4)+push(9)+b'\x02'
        malformed={base[:n] for n in range(len(base))}
        malformed.update({base+b'\x00',b'BAD1'+base[4:],b'CIB1\x00',b'CIB1\x41',b'CIB1\x01'+push(-1),b'CIB1\x01'+push(1000000000),b'CIB1\x01'+push(-(2**63)),b'CIB1\x01'+push(2**63-1),b'CIB1\x02'+push(1)+push(2),b'CIB1\x01\x02',b'CIB1'+b'\x00'*578})
        malformed.update(b'CIB1\x01'+bytes([i]) for i in range(256) if i!=1)
        malformed.update(base[:4]+bytes([i])+base[5:] for i in range(256) if i!=3)
        n=0
        for wire in sorted(malformed):
            want=wire_oracle(wire)
            assert want is not None,wire
            got=check(inspect,'program.cib',wire)
            assert got==want,(wire,want,got)
            n+=1
        print(f'{valid} exact wire+result, {traps} exact wire+ordered trap, {refused} source refusals, {n} exact malformed wire refusals, 4 authority checks')
if __name__=='__main__': main()
