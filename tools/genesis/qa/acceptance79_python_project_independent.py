#!/usr/bin/env python3
"""Independent real multi-unit Python project export/regeneration, actual CPython finite checks."""
import argparse,collections,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
from acceptance53_js_independent import exact_capability_append
import acceptance32 as a
from acceptance46_registry import snap
MIN=-(1<<63);MAX=(1<<63)-1
FILES={'lib.dur':'int forward(int a,int b){return sum(a,b);}int bit(int a,int b){return a^b;}\n','ops.dur':'int sum(int a,int b){return a+b;}int back(int a,int b){return bit(a,b);}\n','main.dur':'int main(){return forward(20,22);}\n'}
DRIVER="""import json,sys,importlib
first=sys.argv[1]
if first!='none':importlib.import_module(first)
import dur_project_link as d
from dur_runtime import DurTrap
for n,args in json.load(sys.stdin):
 try:
  x=getattr(d,'dur_fn_'+n)(*args)
  assert type(x) in (int,bool)
  print(json.dumps(x))
 except DurTrap:print(json.dumps('arithmetic_trap'))
"""
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def oracle(n,args,mut):
 if n in ('sum','forward','main'):
  a,b=args if args else (20,22);v=a-b if mut else a+b
  return v if MIN<=v<=MAX else 'overflow'
 if n in ('bit','back'):return args[0]^args[1]
 raise AssertionError(n)
def qualify(exe,dur,ref,python,reference_supports_project_python=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 counts=collections.Counter();rng=random.Random(79111);pins=[digest(x)for x in(exe,dur,ref,python)];edges=[MIN,MIN+1,-63,-1,0,1,7,MAX-1,MAX]+[rng.randint(MIN,MAX)for _ in range(7)];rows=[(n,t)for n in ('sum','forward','bit','back')for t in itertools.product(edges,repeat=2)]+[('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*map(str,args)],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_project_python_delta=not reference_supports_project_python,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for fmt in (2,3):
   for mut in (False,True):
    wd=root/f'p{fmt}-{mut}';wd.mkdir();project=wd/'source';project.mkdir();files=dict(FILES)
    if mut:files['ops.dur']=files['ops.dur'].replace('return a+b','return a-b')
    if fmt==2:files={'main.dur':files['lib.dur']+files['ops.dur']+files['main.dur']}
    for f,s in files.items():(project/f).write_text(s)
    (project/'dur.project').write_text(f'DURPROJECT {fmt}\nname pythonqa\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module lib.dur\nmodule ops.dur\n'if fmt==3 else ''))
    for op in ('lock','build'):call(ref,'project',op,project)
    lock=digest(project/'dur.lock');before=snap(project);wants=[oracle(n,p,mut)for n,p in rows]
    for target in ('c','rust','go'):
     args=('project','convert',project,'--to',target,'--lock-sha256',lock,'--into');old=wd/(target+'old');new=wd/(target+'new')
     assert call(ref,*args,old)==call(exe,*args,new)and {f.name:f.read_bytes()for f in old.iterdir()}=={f.name:f.read_bytes()for f in new.iterdir()}
     verify=('project','verify-morph',project,'--to',target,'--lock-sha256',lock,'--target-dir')
     assert call(ref,*verify,old)==call(exe,*verify,new);counts['prior_project_export_verify_exact']+=1
    for b in (exe,dur):
     out=wd/('python-'+b.name);args=('project','convert',project,'--to','python','--lock-sha256',lock,'--into')
     if reference_supports_project_python:
      old=wd/(out.name+'-old');prior=call(ref,*args,old)
     else:call(ref,*args,out,reject=True);assert not out.exists();counts['prior_project_python_refused']+=1
     raw=call(b,*args,out);j=json.loads(raw)
     assert raw==(out/'morph.json').read_bytes()and j['target']=='python'and j['locked']and j['built_ir_verified']and not j['executed']and not j['proof']
     assert j['ir_sha256']==digest(project/'project.durir')and j['lock_sha256']==lock and j['manifest_sha256']==digest(project/'dur.project')
     assert {x['file']for x in j['sources']}==set(files)and all(x['sha256']==digest(project/x['file'])for x in j['sources'])
     assert {x['file']for x in j['outputs']}|{'morph.json'}=={f.name for f in out.iterdir()}and all(x['sha256']==digest(out/x['file'])and x['bytes']==(out/x['file']).stat().st_size for x in j['outputs'])
     if reference_supports_project_python:assert raw==prior and {f.name:f.read_bytes()for f in out.iterdir()}=={f.name:f.read_bytes()for f in old.iterdir()};counts['prior_project_python_exact']+=1
     for f,origin in (('source.durir','project.durir'),('source.dur.lock','dur.lock'),('source.dur.project','dur.project')):assert (out/f).read_bytes()==(project/origin).read_bytes()
     assert snap(project)==before
     twin=wd/(out.name+'-twin');assert call(b,*args,twin)==raw and {f.name:f.read_bytes()for f in twin.iterdir()}=={f.name:f.read_bytes()for f in out.iterdir()};counts['deterministic_export']+=1
     verify=('project','verify-morph',project,'--to','python','--lock-sha256',lock,'--target-dir');saved=snap(out);v=json.loads(call(b,*verify,out));assert v['verified']and v['exact_membership']and not v['executed']and not v['proof']and not v['wrote_files']and snap(out)==saved;counts['exact_regeneration']+=1
     if reference_supports_project_python:assert call(ref,*verify,old)==call(b,*verify,out);counts['prior_verify_exact']+=1
     else:call(ref,*verify,out,reject=True);assert snap(out)==saved
     p=subprocess.run([python,'-E','-s','-S','-B',out/'dur_entry.py'],cwd=out,capture_output=True,timeout=30);assert not p.returncode and not p.stderr and p.stdout.strip()==str(oracle('main',(),mut)).encode();counts['native_standalone']+=1
     units=[Path(u['output']).stem for u in j['units']]
     for first in ('none',*units[:1]):
      p=subprocess.run([python,'-E','-s','-S','-B','-c',DRIVER,first],cwd=out,input=json.dumps(rows),text=True,capture_output=True,timeout=60);assert not p.returncode and not p.stderr,(p.stdout[:200],p.stderr)
      got=[json.loads(line)for line in p.stdout.splitlines()];want=['arithmetic_trap'if type(x)is str else x for x in wants];assert len(got)==len(want)and all(a.same(x,y)for x,y in zip(got,want));counts['mutant_native_python'if mut else 'original_native_python']+=len(got)
     assert snap(out)==saved
     actual=[a.value(a.vm(b,project/'project.durir',a.Case(n,p,w)))for (n,p),w in zip(rows,wants)];assert len(actual)==len(wants)and all(a.same(x,y)for x,y in zip(actual,wants));counts['mutant_vm'if mut else 'original_vm']+=len(actual)
     # Actual target modification can change code; verifier must refuse before any execution.
     for file in ('dur_runtime.py','dur_project_link.py','dur_entry.py','morph.json'):
      path=out/file;rawfile=path.read_bytes();path.write_bytes(rawfile+b'\n# tamper');dirty=snap(out);call(b,*verify,out,reject=True);assert snap(out)==dirty;path.write_bytes(rawfile);counts['modified_target_no_write_refusal']+=1
     extra=out/'unlisted.py';extra.write_text('raise RuntimeError("no execution")\n');dirty=snap(out);call(b,*verify,out,reject=True);assert snap(out)==dirty;extra.unlink();counts['extra_target_no_write_refusal']+=1
     beforeout=snap(out);call(b,*args,out,reject=True);assert snap(out)==beforeout;counts['no_clobber']+=1
     call(b,'project','verify-morph',project,'--to','python','--lock-sha256','0'*64,'--target-dir',out,reject=True);assert snap(out)==beforeout;counts['wrong_pin_no_write']+=1
     if mut:counts['expected_changes']+=3*sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants))
 assert [digest(f)for f in(exe,dur,ref,python)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],python_sha256=pins[3],python_version=subprocess.check_output([python,'--version']).decode().strip(),counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','python','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--reference-supports-project-python',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.python.resolve(),u.reference_supports_project_python,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
