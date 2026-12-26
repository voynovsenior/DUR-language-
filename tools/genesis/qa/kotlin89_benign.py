"""Own locked Kotlin/JVM project, native finite comparison and read-only receipts."""
import argparse,collections,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
M=-(1<<63); X=(1<<63)-1
H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def typed(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=typed(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.returncode,p.stdout,p.stderr);return p.stdout
def native(cmd):
 p=subprocess.run(cmd,capture_output=True,timeout=180);assert p.returncode==0,(cmd,p.stdout,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p)if p.is_file()else None)for p in (root,*root.rglob('*'))}
def lit(v):
 if isinstance(v,bool):return str(v).lower()
 if v==M:return 'Long.MIN_VALUE'
 return str(v)+'L'
def expected(z):return z if M<=z<=X else 'overflow'
def main(p):
 c,d,ref,kt,java=(getattr(p,k).resolve()for k in ('candidate','dur','reference','kotlinc','java'));counts=collections.Counter()
 with tempfile.TemporaryDirectory()as td:
  w=Path(td)
  for fmt in (2,3):
   root=w/f'project{fmt}';root.mkdir();lib='int sum(int a,int b){return a+b;} int delta(int a,int b){return a-b;} bool equal(int a,int b){return a==b;}'
   entry='int main(){return sum(19,23);}'
   (root/'dur.project').write_text(f'DURPROJECT {fmt}\nname ownkt{fmt}\nversion 1.0.0\nprofile typed\nentry main.dur\n'+('module math.dur\n'if fmt==3 else ''))
   (root/'main.dur').write_text(entry if fmt==3 else lib+entry)
   if fmt==3:(root/'math.dur').write_text(lib)
   for op in ('lock','build'):ok(ref,'project',op,root)
   pin=H(root/'dur.lock');before=snap(root);args=('project','convert',root,'--to','kotlin','--lock-sha256',pin,'--into')
   for lang in ('c','javascript','cpp'):
    old=w/f'prior{fmt}-{lang}';new=w/f'current{fmt}-{lang}';route=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into')
    assert ok(ref,*route,old)==ok(c,*route,new)
    assert {f.name:f.read_bytes()for f in old.iterdir()}=={f.name:f.read_bytes()for f in new.iterdir()}
    route=('project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir')
    assert ok(ref,*route,old)==ok(c,*route,new);counts['prior_project_receipts_exact']+=1
   assert typed(ref,*args,w/'old').returncode and not (w/'old').exists();counts['prior_refusal']+=1
   edges=[M,M+1,-1,0,1,X-1,X]; cases=[(fn,(a,b),a==b if fn=='equal' else expected(a+b if fn=='sum'else a-b))for fn in('sum','delta','equal')for a,b in itertools.product(edges,repeat=2)]+[('main',(),42)]
   last=None;prior_receipts=None
   for i,cli in enumerate((c,d)):
    dest=w/f'export{fmt}-{i}';raw=ok(cli,*args,dest);r=json.loads(raw);assert r['target']=='kotlin' and r['locked'] and not r['executed'] and not r['proof'] and H(root/'project.durir')==r['ir_sha256'] and r['lock_sha256']==pin and raw==(dest/'morph.json').read_bytes()
    assert len(list(dest.glob('*.kt')))>=2 and all(H(dest/u['file'])==u['sha256']for u in r['outputs'])
    content={str(f.relative_to(dest)):f.read_bytes()for f in dest.iterdir()if f.is_file()};assert last is None or content==last;last=content;counts['exact_export']+=1
    verify=('project','verify-morph',root,'--to','kotlin','--lock-sha256',pin,'--target-dir',dest);receipt=ok(cli,*verify);rr=json.loads(receipt);assert rr['verified'] and rr['exact_membership'] and not rr['executed'] and not rr['proof'] and not rr['wrote_files'];assert prior_receipts is None or receipt==prior_receipts;prior_receipts=receipt;counts['exact_verify']+=1
    for fn,av,v in cases:
     vm=json.loads(ok(cli,'run',root/'project.durir','--function',fn,*sum((['--arg',str(x).lower()]for x in av),[])));assert vm['trap']['kind']==v if isinstance(v,str) else vm['outcome']=='returned' and vm['value']==({'bool':v}if isinstance(v,bool)else {'int':str(v)});counts['vm_math']+=1
    assert snap(root)==before
    pre=snap(w);assert typed(cli,*args,dest).returncode and snap(w)==pre;counts['ordinary_refusal']+=1
    assert typed(cli,'project','verify-morph',root,'--to','kotlin','--lock-sha256','0'*64,'--target-dir',dest).returncode and snap(w)==pre;counts['ordinary_refusal']+=1
    if i:continue
    saved=snap(dest);build=w/f'build{fmt}';build.mkdir();drv=build/'Driver.kt';jar=build/'program.jar'
    lines=['fun main(){']
    for fn,av,v in cases:
     k='bool'if isinstance(v,bool)else 'i64';call='DurProgram.dur_fn_'+fn+'('+','.join(map(lit,av))+')'
     lines.append(f'try {{ val v={call}; println("{k} "+v) }} catch(t: DurProgram.DurTrap) {{ println("trap "+t.kind.name) }}')
    lines.append('}');drv.write_text('\n'.join(lines)+'\n');native([kt,'-Werror',*sorted(dest.glob('*.kt')),drv,'-include-runtime','-d',jar]);counts['actual_jvm_compiles']+=1
    assert native([java,'-cp',jar,'DurProgram'])==b'42\n';counts['standalone']+=1
    expected_lines=['trap '+v if isinstance(v,str)else 'bool '+str(v).lower()if isinstance(v,bool)else 'i64 '+str(v)for _,_,v in cases]
    assert native([java,'-cp',jar,'DriverKt']).decode().splitlines()==expected_lines;counts['jvm_math']+=len(cases);counts['exact_traps']+=sum(isinstance(v,str)for _,_,v in cases);assert snap(dest)==saved
 p.report.write_text(json.dumps({'candidate':H(c),'dur':H(d),'reference':H(ref),'kotlinc':H(kt),'java':H(java),'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','kotlinc','java','report'):a.add_argument('--'+n,type=Path,required=True)
 main(a.parse_args())
