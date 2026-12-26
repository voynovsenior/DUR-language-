#!/usr/bin/env python3
"""Independent ordinary graph-lock lifecycle, canonical prior plans and static no-write refusals."""
import argparse,collections,hashlib,json,subprocess,tempfile
from pathlib import Path
from acceptance77_dpm_resolve_independent import H,digest,snapshot,catalog
from acceptance78_dpm_graph_independent import graph
from acceptance53_js_independent import exact_capability_append
def qualify(exe,dur,ref,reference_supports_graph_lock=False,allow_project_python_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
 pins=[digest(f)for f in(exe,dur,ref)];c=collections.Counter()
 with tempfile.TemporaryDirectory()as td:
  root=Path(td);reg=root/'registry';reg.mkdir();rows=[]
  def call(b,*args,reject=False,reason=None):
   p=subprocess.run([b,'typed',*map(str,args)],cwd=root,capture_output=True,timeout=60)
   if reject:
    assert p.returncode and not p.stdout and p.stderr,(args,p.returncode,p.stdout,p.stderr)
    if reason:assert reason in p.stderr,(reason,p.stderr)
   else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
   return p.stdout
  expected_cap,_=exact_capability_append(call(ref,'capabilities'),None,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=not reference_supports_graph_lock,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected_cap
  def make(folder,name,ver,fmt=2):
   folder.mkdir();(folder/'dur.project').write_text(f'DURPROJECT {fmt}\nname {name}\nversion {ver}\nprofile typed\nentry main.dur\n'+('module util.dur\n'if fmt==3 else ''))
   (folder/'main.dur').write_text('int main(){return 42;}'if fmt==2 else 'int main(){return util(20);}')
   if fmt==3:(folder/'util.dur').write_text('int util(int x){return x+22;}')
   call(ref,'project','lock',folder);call(ref,'project','build',folder);return digest(folder/'dur.lock')
  for name,versions in [('base',['1.0.0','2.0.0']),('feature',['1.0.0','2.0.0']),('shared',['1.2.9','1.2.10'])]:
   for ver in versions:
    folder=root/(name+'-'+ver);lp=make(folder,name,ver);call(ref,'project','pack',folder,'--lock-sha256',lp,'--budget','100');f=folder/'project.durpkg';pin=digest(f);call(ref,'registry','publish',reg,f,'--sha256',pin,'--budget','100');assert (reg/(pin+'.durpkg')).read_bytes()==f.read_bytes();rows.append((name,ver,pin));c['actual_pinned_registry_publish']+=1
  data=catalog(rows);catpin=H(data);finder={(n,v):p for n,v,p in rows};manifest=root/'graph.drg'
  edges={finder['base','2.0.0']:[('shared','=1.2.10')],finder['base','1.0.0']:[('shared','=1.2.9')],finder['feature','1.0.0']:[('shared','=1.2.9')]}
  manifest.write_bytes(graph(catpin,rows,edges));gpin=digest(manifest)
  for fmt in (2,3):
   project=root/f'app{fmt}';lock=make(project,'app','0.1.0',fmt);target=project/'dur.graphlock';active=project/'dur.deps';staged=project/'dur.deps.next'
   active.write_text(f'DURDEPS 1\nproject-lock {lock}\n');staged.write_text(f'DURDEPS 1\nproject-lock {lock}\npackage base 1.0.0 {finder["base","1.0.0"]}\n')
   def common(op,lp=lock,cp=catpin,gp=gpin,gfile=manifest):
    return ('project',op,project,'--lock-sha256',lp,'--registry',reg,'--catalog-sha256',cp,'--graph',gfile,'--graph-sha256',gp)
   def lock_args(roots,**kw):return (*common('deps-graph-lock',**kw),'--budget','100',*[x for n,s in roots for x in ('--require',n,s)])
   def verify_args(pin,**kw):return (*common('deps-verify-graph-lock',**kw),'--graph-lock-sha256',pin,'--budget','100')
   def prior_plan(roots):return call(ref,*common('deps-resolve-graph'),'--budget','100',*[x for n,s in roots for x in ('--require',n,s)])
   def expected(roots,selected,order):
    lines=['DURGRAPHLOCK 1',f'project-lock {lock}',f'catalog {catpin}',f'graph {gpin}']
    lines+=['root '+n+' '+s for n,s in sorted(roots)]
    lines+=['package '+n+' '+v+' '+finder[n,v]for n,v in sorted(selected.items())]
    lines+=['edge '+n+' '+t+' '+s for n,v in sorted(selected.items())for t,s in sorted(edges.get(finder[n,v],()))]
    lines+=['order '+n for n in order]
    return ('\n'.join(lines)+'\n').encode()
   def receipt(raw,action):
    lines=raw.splitlines();count=lambda prefix:sum(line.startswith(prefix)for line in lines)
    return dict(profile='genesis-typed-external-graph-lock-v1',action=action,project_lock_sha256=lock,catalog_sha256=catpin,graph_sha256=gpin,graph_lock_sha256=H(raw),root_count=count(b'root '),package_count=count(b'package '),edge_count=count(b'edge '),file='dur.graphlock',canonical_plan_verified=True,active_dependencies_changed=False,package_native_dependencies=False,linked=False,signature_verified=False,executed=False,wrote_files=action=='locked')
   def refusal(a,reason=None):
    before=snapshot(root)
    for b in (exe,dur):call(b,*a,reject=True,reason=reason);assert snapshot(root)==before;c['ordinary_no_write_refusal']+=1
   for roots,selected,order in [
    ([('base','>=1.0.0,<3.0.0'),('feature','=1.0.0')],{'base':'1.0.0','feature':'1.0.0','shared':'1.2.9'},['shared','base','feature']),
    ([('base','=2.0.0')],{'base':'2.0.0','shared':'1.2.10'},['shared','base']),
    ([],{},[])]:
    want=expected(roots,selected,order);before=snapshot(root);assert prior_plan(roots)==want and snapshot(root)==before;c['prior_canonical_plan_exact']+=1
    if not reference_supports_graph_lock:call(ref,*lock_args(roots),reject=True);assert snapshot(root)==before;c['prior_lock_feature_refused']+=1
    for b in (exe,dur):
     before=snapshot(root);raw=call(b,*lock_args(list(reversed(roots))if b==dur else roots));assert json.loads(raw)==receipt(want,'locked');after=snapshot(root);key=str(target.relative_to(root));assert set(after)-set(before)=={key} and all(after[k]==before[k]for k in before if k!=str(project.relative_to(root)));assert target.read_bytes()==want;c['new_lock_only_exact']+=1
     for verifier in (exe,dur):
      before=snapshot(root);r=call(verifier,*verify_args(H(want)));assert json.loads(r)==receipt(want,'verified')and snapshot(root)==before;c['verified_exact_read_only']+=1
     refusal(lock_args(roots),b'already exists')
     refusal(verify_args('0'*64))
     target.unlink()
   # Ordinary absent input, bad requirement syntax, no matching version, wrong project/catalog/graph pins.
   refusal(verify_args('0'*64))
   for req in [[('base','=9.0.0')],[('base','^1.0.0')],[('base','=1.0.0'),('base','=2.0.0')]]:refusal(lock_args(req))
   for kw in [dict(lp='0'*64),dict(cp='0'*64),dict(gp='0'*64),dict(gfile=root/'missing.drg')]:refusal(lock_args([('base','=1.0.0')],**kw))
   target.write_text('already present ordinary file\n');refusal(lock_args([]),b'already exists');target.unlink()
   target.mkdir();refusal(lock_args([]),b'already exists');target.rmdir()
   assert active.read_text()==f'DURDEPS 1\nproject-lock {lock}\n' and staged.read_text()==f'DURDEPS 1\nproject-lock {lock}\npackage base 1.0.0 {finder["base","1.0.0"]}\n';c['active_staged_unchanged']+=1
 assert [digest(f)for f in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(c),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--reference-supports-graph-lock',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.reference_supports_graph_lock,u.allow_project_python_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
