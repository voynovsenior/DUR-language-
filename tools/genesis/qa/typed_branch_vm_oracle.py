"""Independent CIB3 execution differential with the Python source oracle."""
import itertools, os, random, struct, subprocess, sys, tempfile
from pathlib import Path
from typed_branch_oracle import oracle
from typed_branch_wire_oracle import wire

def main(binary):
    p=Path(binary).resolve()
    env=dict(os.environ); env.pop("DUR_STORAGE_ROOT",None)
    def run(e):
        r=subprocess.run([p],capture_output=True,env=e,check=True,timeout=10)
        assert not r.stderr,r.stderr
        return r.stdout
    assert run(env)==b'-1\n'
    rng=random.Random(4949)
    extreme=("0","1","0-1","2097152*2097152*2097152",
             "(0-2097152)*2097152*2097152",
             "((0-2097152)*2097152*2097152)-1",
             "((0-2097152)*2097152*2097152)*(0-1)",
             "999999999*999999999*999999999",
             "999999999*999999999+999999999")
    cases=set()
    for c,a,b in itertools.product(("true","false"),extreme,extreme):
        cases.add(f"if({c}){{return {a};}}else{{return {b};}}")
    for a,b,op in itertools.product(extreme,("0","1","(0-1)","2","(0-2)"),("+","-","*","<",">","==","!=")):
        cases.add(f"return ({a}){op}{b};")
    for _ in range(500):
        a,b=rng.choice(extreme),rng.choice(extreme)
        op=rng.choice(["+","-","*"])
        cmp=rng.choice(["<",">","==","!="])
        cases.add(f"int x=({a});int y=({b});bool flag=x{cmp}y;if(flag){{return x{op}y;}}else{{return y{op}x;}}")
    for a,b,c in itertools.product(("true","false"),repeat=3):
        cases.add(f"bool a={a};bool b={b};if({c}){{return a==b;}}else{{return a!=b;}}")
    with tempfile.TemporaryDirectory() as td:
        env['DUR_STORAGE_ROOT']=td;assert run(env)==b'-2\n'
        src=Path(td)/'program.cib3'
        def check(data):
            src.write_bytes(data);result=run(env)
            assert src.read_bytes()==data
            assert result.endswith(b'\n0\n'),result
            return result[:-3].decode()
        totals={"I64":0,"BOOL":0,"overflow":0}
        for s in sorted(cases):
            expected=oracle(s.encode())
            assert not expected.startswith('ERR'),(s,expected)
            terminal=expected.splitlines()[-1]
            data=wire(expected)
            got=check(data)
            assert got==terminal,(s,data.hex(),terminal,got)
            totals[terminal.split()[1]]+=1
        canonical=wire(oracle(b'if(true){return 1;}else{return 2;}'))
        for i in range(len(canonical)):
            assert check(canonical[:i])==('ERR wire length' if i<5 else 'ERR wire truncated')
        bads={canonical+b'x':'ERR wire trailing',b'CIB2'+canonical[4:]:'ERR wire magic'}
        for word in (0,1,77,255):
            bads[b'CIB3'+bytes([word])+canonical[5:]]='ERR wire count'
        for op in range(19,256):
            bads[b'CIB3\x02'+bytes([op])+b'\x0f']='ERR wire opcode'
        # Valid prefixes but malformed skipped arms: reject before runtime.
        v=b'\x05\x01';i=b'\x01'+struct.pack('<q',1)
        bads[b'CIB3\x07'+v+b'\x10'+i+b'\x11'+v+b'\x12\x0f']='ERR type 5'
        bads[b'CIB3\x06'+v+b'\x10'+v+b'\x11'+v+b'\x0f']='ERR IR return'
        for data,expected in bads.items():
            got=check(data);assert got==expected,(data.hex(),expected,got)
        print(f'{totals}; {len(canonical)+len(bads)} malformed wire refusals; 2 storage authority checks; exact terminal trap indices and no input writes')
if __name__=='__main__':main(sys.argv[1])
