"""Finite benign local acceptance; Python checked arithmetic and immutable package inventory."""
import argparse,collections,hashlib,itertools,json,struct,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=-(1<<63); X=(1<<63)-1
def run(exe,*args):
 return subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=120)
def ok(exe,*args):
 p=run(exe,*args);assert p.returncode==0 and not p.stderr,(args,p.stderr,p.stdout);return p.stdout
def snap(root):
 return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p.read_bytes()) if p.is_file() else None) for p in (root,*root.rglob('*'))}
def scalar(z):return ['i64',str(z)] if M<=z<=X else ['trap','overflow']
def div(a,b):return [-1,'division_by_zero'] if not b else (abs(a)//abs(b))*(1 if (a<0)==(b<0) else -1)
def main(p):
 c,ref=p.candidate.resolve(),p.reference.resolve(); py=p.python.resolve(); prior=H(ref.read_bytes());cur=H(c.read_bytes());counts=collections.Counter()
 with tempfile.TemporaryDirectory() as td:
  wd=Path(td)
  for fmt in [2,3]:
   root=wd/f'p{fmt}';root.mkdir(); files={'main.dur':b'int main(){return add(20,22);} int add(int a,int b){return a+b;} int sub(int a,int b){return a-b;} int mul(int a,int b){return a*b;} int divi(int a,int b){return a/b;} bool equal(int a,int b){return a==b;}'}
   if fmt==3:
    files={'main.dur':b'int main(){return add(20,22);}','lib.dur':files['main.dur'].split(b'} ',1)[1]}
   manifest=(f'DURPROJECT {fmt}\nname sample{fmt}\nversion 1.2.3\nprofile typed\nentry main.dur\n'+('module lib.dur\n' if fmt==3 else '')).encode()
   (root/'dur.project').write_bytes(manifest)
   for f,data in files.items():(root/f).write_bytes(data)
   ok(ref,'project','lock',root);ok(ref,'project','build',root);lock=H((root/'dur.lock').read_bytes());ok(ref,'project','pack',root,'--lock-sha256',lock,'--budget','500')
   pack=root/'project.durpkg'; raw=pack.read_bytes(); pin=H(raw)
   if p.mode in ('package','both'):
    ver=json.loads(ok(ref,'package','verify',pack,'--sha256',pin,'--budget','500','--slot-budget','10000'))
    assert raw[:9]==b'DURPKG 1\n'; pos=9;fields=[]
    while pos<len(raw):
     n=struct.unpack_from('>I',raw,pos)[0];pos+=4;fields.append(raw[pos:pos+n]);pos+=n
    assert fields==[manifest,*files.values(),(root/'dur.lock').read_bytes(),(root/'project.durir').read_bytes()]
    rows=['DURPKGMETA 1',f'package {pin} {len(raw)}',f'name sample{fmt}','version 1.2.3',f'manifest {fmt} {H(manifest)} {len(manifest)}',f'lock {H(fields[-2])} {len(fields[-2])}',f'ir {H(fields[-1])} {len(fields[-1])}',f'sources {len(files)}']
    rows.extend(f'source {f} {H(b)} {len(b)}' for f,b in files.items())
    rows.extend(f'{k.replace("_","-")} {ver[k]}' for k in ['max_fuel','max_call_depth','max_frame_stack','max_frame_locals','max_live_scalar_slots'])
    want=('\n'.join(rows)+'\n').encode();meta=wd/f'p{fmt}.meta';meta.write_bytes(want);base=snap(wd)
    for exe in [c,*([p.dur.resolve()] if p.dur else [])]:
     for budget in ['500','1000']:
      assert ok(exe,'package','metadata',pack,'--sha256',pin,'--budget',budget)==want;counts['metadata_exact']+=1
      args=('package','verify-metadata',pack,'--sha256',pin,'--metadata',meta,'--metadata-sha256',H(want),'--budget',budget)
      v=json.loads(ok(exe,*args));assert v['canonical_metadata_verified'] and not any(v[k] for k in ['executed','linked','wrote_files','signature_verified','package_native_dependencies']);counts['verify_exact']+=1;assert snap(wd)==base
     for tag,args in [('wrong pin',('package','metadata',pack,'--sha256','0'*64,'--budget','500')),('missing pin file',('package','verify-metadata',pack,'--sha256',pin,'--metadata',wd/'absent.meta','--metadata-sha256',H(want),'--budget','500'))]:
      result=run(exe,*args);assert result.returncode and not result.stdout and snap(wd)==base;counts['ordinary_refusal']+=1
   if p.mode in ('python','both'):
    target=wd/f't{fmt}';ok(ref,'project','convert',root,'--to','python','--lock-sha256',lock,'--into',target); vals=[M,M+1,-2,-1,0,1,2,X-1,X]; cases=[]
    for a,b in itertools.product(vals,repeat=2):
     for fn in ['add','sub','mul','divi','equal']:
      if fn=='divi':want=['trap','division_by_zero'] if b==0 else scalar(div(a,b))
      elif fn=='equal':want=['bool',a==b]
      else:want=scalar({'add':a+b,'sub':a-b,'mul':a*b}[fn])
      cases.append((fn,(a,b),want))
    for k in range(0,len(cases),64):
     batch=cases[k:k+64]; v=wd/f'v{fmt}.dvt';v.write_text('DURVECTORS 1\n'+''.join(f'{fn} {a} {b}\n' for fn,(a,b),_ in batch));base=snap(wd)
     args=('project','trinity',root,'--to','python','--lock-sha256',lock,'--target-dir',target,'--vectors',v,'--interpreter',py,'--interpreter-sha256',H(py.read_bytes()))
     assert run(ref,*args).returncode
     receipt=json.loads(ok(c,*args));assert receipt['matched']==len(batch) and not receipt['proof'] and not receipt['compiled_artifact'];assert snap(wd)==base
     for row,(fn,_,want) in zip(receipt['observations'],batch):
      assert row['function']==fn and row['vm']==want and row['interpreted']==(['trap','arithmetic_trap'] if want[0]=='trap' else want) and row['matched'],(row,want)
      counts['numerical_observation']+=1
     if p.dur:assert json.loads(ok(p.dur.resolve(),*args))==receipt;counts['dual_cli_receipt']+=1
     result=run(c,*args[:-1],'0'*64);assert result.returncode==2 and not json.loads(result.stdout)['interpreter_invoked'] and snap(wd)==base;counts['wrong_pin_refusal']+=1
 assert H(c.read_bytes())==cur and H(ref.read_bytes())==prior
 p.report.write_text(json.dumps({'candidate':cur,'reference':prior,'counts':counts,'proof':False,'unexpected':0},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','reference','python','report'):a.add_argument('--'+n,type=Path,required=True)
 a.add_argument('--dur',type=Path);a.add_argument('--mode',choices=['python','package','both'],default='both'); main(a.parse_args())
