#!/usr/bin/env python3
"""Actual source-only C11 library project import and independent native round trips."""
import argparse, json, os, pathlib, shutil, subprocess, tempfile
from acceptance65_project_morph import digest, invoke, typed, snapshot, refusal
from acceptance67_native_project_trinity import call, vectors
P=pathlib.Path
MIN,MAX=-(1<<63),(1<<63)-1
HEADER="""#include <stdbool.h>
#include <stdint.h>
int64_t dp_bits(int64_t, int64_t);
int64_t dp_entry(void);
int64_t dp_flow(int64_t, bool);
bool dp_same(int64_t, int64_t);
int64_t dp_sum(void);
"""
LIB="""#include "durproject.h"
int64_t dp_bits(int64_t a,int64_t b){return a ^ b;}
bool dp_same(int64_t a,int64_t b){return a == b;}
int64_t dp_sum(void){int64_t x=INT64_C(0);for(int64_t i=INT64_C(1);i<INT64_C(7);i++){x+=i;}x*=INT64_C(2);return x;}
"""
FLOW="""#include "durproject.h"
int64_t dp_flow(int64_t a,bool b){if(b){return dp_bits(a,INT64_C(7));}else{return dp_bits(a,INT64_C(9));}}
"""
MAIN="""#include "durproject.h"
int64_t dp_entry(void){return dp_sum();}
"""
def manifest(root,files,entry='lib.c',mods=None):
 for name,src in files.items():(root/name).write_text(src)
 mods=sorted(set(files)-{entry,'durproject.h'}) if mods is None else mods
 text='CSOURCEPROJECT 1\nname imported-c\nversion 0.1.0\nlibrary durproject\nheader durproject.h '+digest(root/'durproject.h')+'\nentry '+entry+' '+digest(root/entry)+'\n'+''.join('module '+n+' '+digest(root/n)+'\n' for n in mods)
 (root/'c.import').write_text(text);return digest(root/'c.import')
def imp(exe,root,pin,dest):return typed(exe,'project','import-source',root,'--from','c','--manifest-sha256',pin,'--into',dest)
def expected(name,args,mut):
 if name in ('main','dp_sum'):return 21 if mut else 42
 a,b=args
 if name=='dp_same':return a==b
 if name=='dp_bits':return a^b
 return a^(7 if b else 9)
def vm(exe,ir,n,args):
 j=json.loads(typed(exe,'run',ir,'--function',n,*sum((['--arg',str(v).lower()] for v in args),[])));assert j['outcome']=='returned',j;return j['value']['bool'] if 'bool' in j['value'] else int(j['value']['int'])
def native_c(cc,root,files,rs,mut):
 root.mkdir()
 for n,s in files.items():(root/n).write_text(s)
 drv=root/'driver.c';lines=['#include "durproject.h"','#include <inttypes.h>','#include <stdio.h>','#include <stdlib.h>','int main(void){']
 for i,(n,args) in enumerate(rs):
  def lit(a):
   if type(a) is bool:return str(a).lower()
   if a==MIN:return 'INT64_MIN'
   if a<0:return '(-INT64_C('+str(-a)+'))'
   return 'INT64_C('+str(a)+')'
  vals=','.join(lit(a) for a in args);want=expected(n,args,mut);fn='dp_entry' if n=='main' else n
  typ='bool' if type(want) is bool else 'int64_t';printed=f'v{i}?"true":"false"' if type(want) is bool else f'v{i}'
  fmt='%s' if type(want) is bool else '%" PRId64 "'
  lines.append(f'{typ} v{i}={fn}({vals});if(v{i}!={lit(want)})return {i+1};printf("DURROW {i} {fmt}\\n",{printed});')
 drv.write_text('\n'.join(lines+['return 0;}'])+'\n')
 out=[]
 for opt in ('-O0','-O2'):
  flags=['-std=c11','-pedantic-errors','-Werror=implicit-function-declaration','-fsanitize=undefined','-fno-sanitize-recover=all',opt];objs=[]
  for n in files:
   if not n.endswith('.c'):continue
   ob=root/(n+'.o');invoke(cc,*flags,'-c',root/n,'-o',ob);objs.append(ob)
  exe=root/'native';invoke(cc,*flags,drv,*objs,'-o',exe)
  rows=invoke(exe).decode().splitlines();expected_lines=[f'DURROW {i} {str(expected(n,a,mut)).lower()}' for i,(n,a) in enumerate(rs)];assert rows==expected_lines,rows
  out.extend(rows)
 return len(out)
def main():
 ap=argparse.ArgumentParser();
 for a in ('candidate','baseline','dur-cli','go','rustc','gocache'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,go,rustc,cache=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.go,p.rustc,p.gocache));cc=P(shutil.which(p.cc)).resolve();cache.mkdir(parents=True,exist_ok=True);pins={'c':digest(cc),'rust':digest(rustc),'go':digest(go)}
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'pins':pins,'native_original_c':0,'vm':0,'native_reexports':{'c':0,'rust':0,'go':0},'actual_c_library_harness_pairs':0,'actual_native_reexport_builds':0,'project_imports':0,'deterministic_imports':0,'pinned_source_units':0,'negative_refusals':0,'prior_route_refusals':0,'prior_source_wire_exact':0,'prior_go_project_exact':0,'prior_rust_project_exact':0,'prior_ir_exact':0,'prior_export_exact':0,'source_mutation_changes':0,'native_malformed_controls':0,'native_ubsan_controls':0,'proof':False,'unexpected':0}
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
  src=ex/'import-rust-project';before=snapshot(src);old=previous/'rust-old';new=previous/'rust-new'
  args=('project','import-source',src,'--from','rust','--manifest-sha256',digest(src/'rust.import'),'--into')
  assert typed(b,*args,old)==typed(c,*args,new) and snapshot(old)==snapshot(new) and snapshot(src)==before;report['prior_rust_project_exact']+=1

 with tempfile.TemporaryDirectory() as td:
  tmp=P(td);rs=[('main',()),('dp_sum',())]+[(n,(a,z)) for n in ('dp_bits','dp_same') for a in (MIN,-1,0,MAX) for z in (MIN,-1,0,MAX)]+[(n,(a,z)) for n in ('dp_flow',) for a in (MIN,-1,0,42,MAX) for z in (False,True)];assert len(rs)<=64
  for mut in (False,True):
   wd=tmp/str(mut);wd.mkdir();r=wd/'source';r.mkdir();files={'lib.c':MAIN,'alpha.c':LIB.replace('x*=INT64_C(2)','x*=INT64_C(1)') if mut else LIB,'beta.c':FLOW,'durproject.h':HEADER};pin=manifest(r,files);before=snapshot(r);out=wd/'imported';args=('project','import-source',r,'--from','c','--manifest-sha256',pin,'--into',out);refusal(b,*args);assert not out.exists();report['prior_route_refusals']+=1
   receipt=imp(c,r,pin,out);j=json.loads(receipt);assert j['profile']=='genesis-typed-c-project-source-import-v1' and j['source_manifest_sha256']==pin and j['locked'] and j['source_only'] and j['exact_source_membership'] and not j['proof'] and not j['executed'];assert j['source_header']=='durproject.h' and j['source_header_sha256']==digest(r/'durproject.h');assert j['dur_manifest_sha256']==digest(out/'dur.project') and j['dur_lock_sha256']==digest(out/'dur.lock') and j['dur_ir_sha256']==digest(out/'project.durir');assert set(snapshot(out))=={'dur.project','dur.lock','project.durir','lib.dur','alpha.dur','beta.dur'};assert [x['source'] for x in j['source_units']]==['lib.c','alpha.c','beta.c'];assert all(x['source_sha256']==digest(r/x['source']) and x['output_sha256']==digest(out/x['output']) for x in j['source_units']);report['pinned_source_units']+=len(j['source_units']);report['project_imports']+=1
   repeat=wd/'repeat';assert imp(dur,r,pin,repeat)==receipt and snapshot(repeat)==snapshot(out);report['deterministic_imports']+=1;typed(c,'project','check',out);assert snapshot(r)==before
   report['native_original_c']+=native_c(cc,wd/'native-original',files,rs,mut);report['actual_c_library_harness_pairs']+=2
   for n,a in rs:assert vm(c,out/'project.durir',n,a)==expected(n,a,mut);report['vm']+=1
   vec=wd/'vectors';vectors(vec,rs)
   for lang,compiler in [('c',cc),('rust',rustc),('go',go)]:
    exp=wd/lang;typed(c,'project','convert',out,'--to',lang,'--lock-sha256',j['dur_lock_sha256'],'--into',exp);export_before=snapshot(exp);rc,x=call(c,out,lang,j['dur_lock_sha256'],exp,vec,compiler,pins[lang]);assert rc==0,x;assert x['matched']==len(rs) and x['native_executed'] and not x['proof'];assert snapshot(exp)==export_before
    for (n,a),row in zip(rs,x['observations']):
     want=expected(n,a,mut);v=['bool',want] if type(want) is bool else ['i64',str(want)];assert row['vm']==v and row['native']==v and row['matched'],row
    report['native_reexports'][lang]+=len(rs);report['actual_native_reexport_builds']+=1
   if mut:report['source_mutation_changes']=sum(expected(n,a,True)!=expected(n,a,False) for n,a in rs);continue
   def reject(root=r,hash=pin,dest=None):
    dest=wd/'never' if dest is None else dest;start=snapshot(root);had=dest.exists();prior=snapshot(dest) if had and dest.is_dir() else None;refusal(c,'project','import-source',root,'--from','c','--manifest-sha256',hash,'--into',dest);assert snapshot(root)==start and dest.exists()==had and (prior is None or snapshot(dest)==prior);report['negative_refusals']+=1
   reject(hash='0'*64);reject(dest=out);reject(dest=r/'nested');reject(dest=wd/'missingparent'/'out');(r/'unexpected.c').write_text('int hidden(void){return 1;}');reject();(r/'unexpected.c').unlink()
   rawpin=(r/'c.import').read_text();f=r/'alpha.c';f.write_text(LIB+'\n');reject();f.write_text(LIB);f.unlink();reject();f.write_text(LIB)
   if os.name!='nt':
    f.unlink();f.symlink_to(wd/'native-original'/'alpha.c');reject();f.unlink();f.write_text(LIB)
   def altered(name,text):
    f=r/name;old=f.read_text();f.write_text(text);p=manifest(r,{**files,name:text});reject(hash=p);f.write_text(old);(r/'c.import').write_text(rawpin)
   for text in [LIB.replace('dp_bits','bits'),LIB.replace('int64_t a,int64_t b','int a,int64_t b',1),LIB+'int64_t dp_bad(int64_t a){return a+INT64_C(1);}',LIB+'int64_t dp_bad(int64_t a){return INT64_C(1)/a;}',LIB+'int64_t dp_entry(void){return INT64_C(42);}',LIB+'int64_t main(void){return INT64_C(42);}',LIB+'int64_t dp_bad(void){return dp_missing();}',LIB+'int64_t dp_bad(void){return dp_bits(INT64_C(1),true);}',LIB+'int64_t dp_bad(void){return dp_bits(INT64_C(1));}',LIB+'int64_t dp_bad(void){return dp_flow(INT64_C(1),true);}',LIB.replace('#include "durproject.h"','#include "durproject.h"\n#include <stdio.h>'),LIB.replace('#include "durproject.h"','#include "durproject.h"\n#define MASK 1'),LIB.replace('#include "durproject.h"','#include "../durproject.h"'),LIB+'bool dp_same(int64_t a){return true;}',LIB+'int64_t dp_broken(int64_t a){','',LIB+(' '*65536),LIB+'int64_t dp_shadow(int64_t dp_flow){return dp_flow;}',LIB+'int64_t dp_recursive(int64_t a){return dp_recursive(a);}']:altered('alpha.c',text)
   for text in [MAIN.replace('dp_entry','dp_other'),MAIN.replace('dp_entry(void)','dp_entry(int64_t x)'),MAIN.replace('int64_t dp_entry','bool dp_entry'),MAIN.replace('dp_sum()','dp_entry()'),MAIN.replace('#include "durproject.h"','#include "durproject.h"\n#include "durproject.h"'),MAIN.replace('#include "durproject.h"','')]:altered('lib.c',text)
   h=r/'durproject.h';h.write_text(HEADER+'\n');reject();h.write_text(HEADER)
   h.unlink();reject();h.write_text(HEADER)
   if os.name!='nt':
    h.unlink();h.symlink_to(wd/'native-original'/'durproject.h');reject();h.unlink();h.write_text(HEADER)
   for text in [HEADER.replace('int64_t dp_bits(int64_t, int64_t);','bool dp_bits(int64_t, int64_t);'),HEADER+'int64_t dp_extra(void);\n',HEADER+'int64_t dp_entry(void);\n',HEADER.replace('#include <stdint.h>','#include <stdint.h>\n#define MASK 1'),HEADER.replace('int64_t dp_entry(void);\n',''),HEADER.replace('int64_t dp_bits(int64_t, int64_t);\nint64_t dp_entry(void);','int64_t dp_entry(void);\nint64_t dp_bits(int64_t, int64_t);')]:altered('durproject.h',text)
   # Actual native C malformed header/type/arity controls, not synthetic.
   for i,(name,text) in enumerate((('durproject.h',HEADER.replace('int64_t dp_bits(int64_t, int64_t);','bool dp_bits(int64_t, int64_t);')),('alpha.c',LIB+'int64_t dp_bad(void){return dp_missing();}'),('alpha.c',LIB+'int64_t dp_bad(void){return dp_bits(INT64_C(1));}'),('alpha.c',LIB+'bool dp_same(int64_t a){return true;}'))):
    bad=wd/f'native-bad{i}';bad.mkdir()
    for n,s in {**files,name:text}.items():(bad/n).write_text(s)
    obj=bad/'bad.o';rr=subprocess.run([cc,'-std=c11','-pedantic-errors','-Werror=implicit-function-declaration','-c',bad/'alpha.c','-o',obj],capture_output=True,timeout=120);assert rr.returncode and not obj.exists() and b'error' in rr.stderr;report['native_malformed_controls']+=1
   # Genuine dynamic signed overflow outside the checked subset.
   native=wd/'native-ub';native.mkdir()
   ubheader=HEADER.replace('int64_t dp_bits','int64_t dp_bad(int64_t);\nint64_t dp_bits',1);ubsource=LIB+'int64_t dp_bad(int64_t a){return a+INT64_C(1);}'
   for n,s in {**files,'alpha.c':ubsource,'durproject.h':ubheader}.items():(native/n).write_text(s)
   pin2=manifest(native,{**files,'alpha.c':ubsource,'durproject.h':ubheader});reject(root=native,hash=pin2)
   drv=native/'driver.c';drv.write_text('#include "durproject.h"\n#include <inttypes.h>\n#include <stdio.h>\nint main(void){printf("%" PRId64 "\\n",dp_bad(INT64_MAX));}');exe=native/'ub'
   invoke(cc,'-std=c11','-O0','-fsanitize=undefined','-fno-sanitize-recover=all',native/'alpha.c',drv,'-o',exe);rr=subprocess.run([exe],capture_output=True,timeout=120);assert rr.returncode and b'signed integer overflow' in rr.stderr;report['native_ubsan_controls']+=1
   for text in [rawpin.replace('beta.c','../beta.c'),rawpin.replace('module alpha.c','module beta.c'),rawpin.replace('alpha.c','alpha_test.c'),rawpin.replace('library durproject','library other'),rawpin.replace('entry lib.c','entry app.c'),rawpin.replace('header durproject.h','header ../durproject.h'),rawpin.rstrip('\n'),rawpin+'\n',rawpin.replace('version 0.1.0','version 0.1.0 ')]:
    (r/'c.import').write_text(text);reject(hash=digest(r/'c.import'))
   (r/'c.import').write_text(rawpin);assert snapshot(r)==before
 assert report['source_mutation_changes']==2 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(go)==pins['go'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
