#!/usr/bin/env python3
"""Actual offline multi-unit Go project export and exact regeneration gate."""
import argparse,json,os,pathlib,subprocess,tempfile
from acceptance65_project_morph import digest,invoke,typed,refusal,snapshot,make_fixture,vectors as prior_vectors
P=pathlib.Path
import sys
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS={'same'}

def fixture(root,kind,mut):
 declared=make_fixture(root,kind,mut)
 if kind=='mixed':
  # A Go file ending _windows.go or _test.go would be silently omitted.
  (root/'ops.dur').rename(root/'windows.dur');declared['windows.dur']=declared.pop('ops.dur');(root/'test.dur').write_text('int test_platform(){return 0;}\n');declared['test.dur']={'test_platform'}
  f=root/'dur.project';f.write_text(f.read_text().replace('module ops.dur\n','module test.dur\nmodule windows.dur\n'))
 elif kind=='generic':
  (root/'lib.dur').rename(root/'arm64.dur');declared['arm64.dur']=declared.pop('lib.dur');f=root/'dur.project';f.write_text(f.read_text().replace('module lib.dur\n','module arm64.dur\n'))
 return declared

def go_env(cache):
 env=os.environ.copy()
 for k in ('GOOS','GOARCH','GOEXPERIMENT','GOROOT','GOPATH','GOPRIVATE','GONOSUMDB','GONOPROXY','GOINSECURE','GOAMD64','GOARM64'):
  env.pop(k,None)
 env.update(GOENV='off',GOTOOLCHAIN='local',GOWORK='off',GOFLAGS='',GOPROXY='off',GOSUMDB='off',CGO_ENABLED='0',GOMODCACHE=str(cache/'modcache'),GOCACHE=str(cache),GOPATH=str(cache/'gopath'))
 return env

def build(go,root,exe,env,debug=False):
 args=[go,'build','-mod=readonly','-buildvcs=false']
 if debug:args+=['-gcflags=-N -l']
 invoke(*args,'-o',exe,'.',cwd=root,env=env)
def native_driver(go,root,rows,env,debug):
 entry=root/'dur_entry.go';original=entry.read_text();code=tr.append_harness(original,'go',rows);code=code.replace('import "fmt"','import ("fmt"; "os")',1)
 for name in {r.name for r in rows}:
  encoded=''.join(ch if ch.isascii() and ch.isalnum() else '_'+format(ord(ch),'02x') for ch in name)
  if encoded!=name:code=code.replace('dur_fn_'+name+'(', 'dur_fn_'+encoded+'(')
 entry.write_text(code);exe=root/('driver-debug' if debug else 'driver-opt');build(go,root,exe,env,debug);entry.write_text(original)
 actual=[]
 for i,row in enumerate(rows):
  r=subprocess.run([exe,str(i)],capture_output=True,timeout=10)
  if r.returncode==1 and r.stderr==b'DUR: arithmetic trap\n' and not r.stdout:actual.append('arithmetic_trap');continue
  assert r.returncode==0 and not r.stderr,(i,r.returncode,r.stderr);v=r.stdout.decode().strip();actual.append(v=='true' if row.name=='same' else int(v))
 return actual

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','go','gocache'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument("--allow-go-project-trinity",action="store_true",help="Phase69 explicit admission delta; dirty target must refuse before compiler");p=ap.parse_args();c,b,dur,go,cache=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.go,p.gocache));cache.mkdir(exist_ok=True,parents=True);env=go_env(cache);version=invoke(go,'version',env=env).decode().strip();go_hash=digest(go)
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'go_version':version,'go_sha256':go_hash,'native_go_observations':0,'vm_observations':0,'native_go_builds':0,'standalone_successes':0,'standalone_traps':0,'exact_previous_project_exports':0,'exact_previous_verify_reports':0,'deterministic_go_exports':0,'verified_go_exports':0,'source_inventory_checks':0,'output_digest_checks':0,'generated_unit_checks':0,'platform_neutral_unit_checks':0,'prior_go_project_refusals':0,'negative_refusals':0,'edited_target_detected':0,'native_target_edit_observed':0,'prior_ir_exact':0,'prior_export_exact':0,'source_mutation_changes_per_route':0,'unexpected':0,'proof':False,'native_trap_contract':'generic arithmetic trap exit1 stderr; VM exact category'}
 ex=P(__file__).resolve().parents[3]/'examples/genesis'
 for f in sorted(ex.glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert typed(c,'ir',f)==old.stdout,f;report['prior_ir_exact']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
   assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['prior_export_exact']+=1
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for kind,mut in [('mixed',False),('mixed',True),('generic',False),('single',False)]:
   wd=d/(kind+str(mut));wd.mkdir();root=wd/'original';declared=fixture(root,kind,mut);typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');source=snapshot(root);rows=prior_vectors(kind,mut)
   if kind=='mixed':rows.append(tr.Case('test_platform',(),0))
   if mut:report['source_mutation_changes_per_route']=sum(r.result!=x.result for r,x in zip(rows,prior_vectors(kind,False)))
   native_want=['arithmetic_trap' if type(row.result) is str else row.result for row in rows]
   for lang in ('c','rust'):
    old=wd/(lang+'-old');new=wd/(lang+'-new');a=typed(b,'project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',old);assert typed(c,'project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',new)==a and snapshot(old)==snapshot(new);report['exact_previous_project_exports']+=1
    assert typed(c,'project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir',old)==typed(b,'project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir',old);report['exact_previous_verify_reports']+=1
   target=wd/'go';args=('project','convert',root,'--to','go','--lock-sha256',pin,'--into',target);refusal(b,*args);assert not target.exists();report['prior_go_project_refusals']+=1
   raw=typed(c,*args);j=json.loads(raw);old=snapshot(target);assert raw==old['morph.json'] and j['locked'] and j['built_ir_verified'] and not j['executed'] and not j['proof']
   assert j['target']=='go' and j['manifest_sha256']==digest(root/'dur.project') and j['lock_sha256']==pin and j['ir_sha256']==digest(root/'project.durir');assert old['source.durir']==source['project.durir'] and old['source.dur.lock']==source['dur.lock'] and old['source.dur.project']==source['dur.project'];assert old['go.mod']==b'module dur-morph.local/project-morph\n\ngo 1.22\n';assert b'import "fmt"' in old['dur_entry.go'] and b'func durTake' in old['dur_runtime.go']
   assert set(x['file'] for x in j['sources'])==set(declared) and all(x['sha256']==digest(root/x['file']) for x in j['sources']);report['source_inventory_checks']+=len(j['sources'])
   offset=0
   for i,x in enumerate(j['sources']):
    if i:offset+=1
    assert x['virtual_start']==offset;offset+=(root/x['file']).stat().st_size;assert x['virtual_end']==offset
   assert set(x['file'] for x in j['outputs'])|{'morph.json'}==set(old);assert all(x['sha256']==digest(old[x['file']]) and x['bytes']==len(old[x['file']]) for x in j['outputs']);report['output_digest_checks']+=len(j['outputs'])
   actual={x['source']:set(x['functions']) for x in j['units']};assert all(actual[n]==v for n,v in declared.items());all_names=[n for u in j['units'] for n in u['functions']];wire_functions={row.split()[1] for row in source['project.durir'].decode().splitlines() if row.startswith('fn ')};assert len(all_names)==len(set(all_names)) and set(all_names)==wire_functions
   assert {x['function']:x['terminal_span'] for x in j['ir_functions']}=={row.split()[1]:[int(row.split()[2]),int(row.split()[3])] for row in source['project.durir'].decode().splitlines() if row.startswith('fn ')}
   for u in j['units']:assert u['output'].endswith('_durunit.go') and b'package main' in old[u['output']];report['platform_neutral_unit_checks']+=1
   if kind in ('mixed','generic'):assert actual[None] and all(n.startswith('genesis_') or '__genesis_' in n for n in actual[None]);report['generated_unit_checks']+=1
   repeat=wd/'repeat';assert typed(dur,'project','convert',root,'--to','go','--lock-sha256',pin,'--into',repeat)==raw and snapshot(repeat)==old;report['deterministic_go_exports']+=1
   verify=('project','verify-morph',root,'--to','go','--lock-sha256',pin,'--target-dir',target);refusal(b,*verify);report['prior_go_project_refusals']+=1;v=typed(dur,*verify);vr=json.loads(v);assert vr['verified'] and vr['exact_membership'] and not vr['executed'] and not vr['proof'] and not vr['wrote_files'] and vr['export']==j and vr['file_count']==len(old);assert typed(c,*verify)==v;report['verified_go_exports']+=1
   def reject(*a,exe=c):
    s=snapshot(root);t=snapshot(target);refusal(exe,*(a or verify));assert snapshot(root)==s and snapshot(target)==t;report['negative_refusals']+=1
   reject('project','convert',root,'--to','go','--lock-sha256',pin,'--into',target)
   reject('project','verify-morph',root,'--to','go','--lock-sha256','0'*64,'--target-dir',target)
   for name in ('dur.project','main.dur','dur.lock','project.durir'):
    f=root/name;f.write_bytes(source[name]+b'\n');reject();f.write_bytes(source[name])
   for name in ('go.mod','dur_entry.go','morph.json','source.durir'):
    f=target/name;f.write_bytes(old[name]+b'\n');reject();f.write_bytes(old[name]);f.unlink();reject();f.write_bytes(old[name])
   extra=target/'unexpected.go';extra.write_text('package main\n');reject();extra.unlink()
   if os.name!='nt':
    f=target/'go.mod';outside=wd/'outside';outside.write_bytes(old['go.mod']);f.unlink();f.symlink_to(outside);reject();f.unlink();f.write_bytes(old['go.mod'])
   assert snapshot(target)==old and snapshot(root)==source
   # Explicit actual native build; the converter and verifier never execute it.
   exe=target/'dur-program';build(go,target,exe,env);assert invoke(exe,env=env)==b'42\n';report['native_go_builds']+=1;report['standalone_successes']+=1;reject();assert all((target/n).read_bytes()==v for n,v in old.items())
   for debug in (False,True):
    assert native_driver(go,repeat,rows,env,debug)==native_want;report['native_go_observations']+=len(rows);report['native_go_builds']+=1
   for row in rows:
    jv=json.loads(typed(c,'run',root/'project.durir','--function',row.name,*sum((['--arg',str(v).lower()] for v in row.args),[])));v=jv['trap']['kind'] if jv['outcome']=='trapped' else (jv['value']['bool'] if 'bool' in jv['value'] else int(jv['value']['int']));assert type(v)==type(row.result) and v==row.result;report['vm_observations']+=1
   if kind=='mixed' and not mut:
    edited=wd/'edited';typed(c,'project','convert',root,'--to','go','--lock-sha256',pin,'--into',edited);unit=next(x['output'] for x in j['units'] if x['source']=='lib.dur');f=edited/unit;s=f.read_text();changed=s.replace('durAdd(', 'durSub(',1);assert changed!=s;f.write_text(changed);assert digest(f)!=next(x['sha256'] for x in j['outputs'] if x['file']==unit);refusal(c,'project','verify-morph',root,'--to','go','--lock-sha256',pin,'--target-dir',edited);report['edited_target_detected']+=1;exe=edited/'mutant';build(go,edited,exe,env);assert invoke(exe,env=env)==b'-2\n';report['native_target_edit_observed']+=1
   # Phase68 refused the Go Trinity route. Phase69 explicitly admits it but
   # this already-built target is dirty and must still fail precompiler.
   vfile=wd/'vectors';vfile.write_text('DURVECTORS 1\nmain\n');args=('project','trinity',root,'--to','go','--lock-sha256',pin,'--target-dir',target,'--vectors',vfile,'--compiler',go,'--compiler-sha256',go_hash)
   if p.allow_go_project_trinity:
    before=snapshot(target);before_source=snapshot(root);rr=subprocess.run([c,'typed',*args],capture_output=True,timeout=120);assert rr.returncode==2 and not rr.stderr,(rr.returncode,rr.stderr,rr.stdout);receipt=json.loads(rr.stdout);assert receipt['profile']=='genesis-trinity-native-project-v1' and receipt['target']=='go' and receipt['status']=='UNSUPPORTED' and receipt['reason']=='project integrity refusal; run verify-morph' and not receipt['compiler_invoked'] and not receipt['native_executed'] and not receipt['proof'];assert snapshot(target)==before and snapshot(root)==before_source
   else:refusal(c,*args)
   report['negative_refusals']+=1
  root=d/'trap-project';root.mkdir();(root/'dur.project').write_text('DURPROJECT 2\nname trap-project\nversion 0.1.0\nprofile typed\nentry main.dur\n');(root/'main.dur').write_text('int main(){return 1/0;}');typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');target=d/'trap-go';typed(c,'project','convert',root,'--to','go','--lock-sha256',pin,'--into',target);exe=target/'trap';build(go,target,exe,env);r=subprocess.run([exe],capture_output=True,env=env);assert r.returncode==1 and not r.stdout and r.stderr==b'DUR: arithmetic trap\n';report['standalone_traps']+=1;report['native_go_builds']+=1
 assert report['source_mutation_changes_per_route']>0 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(go)==go_hash;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
