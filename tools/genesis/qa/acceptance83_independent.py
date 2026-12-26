"""Own ordinary local TypeScript ESM project Morph; checked scalar comparisons only."""
import argparse,collections,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=-(1<<63); X=(1<<63)-1
def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=run(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p.read_bytes()) if p.is_file()else None)for p in (root,*root.rglob('*'))}
def scalar(z):return ['i64',str(z)]if M<=z<=X else ['trap','overflow']
def value(r):return ['trap',r['trap']['kind']]if r['outcome']=='trapped'else (['bool',r['value']['bool']]if 'bool'in r['value']else ['i64',r['value']['int']])
DRIVER="""
import fs from 'node:fs';
if(process.argv[1]!=='none') await import('./'+process.argv[1]);
const m=await import('./dur_project_link.mjs');const {DurTrap}=await import('./dur_runtime.mjs');
for(const [f,a,b] of JSON.parse(fs.readFileSync(0,'utf8'))){
 try{const x=m['dur_fn_'+f](BigInt(a),BigInt(b));console.log(JSON.stringify(typeof x==='boolean'?['bool',x]:['i64',String(x)]));}
 catch(e){if(!(e instanceof DurTrap))throw e;console.log(JSON.stringify(['trap',e.kind]));}
}
"""
def main(p):
 c,ref=p.candidate.resolve(),p.reference.resolve(); d=p.dur.resolve();node=p.node.resolve();tsc=p.tsc.resolve();counts=collections.Counter();assert subprocess.check_output([node,tsc,'--version']).strip()==b'Version 5.9.3'
 with tempfile.TemporaryDirectory() as td:
  w=Path(td)
  for fmt in (2,3):
   root=w/f'project{fmt}';root.mkdir();lib='int plus(int a,int b){return a+b;} int minus(int a,int b){return a-b;} bool equal(int a,int b){return a==b;} int main(){return plus(20,22);}'
   files={'main.dur':lib} if fmt==2 else {'main.dur':'int main(){return plus(20,22);} int reverse(int a,int b){return minus(b,a);}','utils.dur':lib.split('int main()')[0]}
   (root/'dur.project').write_text(f'DURPROJECT {fmt}\nname sample{fmt}\nversion 1.0.0\nprofile typed\nentry main.dur\n'+('module utils.dur\n'if fmt==3 else ''))
   for f,s in files.items():(root/f).write_text(s)
   ok(ref,'project','lock',root);ok(ref,'project','build',root);pin=H((root/'dur.lock').read_bytes());base=snap(root);args=('project','convert',root,'--to','typescript','--lock-sha256',pin,'--into')
   assert run(ref,*args,w/'old').returncode and not (w/'old').exists();counts['prior_refused']+=1
   state=None
   for num,exe in enumerate((c,d)):
    out=w/f'js{fmt}-{num}';raw=ok(exe,*args,out);j=json.loads(raw);assert j['locked'] and not j['executed'] and not j['proof'] and j['target']=='typescript';assert raw==(out/'morph.json').read_bytes() and j['ir_sha256']==H((root/'project.durir').read_bytes())
    for x in j['outputs']:assert x['sha256']==H((out/x['file']).read_bytes())
    now={f.name:f.read_bytes()for f in out.iterdir()};assert state is None or state==now;state=now;counts['exact_export']+=1
    verified=json.loads(ok(exe,'project','verify-morph',root,'--to','typescript','--lock-sha256',pin,'--target-dir',out));assert verified['verified'] and not verified['executed'] and not verified['proof'];counts['exact_verify']+=1
    compiled=w/f'compiled{fmt}-{num}';inputs=sorted(out.glob('*.mts'));t=subprocess.run([node,tsc,'--strict','--noEmitOnError','--target','ES2022','--module','NodeNext','--outDir',compiled,*inputs],capture_output=True,timeout=60);assert not t.returncode and not t.stdout and not t.stderr,(t.stdout,t.stderr);assert set(f.name for f in compiled.iterdir())=={f.with_suffix('.mjs').name for f in inputs};counts['strict_compiled']+=1
    assert subprocess.check_output([node,compiled/'dur_entry.mjs'],cwd=compiled)==b'42\n';counts['standalone']+=1
    cases=[];wants=[]
    for a,b in itertools.product((M,M+1,-1,0,1,X-1,X),repeat=2):
     for fn in ('plus','minus','equal')+(('reverse',)if fmt==3 else ()):
      want=['bool',a==b]if fn=='equal'else scalar(a+b if fn=='plus'else a-b if fn=='minus'else b-a);cases.append([fn,str(a),str(b)]);wants.append(want)
    saved=snap(out);unit=Path(j['units'][0]['output']).with_suffix('.mjs').name
    for first in ('none',unit):
     proc=subprocess.run([node,'--input-type=module','-e',DRIVER,first],cwd=compiled,input=json.dumps(cases),text=True,capture_output=True,timeout=60);assert not proc.returncode and not proc.stderr,proc.stderr
     assert [json.loads(x)for x in proc.stdout.splitlines()]==wants;counts['node_numeric']+=len(cases)
    for (fn,a,b),want in zip(cases,wants):assert value(json.loads(ok(exe,'run',root/'project.durir','--function',fn,'--arg',a,'--arg',b)))==want;counts['vm_numeric']+=1
    assert snap(out)==saved and snap(root)==base
    pre=snap(w);assert run(exe,*args,out).returncode and snap(w)==pre;counts['ordinary_refusal']+=1
    assert run(exe,'project','verify-morph',root,'--to','typescript','--lock-sha256','0'*64,'--target-dir',out).returncode and snap(w)==pre;counts['ordinary_refusal']+=1
 p.report.write_text(json.dumps({'candidate':H(c.read_bytes()),'dur':H(d.read_bytes()),'reference':H(ref.read_bytes()),'node':H(node.read_bytes()),'tsc':H(tsc.read_bytes()),'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','node','tsc','report'):a.add_argument('--'+n,type=Path,required=True)
 main(a.parse_args())
