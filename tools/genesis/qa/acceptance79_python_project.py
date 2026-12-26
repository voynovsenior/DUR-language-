#!/usr/bin/env python3
"""Real Python project export/regeneration, finite native execution, not proof."""
import argparse,itertools,json,os,pathlib,subprocess,tempfile
from acceptance65_project_morph import digest,invoke,typed,refusal,snapshot,make_fixture,vectors,tr,MIN,MAX
P=pathlib.Path
FLAGS=['-E','-s','-S','-B']
DRIVER=r"""
import json,sys,importlib
first=sys.argv[1]
if first!='none':importlib.import_module(first)
import dur_project_link as d
from dur_runtime import DurTrap
for row in json.load(sys.stdin):
 try:
  result=getattr(d,row['symbol'])(*row['args'])
  assert type(result) in (bool,int)
  print(json.dumps(['bool',result] if type(result) is bool else ['i64',str(result)]))
 except DurTrap:
  print(json.dumps(['trap','arithmetic_trap']))
"""
def symbol(n):return 'dur_fn_'+''.join(ch if ch.isascii() and ch.isalnum() else '_'+format(ord(ch),'02x') for ch in n)
def native(python,root,rows,first='none'):
 data=json.dumps([{'symbol':symbol(r.name),'args':list(r.args)} for r in rows])
 out=subprocess.run([python,*FLAGS,'-c',DRIVER,first],cwd=root,input=data,text=True,capture_output=True,timeout=120)
 assert out.returncode==0 and not out.stderr,(out.returncode,out.stderr,out.stdout[:400])
 vals=[json.loads(line) for line in out.stdout.splitlines()]
 return [x if k=='bool' else int(x) if k=='i64' else x for k,x in vals]
def cross(root):
 root.mkdir();files={'main.dur':'int main(){return add_from_ops(20,22);}', 'lib.dur':'int add_from_ops(int a,int b){return sum_ops(a,b);} int bit_base(int a,int b){return a^b;}', 'ops.dur':'int sum_ops(int a,int b){return a+b;} int call_back(int a,int b){return bit_base(a,b);}'}
 for n,s in files.items():(root/n).write_text(s+'\n')
 (root/'dur.project').write_text('DURPROJECT 3\nname cross-python\nversion 1.2.3\nprofile typed\nentry main.dur\nmodule lib.dur\nmodule ops.dur\n')
 return {'main.dur':{'main'},'lib.dur':{'add_from_ops','bit_base'},'ops.dur':{'sum_ops','call_back'}}
def cross_vectors():
 edge=[MIN,MIN+1,-1,0,1,42,MAX];rows=[]
 for n in ('add_from_ops','sum_ops','bit_base','call_back'):
  for a,b in itertools.product(edge,repeat=2):
   v=a+b if n in ('add_from_ops','sum_ops') else a^b
   rows.append(tr.Case(n,(a,b),v if MIN<=v<=MAX else 'overflow'))
 rows.append(tr.Case('main',(),42));return rows

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','python'):ap.add_argument('--'+a,type=P,required=True)
 p=ap.parse_args();c,b,dur,python=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.python))
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'python_sha256':digest(python),'python_version':invoke(python,'--version').decode().strip(),'native_python_observations':0,'native_direct_unit_first_observations':0,'vm_observations':0,'native_standalone_successes':0,'native_standalone_traps':0,'native_type_controls':0,'generated_unit_checks':0,'source_inventory_checks':0,'output_digest_checks':0,'deterministic_exports':0,'exact_regenerations':0,'prior_project_exports_exact':0,'prior_project_verify_exact':0,'prior_ir_exact':0,'prior_scalar_exports_exact':0,'prior_source_wire_exact':0,'prior_route_refusals':0,'negative_refusals':0,'target_mutation_detected':0,'target_mutation_native':0,'source_mutation_changes_per_route':0,'unexpected':0,'proof':False,'native_trap_contract':'generic arithmetic trap; VM exact category'}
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
   wd=d/(kind+str(mut));wd.mkdir();root=wd/'original';declared=cross(root) if kind=='cross' else make_fixture(root,kind,mut);typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');before=snapshot(root);rows=cross_vectors() if kind=='cross' else vectors(kind,mut);want=[r.result for r in rows];native_want=['arithmetic_trap' if type(v) is str else v for v in want]
   if mut:report['source_mutation_changes_per_route']=sum(r.result!=x.result for r,x in zip(rows,vectors(kind,False)))
   for oldlang in ('c','rust','go'):
    old=wd/(oldlang+'-old');new=wd/(oldlang+'-new');args=('project','convert',root,'--to',oldlang,'--lock-sha256',pin,'--into')
    assert typed(b,*args,old)==typed(c,*args,new) and snapshot(old)==snapshot(new);report['prior_project_exports_exact']+=1
    args=('project','verify-morph',root,'--to',oldlang,'--lock-sha256',pin,'--target-dir')
    assert typed(b,*args,old)==typed(c,*args,new);report['prior_project_verify_exact']+=1
   out=wd/'python';args=('project','convert',root,'--to','python','--lock-sha256',pin,'--into')
   refusal(b,*args,out);assert not out.exists();report['prior_route_refusals']+=1
   raw=typed(c,*args,out);j=json.loads(raw);assert raw==(out/'morph.json').read_bytes() and j['locked'] and j['built_ir_verified'] and not j['executed'] and not j['proof'] and j['target']=='python';assert j['ir_sha256']==digest(root/'project.durir') and j['lock_sha256']==pin and j['manifest_sha256']==digest(root/'dur.project')
   assert all((out/t).read_bytes()==before[s] for t,s in [('source.durir','project.durir'),('source.dur.lock','dur.lock'),('source.dur.project','dur.project')])
   assert set(x['file'] for x in j['sources'])==set(declared) and all(x['sha256']==digest(root/x['file']) for x in j['sources']);report['source_inventory_checks']+=len(j['sources'])
   assert set(x['file'] for x in j['outputs'])|{'morph.json'}==set(snapshot(out)) and all(x['sha256']==digest(out/x['file']) and x['bytes']==(out/x['file']).stat().st_size for x in j['outputs']);report['output_digest_checks']+=len(j['outputs'])
   actual={x['source']:set(x['functions']) for x in j['units']};assert all(actual[n]==v for n,v in declared.items()),actual
   if kind in ('mixed','generic'):assert actual[None];report['generated_unit_checks']+=1
   link=(out/'dur_project_link.py').read_text();assert all('from '+P(u['output']).stem+' import '+symbol(n) in link for u in j['units'] for n in u['functions'])
   repeat=wd/'repeat';assert typed(dur,*args,repeat)==raw and snapshot(out)==snapshot(repeat);report['deterministic_exports']+=1
   vr=('project','verify-morph',root,'--to','python','--lock-sha256',pin,'--target-dir');refusal(b,*vr,out);report['prior_route_refusals']+=1
   rec=typed(c,*vr,out);v=json.loads(rec);assert v['verified'] and v['exact_membership'] and not v['executed'] and not v['proof'] and not v['wrote_files'];assert typed(dur,*vr,repeat)==rec;report['exact_regenerations']+=2
   saved=snapshot(out);assert invoke(python,*FLAGS,out/'dur_entry.py')==b'42\n';report['native_standalone_successes']+=1
   vals=native(python,out,rows);assert vals==native_want and all(type(a)==type(b) for a,b in zip(vals,native_want)),(kind,vals[:8],native_want[:8]);report['native_python_observations']+=len(rows)
   # Import a declaration unit before the linker, including mutual module
   # dependencies (not recursive function calls), and re-run every vector.
   first=P(next(u['output'] for u in j['units'] if u['source']=='lib.dur')).stem if 'lib.dur' in declared else P(j['units'][0]['output']).stem
   vals=native(python,out,rows,first);assert vals==native_want;report['native_direct_unit_first_observations']+=len(rows)
   assert snapshot(out)==saved and set(x.name for x in out.iterdir())==set(saved);assert typed(c,*vr,out)==rec and snapshot(root)==before
   for row in rows:
    run=json.loads(typed(c,'run',root/'project.durir','--function',row.name,*sum((['--arg',str(v).lower()] for v in row.args),[])));v=run['trap']['kind'] if run['outcome']=='trapped' else run['value']['bool'] if 'bool' in run['value'] else int(run['value']['int']);assert type(v)==type(row.result) and v==row.result;report['vm_observations']+=1
   if kind=='mixed' and not mut:
    controls="""import dur_project_link as d
from dur_runtime import DurTrap
for args,err in [((True,1),TypeError),((1.0,1),TypeError),((1<<63,1),DurTrap),((1,),TypeError),((1,2,3),TypeError)]:
 try:d.dur_fn_sum(*args)
 except err:pass
 else:raise AssertionError(args)
print('strict')
"""
    assert invoke(python,*FLAGS,'-c',controls,cwd=out)==b'strict\n';report['native_type_controls']+=5
    u=next(x for x in j['units'] if x['source']=='lib.dur')['output'];f=repeat/u;s=f.read_text();new=s.replace(' + (',' - (',1);assert new!=s;f.write_text(new)
    refusal(c,*vr,repeat);report['target_mutation_detected']+=1;assert invoke(python,*FLAGS,repeat/'dur_entry.py')==b'-2\n';report['target_mutation_native']+=1
    # Rewriting the target receipt to bless the mutation cannot defeat regeneration.
    forged=json.loads((repeat/'morph.json').read_text())
    for item in forged['outputs']:
     if item['file']==u:item['sha256']=digest(f);item['bytes']=f.stat().st_size
    (repeat/'morph.json').write_text(json.dumps(forged)+'\n');refusal(c,*vr,repeat);report['target_mutation_detected']+=1
   absent=wd/'absent';existing=wd/'exists';existing.mkdir();(existing/'keep').write_text('sentinel');existing_snapshot=snapshot(existing)
   for dest,pin2 in [(absent,'0'*64),(existing,pin),(root/'nested',pin),(wd/'missing'/'nested',pin)]:
    refusal(c,'project','convert',root,'--to','python','--lock-sha256',pin2,'--into',dest);assert (snapshot(dest)==existing_snapshot) if dest==existing else not dest.exists();report['negative_refusals']+=1
   for name in ('dur.project','main.dur','dur.lock','project.durir'):
    f=root/name;f.write_bytes(before[name]+b'\n');refusal(c,*args,absent);assert not absent.exists();f.write_bytes(before[name]);report['negative_refusals']+=1
   for name in ('dur_runtime.py','dur_project_link.py','dur_entry.py','source.durir','morph.json'):
    f=out/name;f.write_bytes(saved[name]+b'\n');refusal(c,*vr,out);f.write_bytes(saved[name]);report['negative_refusals']+=1
   (out/'unexpected.py').write_text('raise RuntimeError("never execute")');refusal(c,*vr,out);(out/'unexpected.py').unlink();report['negative_refusals']+=1
   if os.name!='nt':
    f=out/'dur_runtime.py';copy=wd/'copy.py';copy.write_bytes(saved[f.name]);f.unlink();f.symlink_to(copy);refusal(c,*vr,out);f.unlink();f.write_bytes(saved[f.name]);report['negative_refusals']+=1
   assert snapshot(out)==saved and snapshot(root)==before
  root=d/'trap-project';root.mkdir();(root/'dur.project').write_text('DURPROJECT 2\nname trap-project\nversion 0.1.0\nprofile typed\nentry main.dur\n');(root/'main.dur').write_text('int main(){return 1/0;}');typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');out=d/'trap-python';typed(c,'project','convert',root,'--to','python','--lock-sha256',pin,'--into',out);before=snapshot(out)
  r=subprocess.run([python,*FLAGS,out/'dur_entry.py'],capture_output=True,timeout=120);assert r.returncode==1 and not r.stdout and r.stderr==b'DUR: arithmetic trap\n';report['native_standalone_traps']+=1;assert snapshot(out)==before
 assert report['source_mutation_changes_per_route']>0 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(dur)==report['dur_cli_sha256'] and digest(python)==report['python_sha256'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
