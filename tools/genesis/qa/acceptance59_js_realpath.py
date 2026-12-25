#!/usr/bin/env python3
"""Actual old symlink regression and exact-only JS standalone wrapper revision."""
import argparse,hashlib,json,pathlib,subprocess,tempfile
from expected_js_wrapper_delta import expected_export,OLD_ENTRY,NEW_ENTRY
P=pathlib.Path
def run(*a,cwd=None):return subprocess.run(a,cwd=cwd,capture_output=True,timeout=60)
def invoke(*a):return subprocess.check_output(a,timeout=120)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','node'):ap.add_argument('--'+a,type=P,required=True)
 p=ap.parse_args();c,b,node=(q.resolve() for q in (p.candidate,p.baseline,p.node))
 root=P(__file__).resolve().parents[3]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),node_version=invoke(node,'--version').decode().strip(),exact_only_wrapper_transform=0,old_failure_reproduced=0,new_direct_runs=0,new_trap_runs=0,new_import_only_runs=0)
 for f in sorted((root/'examples/genesis').glob('typed*.dur')):
    prior=subprocess.run([b,'typed','convert',f,'--to','javascript'],capture_output=True,timeout=120)
    if prior.returncode:continue
    assert prior.stdout.count(OLD_ENTRY)==1
    actual=invoke(c,'typed','convert',f,'--to','javascript')
    assert actual==expected_export(prior.stdout,'javascript',True)
    assert actual.count(NEW_ENTRY)==1
    assert invoke(c,'typed','ir',f)==invoke(b,'typed','ir',f)
    report['exact_only_wrapper_transform']+=1
 with tempfile.TemporaryDirectory() as work:
    d=P(work);real=d/'real';real.mkdir();alias=d/'alias';alias.symlink_to(real,target_is_directory=True)
    s=d/'source.dur';s.write_text('int main(){return 42;}')
    old=real/'old.mjs';new=real/'new.mjs'
    old.write_bytes(invoke(b,'typed','convert',s,'--to','javascript'))
    new.write_bytes(invoke(c,'typed','convert',s,'--to','javascript'))
    assert new.read_bytes()==expected_export(old.read_bytes(),'javascript',True)
    prior=run(node,old);assert (prior.returncode,prior.stdout,prior.stderr)==(0,b'42\n',b'')
    broken=run(node,alias/'old.mjs');assert (broken.returncode,broken.stdout,broken.stderr)==(0,b'',b'')
    report['old_failure_reproduced']=1
    file_alias=d/'file-link.mjs';file_alias.symlink_to(new)
    for path in (new,alias/'new.mjs',file_alias):
      for flags in ([],['--preserve-symlinks-main']):
       r=run(node,*flags,path);assert (r.returncode,r.stdout,r.stderr)==(0,b'42\n',b''),(path,flags,r)
       report['new_direct_runs']+=1
    s2=d/'trap.dur';s2.write_text('int main(){return 1/0;}')
    trap=real/'trap.mjs';trap.write_bytes(invoke(c,'typed','convert',s2,'--to','javascript'))
    for path in (trap,alias/'trap.mjs'):
       r=run(node,path);assert (r.returncode,r.stdout,r.stderr)==(1,b'',b'DUR: arithmetic trap\n')
       report['new_trap_runs']+=1
    driver=d/'driver.mjs';driver.write_text("import {dur_fn_main} from './alias/new.mjs';console.log('import-only',dur_fn_main().toString());")
    r=run(node,driver);assert (r.returncode,r.stdout,r.stderr)==(0,b'import-only 42\n',b'')
    report['new_import_only_runs']+=1
    r=run(node,'--input-type=module','-e',"await import('./alias/new.mjs'); console.log('eval-only')",file_alias,cwd=d)
    assert (r.returncode,r.stdout,r.stderr)==(0,b'eval-only\n',b'')
    report['new_import_only_runs']+=1
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
