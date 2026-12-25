#!/usr/bin/env python3
"""Actual source-only Rust library project import and independent native round trips."""
import argparse, json, os, pathlib, shutil, subprocess, tempfile
from acceptance65_project_morph import digest, invoke, typed, snapshot, refusal
from acceptance67_native_project_trinity import call, vectors
P=pathlib.Path
MIN,MAX=-(1<<63),(1<<63)-1
LIB="""pub fn bits(a:i64,b:i64)->i64 {return a ^ b;}
pub fn same(a:i64,b:i64)->bool {return a == b;}
pub fn forward(a:i64,b:bool)->i64 {return flow(a,b);}
pub fn sum()->i64 {let mut x:i64=0i64;for i in 1i64..7i64{x+=i;}x*=2i64;return x;}
"""
FLOW="""pub fn flow(a:i64,b:bool)->i64 {if b{return bits(a,7i64);}else{return bits(a,9i64);}}
"""
MAIN="""include!("alpha.rs");
include!("beta.rs");
pub fn main()->i64 {return sum();}
"""
def manifest(root,files,entry='lib.rs',mods=None):
 for name,src in files.items():(root/name).write_text(src)
 mods=sorted(set(files)-{entry}) if mods is None else mods
 text='RUSTSOURCEPROJECT 1\nname imported-rust\nversion 0.1.0\ncrate durproject\nentry '+entry+' '+digest(root/entry)+'\n'+''.join('module '+n+' '+digest(root/n)+'\n' for n in mods)
 (root/'rust.import').write_text(text);return digest(root/'rust.import')
def imp(exe,root,pin,dest):return typed(exe,'project','import-source',root,'--from','rust','--manifest-sha256',pin,'--into',dest)
def expected(name,args,mut):
 if name in ('main','sum'):return 21 if mut else 42
 a,b=args
 if name=='same':return a==b
 if name=='bits':return a^b
 return a^(7 if b else 9)
def vm(exe,ir,n,args):
 j=json.loads(typed(exe,'run',ir,'--function',n,*sum((['--arg',str(v).lower()] for v in args),[])));assert j['outcome']=='returned',j;return j['value']['bool'] if 'bool' in j['value'] else int(j['value']['int'])
def real_rust(rustc,root,files,rs,mut):
 root.mkdir()
 for n,s in files.items():(root/n).write_text(s)
 drv=root/'driver.rs';lines=['fn main(){']
 for i,(n,args) in enumerate(rs):
  def lit(a):return str(a).lower() if type(a) is bool else str(a)+'i64'
  vals=','.join(lit(a) for a in args);want=lit(expected(n,args,mut))
  lines.append(f'let v=durproject::{n}({vals});assert_eq!(v,{want});println!("DURROW {i} {{}}",v);')
 drv.write_text('\n'.join(lines+['}'])+'\n')
 out=[]
 for opt,overflow in [('0','yes'),('2','no')]:
  rlib=root/'libdurproject.rlib';exe=root/'native'
  invoke(rustc,'--edition=2021','--crate-name','durproject','--crate-type','rlib','-C','opt-level='+opt,'-C','overflow-checks='+overflow,root/'lib.rs','-o',rlib)
  invoke(rustc,'--edition=2021','-C','opt-level='+opt,'--extern','durproject='+str(rlib),drv,'-o',exe)
  rows=invoke(exe).decode().splitlines();expected_lines=[f'DURROW {i} {str(expected(n,a,mut)).lower()}' for i,(n,a) in enumerate(rs)];assert rows==expected_lines,rows
  out.extend(rows)
 return len(out)
def main():
 ap=argparse.ArgumentParser();
 for a in ('candidate','baseline','dur-cli','go','rustc','gocache'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,go,rustc,cache=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.go,p.rustc,p.gocache));cc=P(shutil.which(p.cc)).resolve();cache.mkdir(parents=True,exist_ok=True);pins={'c':digest(cc),'rust':digest(rustc),'go':digest(go)}
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'pins':pins,'native_original_rust':0,'vm':0,'native_reexports':{'c':0,'rust':0,'go':0},'actual_rust_library_harness_pairs':0,'actual_native_reexport_builds':0,'project_imports':0,'deterministic_imports':0,'pinned_source_units':0,'negative_refusals':0,'prior_route_refusals':0,'prior_source_wire_exact':0,'prior_go_project_exact':0,'prior_ir_exact':0,'prior_export_exact':0,'source_mutation_changes':0,'native_malformed_controls':0,'native_wrapping_controls':0,'proof':False,'unexpected':0}
 for f in sorted((P(__file__).resolve().parents[3]/'examples/genesis').glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert typed(c,'ir',f)==old.stdout,f;report['prior_ir_exact']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
   assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['prior_export_exact']+=1
 ex=P(__file__).resolve().parents[3]/'examples/genesis'
 with tempfile.TemporaryDirectory() as td:
  previous=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt',ex/'import_csharp_demo.cs',ex/'import_swift_demo.swift',ex/'import_zig_demo.zig',ex/'import_cpp_demo.cpp',ex/'import_wat_demo.wat']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift','.zig':'zig','.cpp':'cpp','.wat':'wat'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f;out=previous/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['prior_source_wire_exact']+=1
  src=previous/'go';src.mkdir();(src/'a.go').write_text('package durproject\nfunc answer() int64 {return 42}\n');(src/'main.go').write_text('package durproject\nfunc main() int64 {return answer()}\n');mf=src/'go.import';mf.write_text('GOSOURCEPROJECT 1\nname legacy-go\nversion 0.1.0\npackage durproject\nentry main.go '+digest(src/'main.go')+'\nmodule a.go '+digest(src/'a.go')+'\n')
  old=previous/'go-old';new=previous/'go-new';before=snapshot(src)
  args=('project','import-source',src,'--from','go','--manifest-sha256',digest(mf),'--into')
  assert typed(b,*args,old)==typed(c,*args,new) and snapshot(old)==snapshot(new) and snapshot(src)==before;report['prior_go_project_exact']+=1
 with tempfile.TemporaryDirectory() as td:
  tmp=P(td);rs=[('main',()),('sum',())]+[(n,(a,z)) for n in ('bits','same') for a in (MIN,-1,0,MAX) for z in (MIN,-1,0,MAX)]+[(n,(a,z)) for n in ('flow','forward') for a in (MIN,-1,0,42,MAX) for z in (False,True)];assert len(rs)<=64
  for mut in (False,True):
   wd=tmp/str(mut);wd.mkdir();r=wd/'source';r.mkdir();files={'lib.rs':MAIN,'alpha.rs':LIB.replace('x*=2i64','x*=1i64') if mut else LIB,'beta.rs':FLOW};pin=manifest(r,files);before=snapshot(r);out=wd/'imported';args=('project','import-source',r,'--from','rust','--manifest-sha256',pin,'--into',out);refusal(b,*args);assert not out.exists();report['prior_route_refusals']+=1
   receipt=imp(c,r,pin,out);j=json.loads(receipt);assert j['profile']=='genesis-typed-rust-project-source-import-v1' and j['source_manifest_sha256']==pin and j['locked'] and j['source_only'] and j['exact_source_membership'] and not j['proof'] and not j['executed'];assert j['dur_manifest_sha256']==digest(out/'dur.project') and j['dur_lock_sha256']==digest(out/'dur.lock') and j['dur_ir_sha256']==digest(out/'project.durir');assert set(snapshot(out))=={'dur.project','dur.lock','project.durir','lib.dur','alpha.dur','beta.dur'};assert [x['source'] for x in j['source_units']]==['lib.rs','alpha.rs','beta.rs'];assert all(x['source_sha256']==digest(r/x['source']) and x['output_sha256']==digest(out/x['output']) for x in j['source_units']);report['pinned_source_units']+=len(j['source_units']);report['project_imports']+=1
   repeat=wd/'repeat';assert imp(dur,r,pin,repeat)==receipt and snapshot(repeat)==snapshot(out);report['deterministic_imports']+=1;typed(c,'project','check',out);assert snapshot(r)==before
   report['native_original_rust']+=real_rust(rustc,wd/'native-original',files,rs,mut);report['actual_rust_library_harness_pairs']+=2
   for n,a in rs:assert vm(c,out/'project.durir',n,a)==expected(n,a,mut);report['vm']+=1
   vec=wd/'vectors';vectors(vec,rs)
   for lang,compiler in [('c',cc),('rust',rustc),('go',go)]:
    exp=wd/lang;typed(c,'project','convert',out,'--to',lang,'--lock-sha256',j['dur_lock_sha256'],'--into',exp);export_before=snapshot(exp);rc,x=call(c,out,lang,j['dur_lock_sha256'],exp,vec,compiler,pins[lang]);assert rc==0,x;assert x['matched']==len(rs) and x['native_executed'] and not x['proof'];assert snapshot(exp)==export_before
    for (n,a),row in zip(rs,x['observations']):
     want=expected(n,a,mut);v=['bool',want] if type(want) is bool else ['i64',str(want)];assert row['vm']==v and row['native']==v and row['matched'],row
    report['native_reexports'][lang]+=len(rs);report['actual_native_reexport_builds']+=1
   if mut:report['source_mutation_changes']=sum(expected(n,a,True)!=expected(n,a,False) for n,a in rs);continue
   def reject(root=r,hash=pin,dest=None):
    dest=wd/'never' if dest is None else dest;start=snapshot(root);had=dest.exists();prior=snapshot(dest) if had and dest.is_dir() else None;refusal(c,'project','import-source',root,'--from','rust','--manifest-sha256',hash,'--into',dest);assert snapshot(root)==start and dest.exists()==had and (prior is None or snapshot(dest)==prior);report['negative_refusals']+=1
   reject(hash='0'*64);reject(dest=out);reject(dest=r/'nested');reject(dest=wd/'missingparent'/'out');(r/'unexpected.rs').write_text('pub fn hidden()->i64{return 1i64;}');reject();(r/'unexpected.rs').unlink()
   rawpin=(r/'rust.import').read_text();f=r/'alpha.rs';f.write_text(LIB+'\n');reject();f.write_text(LIB);f.unlink();reject();f.write_text(LIB)
   if os.name!='nt':
    f.unlink();f.symlink_to(wd/'native-original'/'alpha.rs');reject();f.unlink();f.write_text(LIB)
   def altered(name,text):
    f=r/name;old=f.read_text();f.write_text(text);p=manifest(r,{**files,name:text});reject(hash=p);f.write_text(old);(r/'rust.import').write_text(rawpin)
   for text in [LIB.replace('pub fn bits','fn bits'),LIB+'pub fn bad(a:i64)->i64{return a+1i64;}\n',LIB+'pub fn bad(a:i64)->i64{return 1i64/a;}\n',LIB+'pub fn bad(a:i64)->i64{return a<<a;}\n',LIB+'pub fn main()->i64{return 42i64;}\n',LIB+'pub fn bad()->i64{return missing();}\n',LIB+'pub fn bad()->i64{return bits(1i64,true);}\n',LIB+'pub fn bad()->i64{return bits(1i64);}\n','use std::io;\n'+LIB,'include!("beta.rs");\n'+LIB,LIB+'pub fn same(a:i64)->bool{return true;}\n','pub fn broken(a:i64)->i64{\n','',LIB+(' '*65536),LIB+'pub fn shadow(bits:i64)->i64{return bits;}\n',LIB+'pub fn recursive(x:i64)->i64{return recursive(x);}\n']:altered('alpha.rs',text)
   for text in [MAIN.replace('pub fn main','pub fn notmain'),MAIN.replace('include!("alpha.rs");\n',''),MAIN.replace('include!("alpha.rs");\ninclude!("beta.rs");','include!("beta.rs");\ninclude!("alpha.rs");'),MAIN.replace('alpha.rs','../alpha.rs'),MAIN.replace('include!("alpha.rs");','include!(concat!("alpha",".rs"));'),MAIN+'include!("alpha.rs");\n']:altered('lib.rs',text)
   # Actual native Rust rejection controls must fail independently of import.
   for i,text in enumerate((LIB+'pub fn bad()->i64{return missing();}\n',LIB+'pub fn bad()->i64{return bits(1i64,true);}\n',LIB+'pub fn bad()->i64{return bits(1i64);}\n',LIB+'pub fn same(a:i64)->bool{return true;}\n')):
    bad=wd/f'native-bad{i}';bad.mkdir()
    for n,s in {**files,'alpha.rs':text}.items():(bad/n).write_text(s)
    rlib=bad/'libbad.rlib';rr=subprocess.run([rustc,'--edition=2021','--crate-type','rlib',bad/'lib.rs','-o',rlib],capture_output=True,timeout=120);assert rr.returncode and not rlib.exists() and b'error' in rr.stderr;report['native_malformed_controls']+=1
   native=wd/'native-wrap';native.mkdir()
   for n,s in {**files,'alpha.rs':LIB+'pub fn bad(a:i64)->i64{return a+1i64;}\n'}.items():(native/n).write_text(s)
   rlib=native/'libdurproject.rlib';drv=native/'driver.rs';exe=native/'wrap'
   drv.write_text('fn main(){println!("{}",durproject::bad(i64::MAX));}')
   for check in ('yes','no'):
    invoke(rustc,'--edition=2021','--crate-name','durproject','--crate-type','rlib','-C','overflow-checks='+check,native/'lib.rs','-o',rlib)
    invoke(rustc,'--edition=2021','--extern','durproject='+str(rlib),drv,'-o',exe)
    rr=subprocess.run([exe],capture_output=True,timeout=120)
    if check=='yes':assert rr.returncode and b'overflow' in rr.stderr
    else:assert rr.returncode==0 and rr.stdout==b'-9223372036854775808\n'
    report['native_wrapping_controls']+=1
   for text in [rawpin.replace('beta.rs','../beta.rs'),rawpin.replace('module alpha.rs','module beta.rs'),rawpin.replace('alpha.rs','alpha_test.rs'),rawpin.replace('crate durproject','crate other'),rawpin.replace('entry lib.rs','entry app.rs'),rawpin.rstrip('\n'),rawpin+'\n',rawpin.replace('version 0.1.0','version 0.1.0 ')]:
    (r/'rust.import').write_text(text);reject(hash=digest(r/'rust.import'))
   (r/'rust.import').write_text(rawpin);assert snapshot(r)==before
 assert report['source_mutation_changes']==2 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(go)==pins['go'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
