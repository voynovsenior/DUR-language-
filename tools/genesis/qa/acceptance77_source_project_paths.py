#!/usr/bin/env python3
"""Benign static path-authority regression for checked Go/Rust and optionally C/Python source import."""
import argparse,hashlib,json,os,pathlib,shutil,subprocess,tempfile
P=pathlib.Path
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def snapshot(p):
 return {x.name:('symlink',os.readlink(x)) if x.is_symlink() else ('file',x.read_bytes()) if x.is_file() else ('dir',None) for x in p.iterdir()}
def call(exe,src,lang,pin,dest):
 return subprocess.run([exe,'typed','project','import-source',src,'--from',lang,'--manifest-sha256',pin,'--into',dest],capture_output=True,timeout=30)
def fixture(root,lang):
 root.mkdir()
 if lang=='python':
  example=pathlib.Path(__file__).resolve().parents[3]/'examples/genesis/import-python-project'
  for f in ('durmain.py','durunitlogic.py','durunitmath.py','python.import'):shutil.copyfile(example/f,root/f)
  m=root/'python.import'
 elif lang=='c':
  example=pathlib.Path(__file__).resolve().parents[3]/'examples/genesis/import-c-project'
  for f in ('lib.c','alpha.c','beta.c','durproject.h','c.import'):shutil.copyfile(example/f,root/f)
  m=root/'c.import'
 elif lang=='rust':
  (root/'lib.rs').write_text('include!("alpha.rs");\npub fn main()->i64{return answer();}\n')
  (root/'alpha.rs').write_text('pub fn answer()->i64{return 42i64;}\n')
  m=root/'rust.import';m.write_text('RUSTSOURCEPROJECT 1\nname authority-rust\nversion 0.1.0\ncrate durproject\nentry lib.rs '+digest(root/'lib.rs')+'\nmodule alpha.rs '+digest(root/'alpha.rs')+'\n')
 else:
  (root/'main.go').write_text('package durproject\nfunc main() int64 {return answer()}\n')
  (root/'alpha.go').write_text('package durproject\nfunc answer() int64 {return 42}\n')
  m=root/'go.import';m.write_text('GOSOURCEPROJECT 1\nname authority-go\nversion 0.1.0\npackage durproject\nentry main.go '+digest(root/'main.go')+'\nmodule alpha.go '+digest(root/'alpha.go')+'\n')
 return digest(m)
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','dur-cli'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--baseline',type=P,help='optional prior compiler for byte-for-byte ordinary receipt comparison; otherwise compare independent current CLIs')
 ap.add_argument('--include-c',action='store_true',help='include ordinary C11 import, supported by current compiler only')
 ap.add_argument('--include-python',action='store_true',help='include ordinary Python source import, supported by current compiler only')
 p=ap.parse_args();c,dur=(x.resolve() for x in (p.candidate,p.dur_cli));b=p.baseline.resolve() if p.baseline else dur
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'comparison':'historical-compiler' if p.baseline else 'current-second-cli','dur_cli_sha256':digest(dur),'ordinary_exact_receipts':0,'ordinary_exact_outputs':0,'static_no_write_refusals':0,'benign_resolved_alias_successes':0,'source_membership_unchanged':0,'unexpected':0}
 with tempfile.TemporaryDirectory() as td:
  t=P(td)
  for lang in ('rust','go')+(('c',) if p.include_c else ())+(('python',) if p.include_python else ()):
   wd=t/lang;wd.mkdir();source_parent=wd/'source-parent';source_parent.mkdir();src=source_parent/'source';pin=fixture(src,lang);before=snapshot(src)
   outside=wd/'outside';outside.mkdir();sentinel=outside/'keep';sentinel.write_text('retained')
   old=outside/'old';new=outside/'new'
   prior=call(dur if lang in ('c','python') else b,src,lang,pin,old);actual=call(c,src,lang,pin,new);assert prior.returncode==actual.returncode==0 and prior.stdout==actual.stdout and not prior.stderr and not actual.stderr
   assert snapshot(old)==snapshot(new);report['ordinary_exact_receipts']+=1;report['ordinary_exact_outputs']+=1
   def reject(source,dest):
    old_src=snapshot(src);old_out=snapshot(outside);r=call(c,source,lang,pin,dest)
    assert r.returncode and not r.stdout and r.stderr,(source,dest,r.returncode,r.stdout)
    assert snapshot(src)==old_src and snapshot(outside)==old_out and sentinel.read_text()=='retained'
    report['static_no_write_refusals']+=1
   reject(src,src/'inside');reject(src,src);reject(src,new);reject(src,wd/'missing'/'new');reject(src,source_parent/'..'/'outside'/'traversed')
   if os.name!='nt':
    alias=wd/'source-alias';alias.symlink_to(src,target_is_directory=True)
    reject(alias,outside/'never');reject(src,alias/'inside')
    symlink_output=outside/'existing-link';symlink_output.symlink_to(src,target_is_directory=True)
    reject(src,symlink_output);symlink_output.unlink()
    parent_alias=wd/'source-parent-alias';parent_alias.symlink_to(source_parent,target_is_directory=True)
    reject(parent_alias/'source',alias/'inside')
    output_alias=wd/'outside-alias';output_alias.symlink_to(outside,target_is_directory=True)
    res=call(dur,parent_alias/'source',lang,pin,output_alias/'resolved')
    assert res.returncode==0 and res.stdout==actual.stdout and not res.stderr
    assert (outside/'resolved').is_dir() and snapshot(outside/'resolved')==snapshot(new)
    report['benign_resolved_alias_successes']+=1
   assert snapshot(src)==before;report['source_membership_unchanged']+=1
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(dur)==report['dur_cli_sha256'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
