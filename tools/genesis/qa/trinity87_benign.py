"""Checked finite comparisons of trusted own DUR and compiler-generated C++17."""
import argparse,collections,hashlib,itertools,json,re,subprocess,tempfile
from pathlib import Path
M=-(1<<63); X=(1<<63)-1
H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def typed(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=180)
def ok(exe,*a):
 p=typed(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.returncode,p.stdout,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p)if p.is_file()else None)for p in (root,*root.rglob('*'))}
def scalar(v):return ['i64',str(v)]if M<=v<=X else ['trap','overflow']
def val(v):return ['bool',v]if isinstance(v,bool)else ['i64',str(v)]
def want(fn,a):
 if fn=='main':return scalar(42)
 if fn=='sum':return scalar(a[0]+a[1])
 if fn=='delta':return scalar(a[0]-a[1])
 if fn=='divide':
  x,y=a
  if y==0:return ['trap','division_by_zero']
  if (x,y)==(M,-1):return ['trap','overflow']
  return scalar((abs(x)//abs(y))*(-1 if (x<0)!=(y<0) else 1))
 if fn=='shl':
  x,y=a
  if not 0<=y<64:return ['trap','invalid_shift']
  return scalar(x*(1<<y))
 if fn=='equal':return val(a[0]==a[1])
 if fn=='select':return val(a[0] and a[1])
 raise AssertionError(fn)
def main(p):
 c,d,ref,cpp=(getattr(p,k).resolve()for k in ('candidate','dur','reference','cxx'));counts=collections.Counter()
 # Use only an actual trusted compiler and ordinary source authored here.
 values=[M,-1,1,X]
 cases=[('main',())]+[(f,(a,b))for f in ('sum','delta','equal')for a,b in itertools.product(values,repeat=2)]+[('select',a)for a in itertools.product((False,True),repeat=2)]+[('divide',a)for a in [(M,-1),(7,0),(-7,3),(7,-3),(M,1),(X,3)]]+[('shl',a)for a in[(1,-1),(1,64),(X,1),(-1,63),(7,2)]]
 with tempfile.TemporaryDirectory()as td:
  w=Path(td)
  for fmt in (2,3):
   root=w/f'project{fmt}';root.mkdir()
   other='int sum(int a,int b){return a+b;} int delta(int a,int b){return a-b;} bool equal(int a,int b){return a==b;} bool select(bool a,bool b){return a&&b;} int divide(int a,int b){return a/b;} int shl(int a,int b){return a<<b;}'
   entry='int main(){return sum(19,23);}'
   (root/'dur.project').write_text(f'DURPROJECT {fmt}\nname trinityown{fmt}\nversion 1.0.0\nprofile typed\nentry main.dur\n'+('module own.dur\n'if fmt==3 else ''))
   (root/'main.dur').write_text(entry if fmt==3 else other+entry)
   if fmt==3:(root/'own.dur').write_text(other)
   for op in ('lock','build'):ok(ref,'project',op,root)
   pin=H(root/'dur.lock');out=w/f'cpp{fmt}';old=ok(ref,'project','convert',root,'--to','cpp','--lock-sha256',pin,'--into',out);assert old==(out/'morph.json').read_bytes()
   vectors=w/f'vectors{fmt}';vectors.write_text('DURVECTORS 1\n'+''.join(n+''.join(' '+str(v).lower()for v in a)+'\n'for n,a in cases))
   args=['project','trinity',root,'--to','cpp','--lock-sha256',pin,'--target-dir',out,'--vectors',vectors,'--compiler',cpp,'--compiler-sha256',H(cpp)]
   before=snap(w);assert typed(ref,*args).returncode!=0 and snap(w)==before;counts['prior_refused']+=1
   last=None
   for exe in (c,d):
    r=json.loads(ok(exe,*args));assert r['status']=='MATCHED_TESTS' and r['proof']is False and r['compiler_invoked'] and r['native_executed'] and r['compiler_pin_rechecked'] and r['matched']==r['vector_count']==len(cases) and r['native_trap_contract']=='arithmetic trap exit1 stderr with exact overflow, division_by_zero or invalid_shift category'
    assert r['lock_sha256']==pin and r['ir_sha256']==H(root/'project.durir')and r['morph_manifest_sha256']==H(out/'morph.json')and r['vectors_sha256']==H(vectors)and r['compiler_sha256']==H(cpp)and re.fullmatch('[0-9a-f]{64}',r['native_artifact_sha256'])
    for i,((fn,av),obs)in enumerate(zip(cases,r['observations'],strict=True)):
     expected=want(fn,av);assert obs==dict(index=i,function=fn,args=[val(v)for v in av],vm=expected,native=expected,matched=True),(obs,expected)
     counts['native_vm_math']+=1
    assert snap(w)==before;counts['no_write_match']+=1
    if last is not None:assert r==last;counts['dual_cli_exact_receipt']+=1
    last=r
    refused=typed(exe,*args[:-1],'0'*64);assert refused.returncode==2 and not refused.stderr
    rr=json.loads(refused.stdout);assert rr['status']=='UNSUPPORTED' and not rr['compiler_invoked'] and not rr['native_executed'] and rr['proof']is False and rr['observations']==[] and snap(w)==before;counts['ordinary_wrong_pin_no_write']+=1
 p.report.write_text(json.dumps({'candidate':H(c),'dur':H(d),'reference':H(ref),'cxx':H(cpp),'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','cxx','report'):a.add_argument('--'+n,type=Path,required=True)
 main(a.parse_args())
