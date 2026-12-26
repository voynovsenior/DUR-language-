"""Own checked C++17 project export and separate native objects, finite local comparisons."""
import argparse,collections,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
M=-(1<<63); X=(1<<63)-1
def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=run(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p.read_bytes()) if p.is_file()else None)for p in (root,*root.rglob('*'))}
def scalar(z):return ['i64',str(z)]if M<=z<=X else ['trap','overflow']
def value(r):return ['trap',r['trap']['kind']]if r['outcome']=='trapped'else (['bool',str(r['value']['bool']).lower()]if 'bool'in r['value']else ['i64',r['value']['int']])
def literal(v):
 if v==M:return 'std::int64_t{INT64_MIN}'
 return 'std::int64_t{'+('-' if v<0 else '')+'INT64_C('+str(abs(v))+')}'
def execute(cmd,cwd=None):
 p=subprocess.run(cmd,cwd=cwd,capture_output=True,timeout=120);assert not p.returncode,(cmd,p.stderr);return p.stdout
def main(p):
 c,ref=p.candidate.resolve(),p.reference.resolve(); d=p.dur.resolve();cpp=p.cxx.resolve();counts=collections.Counter()
 flags=['-std=c++17','-O1','-pedantic-errors','-fsanitize=undefined','-fno-sanitize-recover=all']
 with tempfile.TemporaryDirectory() as td:
  w=Path(td)
  for fmt in (2,3):
   root=w/f'project{fmt}';root.mkdir();lib='int plus(int a,int b){return a+b;} int minus(int a,int b){return a-b;} bool equal(int a,int b){return a==b;} int main(){return plus(20,22);}'
   files={'main.dur':lib} if fmt==2 else {'main.dur':'int main(){return plus(20,22);} int reverse(int a,int b){return minus(b,a);}','utils.dur':lib.split('int main()')[0]}
   (root/'dur.project').write_text(f'DURPROJECT {fmt}\nname sample{fmt}\nversion 1.0.0\nprofile typed\nentry main.dur\n'+('module utils.dur\n'if fmt==3 else ''))
   for f,s in files.items():(root/f).write_text(s)
   ok(ref,'project','lock',root);ok(ref,'project','build',root);pin=H((root/'dur.lock').read_bytes());base=snap(root);args=('project','convert',root,'--to','cpp','--lock-sha256',pin,'--into');assert run(ref,*args,w/'old').returncode and not (w/'old').exists();counts['prior_refused']+=1
   state=None
   for num,exe in enumerate((c,d)):
    out=w/f'cpp{fmt}-{num}';raw=ok(exe,*args,out);j=json.loads(raw);assert j['locked'] and not j['executed'] and not j['proof'] and j['target']=='cpp';assert raw==(out/'morph.json').read_bytes() and j['ir_sha256']==H((root/'project.durir').read_bytes())
    for x in j['outputs']:assert x['sha256']==H((out/x['file']).read_bytes())
    now={f.name:f.read_bytes()for f in out.iterdir()};assert state is None or state==now;state=now;counts['exact_export']+=1
    verified=json.loads(ok(exe,'project','verify-morph',root,'--to','cpp','--lock-sha256',pin,'--target-dir',out));assert verified['verified'] and not verified['executed'] and not verified['proof'];counts['exact_verify']+=1
    saved=snap(out);build=w/f'build{fmt}-{num}';build.mkdir();units=sorted(out.glob('unit_*.cpp'));assert units
    objs=[]
    for unit in units:
     obj=build/(unit.stem+'.o');execute([cpp,*flags,'-c',unit,'-o',obj]);objs.append(obj);counts['separate_objects']+=1
    binary=build/'standalone';execute([cpp,*flags,out/'dur_entry.cpp',*objs,'-o',binary]);assert execute([binary])==b'42\n';counts['standalone']+=1
    cases=[];wants=[];driver=['#include "dur_project.hpp"','#include <iostream>','int main(){std::cout << std::boolalpha;']
    for a,b in itertools.product((M,M+1,-1,0,1,X-1,X),repeat=2):
     for fn in ('plus','minus','equal')+(('reverse',)if fmt==3 else ()):
      want=['bool',str(a==b).lower()]if fn=='equal'else scalar(a+b if fn=='plus'else a-b if fn=='minus'else b-a);cases.append([fn,str(a),str(b)]);wants.append(want)
      driver.append('try{auto v=dur_genesis::dur_fn_'+fn+'('+literal(a)+','+literal(b)+');std::cout<<(std::is_same_v<decltype(v),bool>?"bool ":"i64 ")<<v<<"\\n";}catch(const dur_genesis::DurTrap& x){std::cout<<"trap "<<x.category()<<"\\n";}')
    driver.append('}');drv=build/'driver.cpp';drv.write_text('\n'.join(driver));binary=build/'driver';execute([cpp,*flags,'-I',out,drv,*objs,'-o',binary]);raw=execute([binary]);assert [x.split(' ',1)for x in raw.decode().splitlines()]==wants;counts['native_numeric']+=len(cases)
    bad=build/'wrong.cpp';bad.write_text('#include "dur_project.hpp"\nint main(){return dur_genesis::dur_fn_plus(1,2);}\n');assert subprocess.run([cpp,*flags,'-I',out,'-fsyntax-only',bad],capture_output=True,timeout=30).returncode;counts['exact_type_compile_fail']+=1
    for (fn,a,b),want in zip(cases,wants):assert value(json.loads(ok(exe,'run',root/'project.durir','--function',fn,'--arg',a,'--arg',b)))==want;counts['vm_numeric']+=1
    assert snap(out)==saved and snap(root)==base
    pre=snap(w);assert run(exe,*args,out).returncode and snap(w)==pre;counts['ordinary_refusal']+=1
    assert run(exe,'project','verify-morph',root,'--to','cpp','--lock-sha256','0'*64,'--target-dir',out).returncode and snap(w)==pre;counts['ordinary_refusal']+=1
 p.report.write_text(json.dumps({'candidate':H(c.read_bytes()),'dur':H(d.read_bytes()),'reference':H(ref.read_bytes()),'cxx':subprocess.check_output([cpp,'--version']).decode().splitlines()[0],'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','cxx','report'):a.add_argument('--'+n,type=Path,required=True)
 main(a.parse_args())
