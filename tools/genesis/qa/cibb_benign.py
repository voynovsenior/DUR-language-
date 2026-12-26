import os,sys,subprocess,tempfile,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from typed_control_oracle import parse,wire,invocation,eval_ir
emit,runner,old=map(lambda x:Path(x).resolve(),sys.argv[1:4])
counts={}
def add(k):counts[k]=counts.get(k,0)+1
with tempfile.TemporaryDirectory() as td:
 d=Path(td);env={**os.environ,'DUR_STORAGE_ROOT':td};src=d/'source.dur';pr=d/'program.cibb';arg=d/'args.ciab'
 def call(exe):return subprocess.check_output([exe],env=env,timeout=10).decode().removesuffix('\n0\n')
 sources=[
 'pure int main(int n){mut int i=0;mut int x=0;while(i<n){if(i==5){break;}x=x+i;i=i+1;}return x;}',
 'pure int main(int n){mut int i=0;mut int x=0;while(i<n){i=i+1;if(i%2==0){continue;}x=x+i;}return x;}',
 'pure int main(int n){mut int i=0;while(i<n){i=i+1;}return i;}',
 ]
 for s in sources:
  raw=wire(parse(s)[0]);src.write_text(s);assert call(emit)=='CIBB '+raw.hex();add('wire_exact')
  if s==sources[-1]:assert call(old)=='CIBA '+(b'CIBA'+raw[4:]).hex();add('prior_wire_exact')
  pr.write_bytes(raw)
  for n in range(-10,65):
   arg.write_bytes(invocation((n,))); want=eval_ir(parse(s)[0],(n,));got=call(runner);assert got==want,(n,got,want)
   add('native_semantics')
 for s in ('pure int main(){break;return 0;}','pure int main(){continue;return 0;}'):
  src.write_text(s);assert call(emit).startswith('ERR ');add('ordinary_unsupported')
print(json.dumps({'emit_sha256':hashlib.sha256(emit.read_bytes()).hexdigest(),'run_sha256':hashlib.sha256(runner.read_bytes()).hexdigest(),'counts':counts,'unexpected':0,'proof':False},indent=2))
