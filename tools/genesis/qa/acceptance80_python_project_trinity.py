#!/usr/bin/env python3
"""Actual pinned CPython project Trinity; finite tests, no compiled artifact or proof."""
import argparse,json,os,pathlib,shutil,subprocess,tempfile
from acceptance65_project_morph import digest,invoke,typed,snapshot,make_fixture
from acceptance67_native_project_trinity import oracle,rows,vectors,call as native_call
from acceptance79_python_project import cross,symbol
P=pathlib.Path
MIN,MAX=-(1<<63),(1<<63)-1

def call(exe,root,pin,target,vec,interpreter,interpreter_pin,env=None):
 r=subprocess.run([exe,'typed','project','trinity',root,'--to','python','--lock-sha256',pin,'--target-dir',target,'--vectors',vec,'--interpreter',interpreter,'--interpreter-sha256',interpreter_pin],capture_output=True,timeout=180,env=env)
 assert r.stdout and not r.stderr,(r.returncode,r.stdout,r.stderr)
 j=json.loads(r.stdout);assert r.returncode=={'MATCHED_TESTS':0,'FAILED':1,'UNSUPPORTED':2}[j['status']],(r.returncode,j)
 assert j['profile']=='genesis-trinity-python-project-v1' and j['target']=='python' and not j['proof'] and not j['compiled_artifact'] and not j['interpreter_snapshot']
 assert 'native_artifact_sha256' not in j and 'compiler_sha256' not in j
 return r.returncode,j
def bundle(target):
 files=sorted(p for p in target.iterdir() if p.suffix=='.py')
 return digest(('DURPYPROJECT 1\n'+''.join(f'{p.name} {p.stat().st_size} {digest(p)}\n' for p in files)).encode())
def state(root):
 return (sorted(p.name for p in root.iterdir()),snapshot(root))
def val(kind,n,a,mut):
 if kind=='cross':
  if n=='main':return 42
  x,y=a;z=x+y if n in ('sum_ops','add_from_ops') else x^y
  return z if MIN<=z<=MAX else 'overflow'
 return oracle(kind,n,a,mut)
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','python','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,python,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.python,p.rustc,p.go))
 cc=P(shutil.which(p.cc)).resolve();python_pin=digest(python)
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'python_sha256':python_pin,'python_version':invoke(python,'--version').decode().strip(),'matched_cli_runs':0,'interpreted_observations':0,'vm_observations':0,'coarse_arithmetic_trap_matches':0,'bool_matches':0,'i64_matches':0,'dur_cli_observations':0,'deterministic_receipts':0,'prior_route_refusals':0,'negative_preflight_refusals':0,'forged_metadata_refusals':0,'no_interpreter_marker_preflight':0,'wrong_genuine_elf_rows':0,'interpreter_replacement_refusals':0,'scratch_mutation_refusals':0,'prior_project_exports_exact':0,'prior_project_verify_exact':0,'prior_native_project_receipts_exact':0,'prior_source_wire_exact':0,'prior_ir_exact':0,'prior_scalar_exports_exact':0,'source_mutation_changes':0,'unexpected':0,'proof':False}
 ex=P(__file__).resolve().parents[3]/'examples/genesis'
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt',ex/'import_csharp_demo.cs',ex/'import_swift_demo.swift',ex/'import_zig_demo.zig',ex/'import_cpp_demo.cpp',ex/'import_wat_demo.wat']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift','.zig':'zig','.cpp':'cpp','.wat':'wat'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f;out=d/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['prior_source_wire_exact']+=1
  for f in sorted(ex.glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert typed(c,'ir',f)==old.stdout,f;report['prior_ir_exact']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
    assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['prior_scalar_exports_exact']+=1
  for kind,mut in [('mixed',False),('mixed',True),('generic',False),('single',False),('cross',False)]:
   wd=d/(kind+str(mut));wd.mkdir();root=wd/'original';cross(root) if kind=='cross' else make_fixture(root,kind,mut)
   if kind=='mixed':
    f=root/'ops.dur';f.write_text(f.read_text()+'\nint shift_left(int a,int b){return a<<b;} int shift_right(int a,int b){return a>>b;} int negate(int a){return -a;} int unused(int a){int ignored=a+1;return 42;}\n')
   typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');source=state(root);vec=wd/'vectors.dvt'
   rs=[('main',()),('add_from_ops',(20,22)),('sum_ops',(MAX,1)),('bit_base',(MIN,MAX)),('call_back',(MIN,MAX)),('call_back',(1,2)),('add_from_ops',(MIN,0))] if kind=='cross' else rows(kind)
   vectors(vec,rs)
   if mut:report['source_mutation_changes']=sum(val(kind,n,a,False)!=val(kind,n,a,True) for n,a in rs)
   for lang in ('c','rust','go','python'):
    a=wd/(lang+'-old');z=wd/(lang+'-new');args=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into')
    assert typed(b,*args,a)==typed(c,*args,z) and state(a)==state(z);report['prior_project_exports_exact']+=1
    v=('project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir')
    assert typed(b,*v,a)==typed(c,*v,z);report['prior_project_verify_exact']+=1
    if kind=='single' and lang!='python':
     compiler={'c':cc,'rust':rustc,'go':go}[lang];small=wd/'prior.vectors';vectors(small,[('main',()),('same',(MIN,MAX)),('scale',(MAX,))])
     r1,j1=native_call(b,root,lang,pin,a,small,compiler,digest(compiler));r2,j2=native_call(c,root,lang,pin,z,small,compiler,digest(compiler));assert r1==r2==0 and j1==j2,(lang,j1,j2);report['prior_native_project_receipts_exact']+=1
   target=wd/'python-new';original=state(target)
   prior=subprocess.run([b,'typed','project','trinity',root,'--to','python','--lock-sha256',pin,'--target-dir',target,'--vectors',vec,'--interpreter',python,'--interpreter-sha256',python_pin],capture_output=True);assert prior.returncode and not prior.stdout;report['prior_route_refusals']+=1
   rc,j=call(c,root,pin,target,vec,python,python_pin);assert rc==0,j;assert j['interpreter_invoked'] and j['interpreter_pin_rechecked'] and j['reason'] is None
   assert j['lock_sha256']==pin and j['ir_sha256']==digest(root/'project.durir') and j['morph_manifest_sha256']==digest(target/'morph.json') and j['vectors_sha256']==digest(vec) and j['interpreter_sha256']==python_pin and j['python_source_bundle_sha256']==bundle(target) and len(j['driver_sha256'])==64
   assert j['vector_count']==len(rs)==j['matched']==len(j['observations']);assert 'coarse trap-class' in j['interpreted_trap_contract']
   for i,((n,a),r) in enumerate(zip(rs,j['observations'])):
    v=val(kind,n,a,mut);vm=['trap',v] if type(v) is str else (['bool',v] if type(v) is bool else ['i64',str(v)]);interpreted=['trap','arithmetic_trap'] if type(v) is str else vm
    assert r=={'index':i,'function':n,'args':[['bool',x] if type(x) is bool else ['i64',str(x)] for x in a],'vm':vm,'interpreted':interpreted,'matched':True},(r,vm,interpreted)
    report['coarse_arithmetic_trap_matches' if type(v) is str else ('bool_matches' if type(v) is bool else 'i64_matches')]+=1
   report['matched_cli_runs']+=1;report['interpreted_observations']+=len(rs);report['vm_observations']+=len(rs);assert state(root)==source and state(target)==original
   if kind=='mixed' and not mut:
    rc,other=call(dur,root,pin,target,vec,python,python_pin);assert rc==0 and other==j;report['dur_cli_observations']+=len(rs);report['deterministic_receipts']+=1
   assert state(root)==source and state(target)==original
 assert report['source_mutation_changes']>0 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(dur)==report['dur_cli_sha256'] and digest(python)==python_pin;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
