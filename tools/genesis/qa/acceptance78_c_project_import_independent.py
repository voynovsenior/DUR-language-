#!/usr/bin/env python3
"""Independent pinned C11 multi-unit library import, actual separate objects and linked UBSan harness."""
import argparse,collections,hashlib,itertools,json,random,subprocess,tempfile
from pathlib import Path
import acceptance32 as a
from acceptance46_registry import snap
from acceptance53_js_independent import exact_capability_append
MIN=-(1<<63);MAX=(1<<63)-1
HEADER='#include <stdbool.h>\n#include <stdint.h>\nint64_t dp_bits(int64_t, int64_t);\nint64_t dp_entry(void);\nint64_t dp_flow(int64_t, bool);\nbool dp_positive(int64_t);\n'
INC='#include "durproject.h"\n'
SOURCES={'alpha.c':INC+'int64_t dp_bits(int64_t a,int64_t b){return a ^ b;}\nbool dp_positive(int64_t a){return a > INT64_C(0);}\n','beta.c':INC+'int64_t dp_flow(int64_t a,bool b){if(b){return dp_bits(a,INT64_C(3));}else{return a | INT64_C(7);}}\n','lib.c':INC+'int64_t dp_entry(void){return dp_flow(INT64_C(41),true);}\n','durproject.h':HEADER}
def digest(f):
 with f.open('rb')as raw:return hashlib.file_digest(raw,'sha256').hexdigest()
def manifest(root,order=('alpha.c','beta.c'),entry='lib.c',library='durproject'):
 return ('CSOURCEPROJECT 1\nname importqa\nversion 0.1.0\nlibrary '+library+'\nheader durproject.h '+digest(root/'durproject.h')+'\nentry '+entry+' '+digest(root/entry)+'\n'+''.join('module '+n+' '+digest(root/n)+'\n'for n in order)).encode()
def oracle(n,v,mut):
 if n=='dp_bits':return v[0]|v[1] if mut else v[0]^v[1]
 if n=='dp_flow':return oracle('dp_bits',(v[0],3),mut)if v[1]else v[0]|7
 if n=='dp_positive':return v[0]>0
 if n=='main':return 43 if mut else 42
 raise AssertionError(n)
def qualify(exe,dur,ref,cc,reference_supports_project_source_import_c=False,allow_project_dependency_graph_resolution_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 counts=collections.Counter();rng=random.Random(78181);pins=[digest(x)for x in(exe,dur,ref,cc)];edges=[MIN,MIN+1,-9007199254740993,-64,-3,-2,-1,0,1,2,3,7,63,64,9007199254740993,MAX-1,MAX]+[rng.randint(MIN,MAX)for _ in range(32)];rows=[('dp_bits',(x,y))for x in edges for y in (MIN,-3,41,MAX)]+[('dp_positive',(x,))for x in edges]+[('dp_flow',(x,b))for x,b in itertools.product(edges,(False,True))]+[('main',())]
 with tempfile.TemporaryDirectory()as td:
  root=Path(td)
  def call(b,*args,reject=False):
   p=subprocess.run([b,'typed',*map(str,args)],cwd=root,capture_output=True,timeout=60)
   if reject:assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected,_=exact_capability_append(call(ref,'capabilities'),None,allow_project_source_import_c_delta=not reference_supports_project_source_import_c,allow_project_dependency_graph_resolution_delta=allow_project_dependency_graph_resolution_delta,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected
  for mut in (False,True):
   src=root/('source'+str(mut));src.mkdir();inputs=dict(SOURCES)
   if mut:inputs['alpha.c']=inputs['alpha.c'].replace('a ^ b','a | b')
   for name,text in inputs.items():(src/name).write_text(text)
   mf=src/'c.import';mf.write_bytes(manifest(src));pin=digest(mf);frozen=snap(src);wants=[oracle(n,p,mut)for n,p in rows];changed=sum(oracle(n,p,False)!=w for(n,p),w in zip(rows,wants));assert bool(changed)==mut
   for b in (exe,dur):
    out=root/('output'+str(mut)+b.name);args=['project','import-source',src,'--from','c','--manifest-sha256',pin,'--into',out]
    if reference_supports_project_source_import_c:
     prior_dir=root/(out.name+'-old');prior_report=call(ref,*args[:-1],prior_dir);assert snap(src)==frozen
    else:call(ref,*args,reject=True);assert not out.exists()and snap(src)==frozen;counts['prior_project_import_refused']+=1
    r=call(b,*args);d=json.loads(r)
    if reference_supports_project_source_import_c:assert r==prior_report and {f.name:f.read_bytes()for f in out.iterdir()}=={f.name:f.read_bytes()for f in prior_dir.iterdir()};counts['prior_project_source_import_c_exact']+=1
    assert d['profile']=='genesis-typed-c-project-source-import-v1'and d['project']=='importqa'and d['version']=='0.1.0'and d['source_language']=='c'and d['library']=='durproject'and d['source_header']=='durproject.h'and d['source_header_sha256']==digest(src/'durproject.h')and d['manifest_format']==3 and d['source_manifest_sha256']==pin and d['exact_source_membership']is True and d['source_only']is True and d['locked']is True and d['executed']is False and d['proof']is False
    assert set(f.name for f in out.iterdir())=={'lib.dur','alpha.dur','beta.dur','dur.project','dur.lock','project.durir'}
    assert d['dur_manifest_sha256']==digest(out/'dur.project')and d['dur_lock_sha256']==digest(out/'dur.lock')and d['dur_ir_sha256']==digest(out/'project.durir')
    assert (out/'dur.project').read_bytes()==b'DURPROJECT 3\nname importqa\nversion 0.1.0\nprofile typed\nentry lib.dur\nmodule alpha.dur\nmodule beta.dur\n'
    expected_rows=[{'source':n,'source_sha256':digest(src/n),'output':n[:-2]+'.dur','output_sha256':digest(out/(n[:-2]+'.dur'))}for n in ('lib.c','alpha.c','beta.c')];assert d['source_units']==expected_rows;counts['source_pin_and_mapping_exact']+=3;counts['header_pin_exact']+=1
    assert snap(src)==frozen;before=snap(out);verifyargs=['project','verify',out,'--lock-sha256',d['dur_lock_sha256'],'--budget','100'];assert call(b,*verifyargs)==call(ref,*verifyargs)and snap(out)==before;counts['locked_project_verified']+=1
    twin=root/(out.name+'-twin');assert call(b,*args[:-1],twin)==r and {f.name:f.read_bytes()for f in twin.iterdir()}=={f.name:f.read_bytes()for f in out.iterdir()};counts['deterministic_exact']+=1
    before=snap(root);call(b,*args,reject=True);assert snap(root)==before;counts['no_clobber']+=1
    values=[a.value(a.vm(b,out/'project.durir',a.Case(n,p,w)))for (n,p),w in zip(rows,wants)]
    assert len(values)==len(wants)and all(a.same(x,y)for x,y in zip(values,wants));counts['mutant_vm'if mut else 'original_vm']+=len(values)
    if mut:counts['expected_changes']+=changed
   native=root/('native'+str(mut));native.mkdir()
   for name,text in inputs.items():(native/name).write_text(text)
   driver=native/'driver.c'
   def atom(v):return str(v).lower()if type(v)is bool else 'INT64_MIN'if v==MIN else 'INT64_C('+str(v)+')'
   body='#include "durproject.h"\n#include <inttypes.h>\n#include <stdio.h>\nint main(void){\n'
   for n,p in rows:
    expr=('dp_entry'if n=='main'else n)+'('+','.join(map(atom,p))+')'
    body+=('puts('+expr+'?"true":"false");\n')if n=='dp_positive'else ('printf("%" PRId64 "\\n",'+expr+');\n')
   driver.write_text(body+'return 0;}\n')
   for opt in ('-O0','-O2'):
    objects=[];flags=[cc,'-std=c11','-pedantic-errors','-Werror=implicit-function-declaration','-fno-sanitize-recover=all','-fsanitize=undefined',opt]
    for name in ('alpha','beta','lib','driver'):
     obj=native/(name+'.o');p=subprocess.run([*flags,'-c',native/(name+'.c'),'-o',obj],capture_output=True,timeout=60);assert not p.returncode,(p.stdout,p.stderr);objects.append(obj)
    binary=native/'driver';p=subprocess.run([*flags,*objects,'-o',binary],capture_output=True,timeout=60);assert not p.returncode,(p.stdout,p.stderr);raw=subprocess.check_output([binary],text=True,timeout=30).splitlines();obs=[v=='true'if v in ('true','false')else int(v)for v in raw];assert len(obs)==len(wants)and all(a.same(x,y)for x,y in zip(obs,wants));counts['mutant_native_original_c'if mut else 'original_native_original_c']+=len(obs);counts['actual_objects_and_driver_build']+=1
    if mut:counts['expected_changes']+=changed
  src=root/'ordinary-invalid';src.mkdir()
  def reset():
   for f in src.iterdir():
    if f.is_dir()and not f.is_symlink():f.rmdir()
    else:f.unlink()
   for n,text in SOURCES.items():(src/n).write_text(text)
   (src/'c.import').write_bytes(manifest(src))
  reset();mf=src/'c.import';out=root/'refused';base_pin=digest(mf)
  def refuse(label,pin=None,dest=None,source=None):
   args=['project','import-source',source or src,'--from','c','--manifest-sha256',pin or digest(mf),'--into',dest or out];before=snap(root)
   for b in (exe,dur):call(b,*args,reject=True);assert snap(root)==before;counts[label]+=1
  refuse('wrong_manifest_pin_no_write','0'*64);refuse('uppercase_pin_no_write',base_pin.upper());refuse('inside_source_output_no_write',dest=src/'nested')
  out.mkdir();(out/'marker').write_text('retain');refuse('existing_target_no_write');(out/'marker').unlink();out.rmdir()
  (src/'alpha.c').write_text(SOURCES['alpha.c'].replace('a ^ b','a | b'));refuse('same_size_old_source_hash_no_write',base_pin);reset()
  (src/'durproject.h').write_text(HEADER.replace('dp_bits','dp_bitz'));refuse('same_size_old_header_hash_no_write',base_pin);reset()
  for extra in ('Makefile','CMakeLists.txt','extra.c','extra.h'):
   (src/extra).write_text('extra');refuse('extra_source_member_no_write');reset()
  (src/'beta.c').unlink();refuse('missing_source_member_no_write');reset()
  for name in ('alpha.c','durproject.h','c.import'):
   backing=root/(name+'-copy');backing.write_bytes((src/name).read_bytes());(src/name).unlink();(src/name).symlink_to(backing);refuse('symlink_member_no_write',base_pin);reset()
  alias=root/'sourcealias';alias.symlink_to(src,target_is_directory=True);refuse('symlink_source_root_no_write',source=alias);alias.unlink()
  for order in (('beta.c','alpha.c'),('alpha.c','alpha.c')):
   mf.write_bytes(manifest(src,order=order));refuse('noncanonical_manifest_no_write');reset()
  mf.write_bytes(manifest(src,library='other'));refuse('wrong_library_manifest_no_write');reset()
  for text in (HEADER.replace('int64_t dp_bits(int64_t, int64_t);','bool dp_bits(int64_t, int64_t);'),HEADER.replace('int64_t dp_bits(int64_t, int64_t);\nint64_t dp_entry(void);','int64_t dp_entry(void);\nint64_t dp_bits(int64_t, int64_t);'),HEADER+'#define SURPRISE 42\n',HEADER+'int64_t dp_extra(void);\n',HEADER.replace('int64_t dp_entry(void);','int64_t dp_entry();')):
   (src/'durproject.h').write_text(text);mf.write_bytes(manifest(src));refuse('repinned_noncanonical_header_no_write');reset()
  for text in (SOURCES['alpha.c'].replace(INC,'#include <stdint.h>\n'),SOURCES['alpha.c'].replace('return a ^ b','return a + b'),SOURCES['alpha.c'].replace('return a ^ b','return dp_flow(a,true)'),SOURCES['alpha.c'].replace('dp_bits','bits'),SOURCES['alpha.c']+'int64_t dp_entry(void){return INT64_C(1);}',SOURCES['alpha.c']+'#define X 42\n'):
   (src/'alpha.c').write_text(text);mf.write_bytes(manifest(src));refuse('repinned_unsupported_source_no_write');reset()
 assert [digest(x)for x in(exe,dur,ref,cc)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],cc_sha256=pins[3],counts=dict(counts),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','cc','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--reference-supports-project-source-import-c',action='store_true');p.add_argument('--allow-project-dependency-graph-resolution-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.cc.resolve(),u.reference_supports_project_source_import_c,u.allow_project_dependency_graph_resolution_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
