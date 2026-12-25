#!/usr/bin/env python3
"""Exact project Morph regeneration/integrity gate. No compiler is run by verifier."""
import argparse,json,os,pathlib,subprocess,tempfile
from acceptance65_project_morph import digest,invoke,typed,refusal,snapshot,make_fixture
P=pathlib.Path

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','cargo','rustc'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');ap.add_argument('--make',default='make');p=ap.parse_args();c,b,cargo,rustc=(x.resolve() for x in (p.candidate,p.baseline,p.cargo,p.rustc))
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'verified_exports':0,'deterministic_verify_reports':0,'exact_previous_project_exports':0,'exact_members':0,'exact_bytes':0,'same_size_edit_refusals':0,'missing_member_refusals':0,'extra_member_refusals':0,'symlink_refusals':0,'forged_manifest_refusals':0,'source_pin_refusals':0,'wrong_target_refusals':0,'directory_refusals':0,'prior_command_refusals':0,'actual_native_builds':0,'postbuild_refusals':0,'prior_ir_exact':0,'prior_export_exact':0,'unexpected':0,'proof':False,'verifier_executed':False,'verifier_wrote_files':False}
 ex=P(__file__).resolve().parents[3]/'examples/genesis'
 for f in sorted(ex.glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert typed(c,'ir',f)==old.stdout,f;report['prior_ir_exact']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
   assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['prior_export_exact']+=1
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for kind in ('mixed','generic','single'):
   wd=d/kind;wd.mkdir();root=wd/'original';make_fixture(root,kind);typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');source=snapshot(root)
   for lang in ('c','rust'):
    target=wd/lang;args=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',target);old=typed(b,*args);expected=snapshot(target);repeat=wd/(lang+'-repeat');assert typed(c,'project','convert',root,'--to',lang,'--lock-sha256',pin,'--into',repeat)==old;assert snapshot(repeat)==expected;report['exact_previous_project_exports']+=1
    verify=('project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir',target);refusal(b,*verify);report['prior_command_refusals']+=1
    result=typed(c,*verify);j=json.loads(result);assert j['profile']=='genesis-typed-project-morph-verified-v1' and j['target']==lang and j['lock_sha256']==pin and j['verified'] and j['exact_membership'] and not j['executed'] and not j['proof'] and not j['wrote_files'];assert j['morph_manifest_sha256']==digest(expected['morph.json']) and j['export']==json.loads(old)
    assert j['file_count']==len(expected) and j['total_bytes']==sum(len(v) for v in expected.values());assert {x['file'] for x in j['members']}==set(expected) and all(x['bytes']==len(expected[x['file']]) and x['sha256']==digest(expected[x['file']]) for x in j['members']);report['verified_exports']+=1;report['exact_members']+=len(expected);report['exact_bytes']+=j['total_bytes']
    assert typed(c,*verify)==result and snapshot(target)==expected and snapshot(root)==source;report['deterministic_verify_reports']+=1
    def reject(k,*a):
     before=snapshot(target);s_before=snapshot(root);refusal(c,*(a or verify));assert snapshot(target)==before and snapshot(root)==s_before;report[k]+=1
    for name,data in expected.items():
     f=target/name;assert data;f.write_bytes(bytes([data[0]^1])+data[1:]);reject('same_size_edit_refusals');f.write_bytes(data);f.unlink();reject('missing_member_refusals');f.write_bytes(data)
    # Reject edited target and forged metadata even when updated hashes agree with it.
    name=next(x['file'] for x in json.loads(old)['outputs'] if x['file'].startswith('unit_'));f=target/name;data=expected[name]+b'\n';f.write_bytes(data);meta=json.loads(old)
    for x in meta['outputs']:
     if x['file']==name:x['sha256']=digest(data);x['bytes']=len(data)
    (target/'morph.json').write_text(json.dumps(meta,separators=(',',':'))+'\n');reject('forged_manifest_refusals');f.write_bytes(expected[name]);(target/'morph.json').write_bytes(expected['morph.json'])
    extra=target/'generated-extra';extra.write_text('noncanonical');reject('extra_member_refusals');extra.unlink();extra.mkdir();reject('extra_member_refusals');extra.rmdir()
    if os.name!='nt':
     f=target/'morph.json';tmp=wd/(lang+'-outside');tmp.write_bytes(expected['morph.json']);f.unlink();f.symlink_to(tmp);reject('symlink_refusals');f.unlink();f.write_bytes(expected['morph.json'])
     link=wd/(lang+'-linked');link.symlink_to(target,target_is_directory=True);reject('symlink_refusals','project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir',link)
     extra=target/'external-link';extra.symlink_to(tmp);reject('symlink_refusals');extra.unlink()
    reject('wrong_target_refusals','project','verify-morph',root,'--to','rust' if lang=='c' else 'c','--lock-sha256',pin,'--target-dir',target)
    reject('source_pin_refusals','project','verify-morph',root,'--to',lang,'--lock-sha256','0'*64,'--target-dir',target)
    reject('source_pin_refusals','project','verify-morph',root,'--to',lang,'--lock-sha256','BAD','--target-dir',target)
    for name in ('dur.project','main.dur','dur.lock','project.durir'):
     f=root/name;f.write_bytes(source[name]+b'\n');reject('source_pin_refusals');f.write_bytes(source[name])
    absent=wd/(lang+'-absent');reject('directory_refusals','project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir',absent);assert not absent.exists()
    flat=wd/(lang+'-flat');flat.write_text('not a directory');reject('directory_refusals','project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir',flat)
    assert snapshot(target)==expected and snapshot(root)==source and typed(c,*verify)==result
    if kind=='mixed':
     # Native build explicitly outside verifier, after a valid verification result.
     if lang=='c':invoke(p.make,'-C',target,'CC='+p.cc,'CFLAGS=-std=c11 -O2 -Wall -Wextra -Werror');exe=target/'dur-program'
     else:
      env=os.environ.copy();env['RUSTC']=str(rustc);env['RUSTFLAGS']='-D warnings';target_dir=wd/'cargo-target';invoke(cargo,'build','--offline','--release','--manifest-path',target/'Cargo.toml','--target-dir',target_dir,env=env);exe=target_dir/'release/dur-program'
     assert invoke(exe)==b'42\n';report['actual_native_builds']+=1;reject('postbuild_refusals')
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
