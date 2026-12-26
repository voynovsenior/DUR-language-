#!/usr/bin/env python3
"""Independent hand-specified finite offline graph cases, normal syntax/pin refusals, no linking/proof."""
import argparse,collections,hashlib,json,subprocess,tempfile
from pathlib import Path
from acceptance77_dpm_resolve_independent import H,digest,snapshot,catalog
from acceptance53_js_independent import exact_capability_append
def graph(cat,rows,edges):
 return ('DURGRAPH 1\ncatalog '+cat+'\n'+''.join('node '+p+'\n'+''.join('require '+n+' '+s+'\n'for n,s in sorted(edges.get(p,())))for p in sorted(row[2]for row in rows))).encode()
def qualify(exe,dur,ref,reference_supports_graph=False,allow_project_source_import_c_delta=False,allow_project_python_delta=False,allow_project_dependency_graph_lock_delta=False,allow_project_python_trinity_delta=False,allow_package_metadata_delta=False,allow_python_project_source_import_delta=False,allow_registry_metadata_delta=False,allow_project_javascript_delta=False,allow_project_typescript_delta=False,allow_typescript_project_source_import_delta=False,allow_multi_static_traits_delta=False,allow_javascript_project_source_import_delta=False,allow_static_trait_defaults_delta=False,allow_generic_static_trait_delta=False,allow_project_cpp_delta=False,allow_project_cpp_trinity_delta=False,allow_generic_receiver_chains_delta=False,allow_cpp_project_source_import_delta=False,allow_nonterminal_branch_loans_delta=False,allow_project_kotlin_delta=False,allow_shadowed_scalar_loans_delta=False):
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
  expected_cap,_=exact_capability_append(call(ref,'capabilities'),None,allow_project_source_import_c_delta=allow_project_source_import_c_delta,allow_project_dependency_graph_resolution_delta=not reference_supports_graph,allow_project_python_delta=allow_project_python_delta,allow_project_dependency_graph_lock_delta=allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=allow_project_python_trinity_delta,allow_package_metadata_delta=allow_package_metadata_delta,allow_python_project_source_import_delta=allow_python_project_source_import_delta,allow_registry_metadata_delta=allow_registry_metadata_delta,allow_project_javascript_delta=allow_project_javascript_delta,allow_project_typescript_delta=allow_project_typescript_delta,allow_typescript_project_source_import_delta=allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=allow_static_trait_defaults_delta,allow_generic_static_trait_delta=allow_generic_static_trait_delta,allow_project_cpp_delta=allow_project_cpp_delta,allow_project_cpp_trinity_delta=allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=allow_shadowed_scalar_loans_delta)
  assert call(exe,'capabilities')==call(dur,'capabilities')==expected_cap
  def make(folder,name,ver,fmt=2):
   folder.mkdir();(folder/'dur.project').write_text(f'DURPROJECT {fmt}\nname {name}\nversion {ver}\nprofile typed\nentry main.dur\n'+('module util.dur\n'if fmt==3 else ''))
   (folder/'main.dur').write_text('int main(){return 42;}'if fmt==2 else 'int main(){return util(20);}')
   if fmt==3:(folder/'util.dur').write_text('int util(int x){return x+22;}')
   call(ref,'project','lock',folder);call(ref,'project','build',folder);return digest(folder/'dur.lock')
  for name,versions in [('alpha',['1.0.0','2.0.0']),('beta',['1.2.9','1.2.10','2.0.0']),('gamma',['1.0.0','2.0.0']),('delta',['1.0.0']),('epsilon',['1.0.0'])]:
   for ver in versions:
    folder=root/(name+'-'+ver);lp=make(folder,name,ver);call(ref,'project','pack',folder,'--lock-sha256',lp,'--budget','100');f=folder/'project.durpkg';pin=digest(f);call(ref,'registry','publish',reg,f,'--sha256',pin,'--budget','100');assert (reg/(pin+'.durpkg')).read_bytes()==f.read_bytes();rows.append((name,ver,pin));c['actual_pinned_registry_publish']+=1
  data=catalog(rows);catpin=H(data);finder={(n,v):p for n,v,p in rows};manifest=root/'graph.drg'
  for b in (exe,dur,ref):assert call(b,'registry','catalog',reg,'--budget','100')==data;c['canonical_catalog_exact']+=1
  def e(n,v,*requirements):return finder[n,v],list(requirements)
  def expected(lock,gpin,roots,chosen,order,edges):
   selected=[(n,v,finder[n,v])for n,v in sorted(chosen.items())]
   result=['DURGRAPHLOCK 1',f'project-lock {lock}',f'catalog {catpin}',f'graph {gpin}']
   result += ['root '+n+' '+s for n,s in sorted(roots)]
   result += ['package '+' '.join(row)for row in selected]
   result += ['edge '+owner+' '+n+' '+s for owner,_,p in selected for n,s in sorted(edges.get(p,()))]
   assert set(order)==set(chosen)
   result += ['order '+n for n in order]
   return ('\n'.join(result)+'\n').encode()
  for fmt in (2,3):
   project=root/f'app{fmt}';lock=make(project,'app','0.1.0',fmt)
   def args(roots,gpin,cp=catpin,lp=lock,gfile=manifest):
    return ('project','deps-resolve-graph',project,'--lock-sha256',lp,'--registry',reg,'--catalog-sha256',cp,'--graph',gfile,'--graph-sha256',gpin,'--budget','100',*[x for n,s in roots for x in ('--require',n,s)])
   def positive(edges,roots,chosen,order):
    manifest.write_bytes(graph(catpin,rows,edges));gpin=digest(manifest);want=expected(lock,gpin,roots,chosen,order,edges);before=snapshot(root)
    if reference_supports_graph:assert call(ref,*args(roots,gpin))==want;c['prior_graph_exact']+=1
    else:call(ref,*args(roots,gpin),reject=True);c['prior_graph_refused']+=1
    assert snapshot(root)==before
    for b in (exe,dur):
     for rr in (roots,list(reversed(roots))):assert call(b,*args(rr,gpin))==want and snapshot(root)==before;c['native_canonical_graph_plan_exact']+=1
   # Known result forced by second root constraint after highest alpha choice.
   edges=dict([e('alpha','2.0.0',('beta','=2.0.0')),e('alpha','1.0.0',('beta','=1.2.9')),e('delta','1.0.0',('beta','=1.2.9'))])
   positive(edges,[('alpha','>=1.0.0,<3.0.0'),('delta','=1.0.0')],{'alpha':'1.0.0','beta':'1.2.9','delta':'1.0.0'},['beta','alpha','delta']);c['forced_backtracking']+=1
   # Diamond with intersection and numeric patch sorting.
   edges=dict([e('alpha','2.0.0',('beta','>=1.2.9,<3.0.0'),('gamma','=2.0.0')),e('gamma','2.0.0',('beta','>=1.2.9,<2.0.0'))])
   positive(edges,[('alpha','=2.0.0')],{'alpha':'2.0.0','beta':'1.2.10','gamma':'2.0.0'},['beta','gamma','alpha']);c['diamond_numeric_intersection']+=1
   # Highest alpha version creates a cycle, lower version valid and leaf selected.
   edges=dict([e('alpha','2.0.0',('beta','=2.0.0')),e('beta','2.0.0',('alpha','>=1.0.0,<3.0.0'))])
   positive(edges,[('alpha','>=1.0.0,<3.0.0')],{'alpha':'1.0.0'},['alpha']);c['cycle_choice_fallback']+=1
   positive(edges,[],{},[]);positive({},[('epsilon','=1.0.0'),('delta','=1.0.0')],{'delta':'1.0.0','epsilon':'1.0.0'},['delta','epsilon'])
   # Ordinary cyclic, absent and incompatible declared requirements; no writes.
   def negative(edges,roots,why=None,**kw):
    manifest.write_bytes(graph(catpin,rows,edges));gpin=digest(manifest);before=snapshot(root)
    for b in(exe,dur):call(b,*args(roots,kw.get('gpin',gpin),cp=kw.get('cp',catpin),lp=kw.get('lp',lock),gfile=kw.get('gfile',manifest)),reject=True,reason=why);assert snapshot(root)==before;c['ordinary_no_write_refusal']+=1
   cyc=dict([e('alpha','2.0.0',('beta','=2.0.0')),e('beta','2.0.0',('alpha','=2.0.0'))])
   negative(cyc,[('alpha','=2.0.0')],b'no acyclic solution')
   negative(dict([e('alpha','2.0.0',('missing','=1.0.0'))]),[('alpha','=2.0.0')],b'no acyclic solution')
   negative(dict([e('alpha','2.0.0',('beta','=2.0.0')),e('delta','1.0.0',('beta','=1.2.9'))]),[('alpha','=2.0.0'),('delta','=1.0.0')],b'no acyclic solution')
   for req in [[('alpha','=9.0.0')],[('alpha','^1.0.0')],[('alpha','=1.0.0'),('alpha','=2.0.0')]]:negative({},req)
   roots=[('alpha','=1.0.0')]
   for kw in [dict(gpin='0'*64),dict(cp='0'*64),dict(lp='0'*64),dict(gfile=root/'missing.drg')]:negative({},roots,**kw)
   good=graph(catpin,rows,{})
   for bad in (good[:-1],good.replace(b'DURGRAPH 1',b'DURGRAPH 2'),good+b'\n'):
    manifest.write_bytes(bad);before=snapshot(root)
    for b in (exe,dur):call(b,*args(roots,digest(manifest)),reject=True);assert snapshot(root)==before;c['ordinary_manifest_syntax_no_write']+=1
 assert [digest(f)for f in(exe,dur,ref)]==pins
 return dict(candidate_sha256=pins[0],dur_sha256=pins[1],reference_sha256=pins[2],counts=dict(c),proof=False,unexpected=0)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('dur','genesis','reference','report'):p.add_argument('--'+n,type=Path,required=True)
 p.add_argument('--reference-supports-graph',action='store_true');p.add_argument('--allow-project-source-import-c-delta',action='store_true');p.add_argument('--allow-project-python-delta',action='store_true');p.add_argument('--allow-project-dependency-graph-lock-delta',action='store_true');p.add_argument("--allow-project-python-trinity-delta",action="store_true");p.add_argument("--allow-package-metadata-delta",action="store_true");p.add_argument("--allow-python-project-source-import-delta",action="store_true");p.add_argument("--allow-registry-metadata-delta",action="store_true");p.add_argument("--allow-project-javascript-delta",action="store_true");p.add_argument("--allow-project-typescript-delta",action="store_true");p.add_argument("--allow-typescript-project-source-import-delta",action="store_true");p.add_argument("--allow-multi-static-traits-delta",action="store_true");p.add_argument("--allow-javascript-project-source-import-delta",action="store_true");p.add_argument("--allow-static-trait-defaults-delta",action="store_true");p.add_argument("--allow-generic-static-trait-delta",action="store_true");p.add_argument("--allow-project-cpp-delta",action="store_true");p.add_argument("--allow-project-cpp-trinity-delta",action="store_true");p.add_argument("--allow-generic-receiver-chains-delta",action="store_true");p.add_argument("--allow-cpp-project-source-import-delta",action="store_true");p.add_argument("--allow-nonterminal-branch-loans-delta",action="store_true");p.add_argument("--allow-project-kotlin-delta",action="store_true");p.add_argument("--allow-shadowed-scalar-loans-delta",action="store_true");u=p.parse_args();u.report.write_text(json.dumps(qualify(u.genesis.resolve(),u.dur.resolve(),u.reference.resolve(),u.reference_supports_graph,u.allow_project_source_import_c_delta,u.allow_project_python_delta,u.allow_project_dependency_graph_lock_delta,allow_project_python_trinity_delta=u.allow_project_python_trinity_delta,allow_package_metadata_delta=u.allow_package_metadata_delta,allow_python_project_source_import_delta=u.allow_python_project_source_import_delta,allow_registry_metadata_delta=u.allow_registry_metadata_delta,allow_project_javascript_delta=u.allow_project_javascript_delta,allow_project_typescript_delta=u.allow_project_typescript_delta,allow_typescript_project_source_import_delta=u.allow_typescript_project_source_import_delta,allow_multi_static_traits_delta=u.allow_multi_static_traits_delta,allow_javascript_project_source_import_delta=u.allow_javascript_project_source_import_delta,allow_static_trait_defaults_delta=u.allow_static_trait_defaults_delta,allow_generic_static_trait_delta=u.allow_generic_static_trait_delta,allow_project_cpp_delta=u.allow_project_cpp_delta,allow_project_cpp_trinity_delta=u.allow_project_cpp_trinity_delta,allow_generic_receiver_chains_delta=u.allow_generic_receiver_chains_delta,allow_cpp_project_source_import_delta=u.allow_cpp_project_source_import_delta,allow_nonterminal_branch_loans_delta=u.allow_nonterminal_branch_loans_delta,allow_project_kotlin_delta=u.allow_project_kotlin_delta,allow_shadowed_scalar_loans_delta=u.allow_shadowed_scalar_loans_delta),indent=2)+'\n')
