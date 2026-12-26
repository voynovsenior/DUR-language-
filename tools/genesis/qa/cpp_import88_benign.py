"""Own pinned C++17 source project, finite native and typed VM comparisons."""
import argparse,collections,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
M=-(1<<63); X=(1<<63)-1
H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def typed(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=typed(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.returncode,p.stdout,p.stderr);return p.stdout
def native(cmd,cwd=None):
 p=subprocess.run(cmd,cwd=cwd,capture_output=True,timeout=120);assert p.returncode==0 and not p.stderr,(cmd,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p)if p.is_file()else None)for p in (root,*root.rglob('*'))}
def lit(v):
 if isinstance(v,bool):return str(v).lower()
 if v==M:return 'std::int64_t{INT64_MIN}'
 return 'std::int64_t{'+('-' if v<0 else '')+'INT64_C('+str(abs(v))+')}'
def main(p):
 c,d,ref,cpp=(getattr(p,k).resolve()for k in ('candidate','dur','reference','cxx'));counts=collections.Counter()
 with tempfile.TemporaryDirectory()as td:
  w=Path(td);root=w/'src';root.mkdir();out=w/'native';out.mkdir()
  head='#ifndef DURPROJECT_HPP\n#define DURPROJECT_HPP\n#include <cstdint>\nnamespace dur_source {\nstd::int64_t combine(std::int64_t a, std::int64_t b);\nstd::int64_t constant();\nbool eq(std::int64_t a, std::int64_t b);\nstd::int64_t main();\nstd::int64_t merge(std::int64_t a, std::int64_t b);\nstd::int64_t select(bool flag);\n}\n#endif\n'
  files={
   'lib.cpp':'std::int64_t combine(std::int64_t a, std::int64_t b) { return merge(a,b); }\nstd::int64_t main() { return constant(); }\n',
   'logic.cpp':'bool eq(std::int64_t a, std::int64_t b) { return a == b; }\nstd::int64_t merge(std::int64_t a, std::int64_t b) { return a | b; }\n',
   'math.cpp':'std::int64_t constant() { return std::int64_t{19} + std::int64_t{23}; }\nstd::int64_t select(bool flag) { if (flag) { return std::int64_t{11}; } else { return std::int64_t{17}; } }\n'}
  header=root/'durproject.hpp';header.write_text(head)
  for n,s in files.items():(root/n).write_text('#include "durproject.hpp"\nnamespace dur_source {\n'+s+'}\n')
  manifest=root/'cpp.import'
  def pin():
   text=f'CPPSOURCEPROJECT 1\nname owncpp\nversion 1.0.0\nnamespace dur_source\nheader durproject.hpp {H(header)}\n'
   for n in files:text+=f'{"entry" if n=="lib.cpp" else "module"} {n} {H(root/n)}\n'
   manifest.write_text(text);return H(manifest)
  m=pin();orig=snap(root);args=('project','import-source',root,'--from','cpp','--manifest-sha256',m,'--into')
  assert typed(ref,*args,w/'old').returncode and not (w/'old').exists();counts['prior_refusal']+=1
  edges=[M,M+1,-1,0,1,X-1,X]; cases=[(fn,(a,b),a|b if fn=='combine'else a==b)for fn in('combine','eq')for a,b in itertools.product(edges,repeat=2)]+[('select',(v,),11 if v else 17)for v in(False,True)]+[('main',(),42)]
  flags=['-std=c++17','-pedantic-errors','-O1','-fsanitize=undefined','-fno-sanitize-recover=all']
  objs=[]
  for n in files:
   obj=out/(Path(n).stem+'.o');native([cpp,*flags,'-c',root/n,'-o',obj]);objs.append(obj);counts['separate_native_objects']+=1
  driver=['#include "durproject.hpp"','#include <iostream>','#include <type_traits>','int main(){std::cout << std::boolalpha;']
  for fn,av,v in cases:
   driver.append('{auto z=dur_source::'+fn+'('+','.join(map(lit,av))+');std::cout<<(std::is_same_v<decltype(z),bool>?"bool ":"i64 ")<<z<<"\\n";}')
  driver.append('}');drv=out/'driver.cpp';drv.write_text('\n'.join(driver));exe=out/'driver';native([cpp,*flags,'-I',root,drv,*objs,'-o',exe]);expected=['bool '+str(v).lower()if isinstance(v,bool)else 'i64 '+str(v)for _,_,v in cases];assert native([exe]).decode().splitlines()==expected;counts['native_math']+=len(cases)
  last=None
  for i,cli in enumerate((c,d)):
   dest=w/f'import{i}';r=json.loads(ok(cli,*args,dest));assert r['profile']=='genesis-typed-cpp-project-source-import-v1' and r['source_manifest_sha256']==m and r['source_header_sha256']==H(header) and r['source_only'] and not r['executed'] and not r['proof'] and H(dest/'project.durir')==r['dur_ir_sha256']
   assert len(r['source_units'])==3
   for u in r['source_units']:assert H(root/u['source'])==u['source_sha256'] and H(dest/u['output'])==u['output_sha256']
   content={str(f.relative_to(dest)):f.read_bytes()for f in dest.iterdir()if f.is_file()};assert last is None or content==last;last=content;counts['exact_import']+=1
   for fn,av,v in cases:
    vm=json.loads(ok(cli,'run',dest/'project.durir','--function',fn,*sum((['--arg',str(x).lower()]for x in av),[])));assert vm['outcome']=='returned' and vm['value']==({'bool':v}if isinstance(v,bool)else {'int':str(v)});counts['vm_math']+=1
   assert snap(root)==orig
   before=snap(w);assert typed(cli,*args,dest).returncode and snap(w)==before;counts['ordinary_no_write']+=1
   assert typed(cli,'project','import-source',root,'--from','cpp','--manifest-sha256','0'*64,'--into',w/'wrongpin').returncode and snap(w)==before;counts['ordinary_no_write']+=1
  # Benign wrong prototype parameter spelling; re-pin all bytes, translator still refuses.
  header.write_text(head.replace('combine(std::int64_t a,','combine(std::int64_t different,'))
  bad=pin();before=snap(w)
  for cli in (c,d):
   assert typed(cli,'project','import-source',root,'--from','cpp','--manifest-sha256',bad,'--into',w/'wrongname').returncode and snap(w)==before;counts['ordinary_signature_refusal']+=1
 p.report.write_text(json.dumps({'candidate':H(c),'dur':H(d),'reference':H(ref),'cxx':H(cpp),'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','cxx','report'):a.add_argument('--'+n,type=Path,required=True)
 main(a.parse_args())
