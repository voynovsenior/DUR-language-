#!/usr/bin/env python3
"""Actual source-only Go package import and independent native round trips."""
import argparse, json, os, pathlib, shutil, subprocess, tempfile
from acceptance65_project_morph import digest, invoke, typed, snapshot, refusal
from acceptance67_native_project_trinity import call, vectors
P=pathlib.Path
MIN,MAX=-(1<<63),(1<<63)-1
LIB='''package durproject
func bits(a int64,b int64) int64 {return a ^ b}
func same(a int64,b int64) bool {return a == b}
func sum() int64 {var x int64=0;for i:=int64(1);i<int64(7);i++{x+=i};x*=2;return x}
'''
FLOW='''package durproject
func flow(a int64,b bool) int64 {if b{return bits(a,7)}else{return bits(a,9)}}
'''
MAIN='''package durproject
func main() int64 {return sum()}
'''
def manifest(root,files,entry='main.go',mods=None):
 for name,src in files.items():(root/name).write_text(src)
 mods=sorted(set(files)-{entry}) if mods is None else mods
 text='GOSOURCEPROJECT 1\nname imported-go\nversion 0.1.0\npackage durproject\nentry '+entry+' '+digest(root/entry)+'\n'+''.join('module '+n+' '+digest(root/n)+'\n' for n in mods)
 (root/'go.import').write_text(text);return digest(root/'go.import')
def imp(exe,root,pin,dest):return typed(exe,'project','import-source',root,'--from','go','--manifest-sha256',pin,'--into',dest)
def expected(name,args,mut):
 if name in ('main','sum'):return 21 if mut else 42
 a,b=args
 if name=='same':return a==b
 if name=='bits':return a^b
 return a^(7 if b else 9)
def vm(exe,ir,n,args):
 j=json.loads(typed(exe,'run',ir,'--function',n,*sum((['--arg',str(v).lower()] for v in args),[])));assert j['outcome']=='returned',j;return j['value']['bool'] if 'bool' in j['value'] else int(j['value']['int'])
def real_go(go,cache,root,files,rs,mut):
 root.mkdir();
 for n,s in files.items():(root/n).write_text(s)
 (root/'go.mod').write_text('module durtest.local/imported\n\ngo 1.22\n')
 text='package durproject\nimport ("testing";"fmt")\nfunc TestAll(t *testing.T){\n'
 for i,(n,args) in enumerate(rs):
  callargs=','.join(str(a).lower() if type(a) is bool else 'int64('+str(a)+')' for a in args);want=expected(n,args,mut);want=str(want).lower() if type(want) is bool else 'int64('+str(want)+')'
  text+=f'if v:={n}({callargs}); v!={want} {{t.Fatalf("case {i}: %v",v)}} else {{fmt.Printf("DURROW {i} %v\\n",v)}}\n'
 (root/'check_test.go').write_text(text+'}\n');env=dict(os.environ,GOENV='off',GOTOOLCHAIN='local',GOWORK='off',GOFLAGS='',GOPROXY='off',GOSUMDB='off',CGO_ENABLED='0',GOCACHE=str(cache));out=invoke(go,'test','-mod=readonly','-buildvcs=false','-count=1','-v','.',cwd=root,env=env).decode();assert 'PASS' in out,out
 expected_lines=[f'DURROW {i} {str(expected(n,a,mut)).lower()}' for i,(n,a) in enumerate(rs)];assert [s for s in out.splitlines() if s.startswith('DURROW ')]==expected_lines,out;return len(rs)
def main():
 ap=argparse.ArgumentParser();
 for a in ('candidate','baseline','dur-cli','go','rustc','gocache'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,go,rustc,cache=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.go,p.rustc,p.gocache));cc=P(shutil.which(p.cc)).resolve();cache.mkdir(parents=True,exist_ok=True);pins={'c':digest(cc),'rust':digest(rustc),'go':digest(go)}
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'pins':pins,'native_original_go':0,'vm':0,'native_reexports':{'c':0,'rust':0,'go':0},'actual_go_test_builds':0,'actual_native_reexport_builds':0,'project_imports':0,'deterministic_imports':0,'pinned_source_units':0,'negative_refusals':0,'prior_route_refusals':0,'prior_ir_exact':0,'prior_export_exact':0,'source_mutation_changes':0,'proof':False,'unexpected':0}
 for f in sorted((P(__file__).resolve().parents[3]/'examples/genesis').glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert typed(c,'ir',f)==old.stdout,f;report['prior_ir_exact']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
   assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['prior_export_exact']+=1
 with tempfile.TemporaryDirectory() as td:
  tmp=P(td);rs=[('main',()),('sum',())]+[(n,(a,z)) for n in ('bits','same') for a in (MIN,-1,0,42,MAX) for z in (MIN,-1,0,1,MAX)]+[('flow',(a,z)) for a in (MIN,-1,0,42,MAX) for z in (False,True)];assert len(rs)<=64
  for mut in (False,True):
   wd=tmp/str(mut);wd.mkdir();r=wd/'source';r.mkdir();files={'main.go':MAIN,'a.go':LIB.replace('x*=2','x*=1') if mut else LIB,'b.go':FLOW};pin=manifest(r,files);before=snapshot(r);out=wd/'imported';args=('project','import-source',r,'--from','go','--manifest-sha256',pin,'--into',out);refusal(b,*args);assert not out.exists();report['prior_route_refusals']+=1
   receipt=imp(c,r,pin,out);j=json.loads(receipt);assert j['profile']=='genesis-typed-go-project-source-import-v1' and j['source_manifest_sha256']==pin and j['locked'] and j['source_only'] and j['exact_source_membership'] and not j['proof'] and not j['executed'];assert j['dur_manifest_sha256']==digest(out/'dur.project') and j['dur_lock_sha256']==digest(out/'dur.lock') and j['dur_ir_sha256']==digest(out/'project.durir');assert set(snapshot(out))=={'dur.project','dur.lock','project.durir','main.dur','a.dur','b.dur'};assert [x['source'] for x in j['source_units']]==['main.go','a.go','b.go'];assert all(x['source_sha256']==digest(r/x['source']) and x['output_sha256']==digest(out/x['output']) for x in j['source_units']);report['pinned_source_units']+=len(j['source_units']);report['project_imports']+=1
   repeat=wd/'repeat';assert imp(dur,r,pin,repeat)==receipt and snapshot(repeat)==snapshot(out);report['deterministic_imports']+=1;typed(c,'project','check',out);assert snapshot(r)==before
   report['native_original_go']+=real_go(go,cache,wd/'native-original',files,rs,mut);report['actual_go_test_builds']+=1
   for n,a in rs:assert vm(c,out/'project.durir',n,a)==expected(n,a,mut);report['vm']+=1
   vec=wd/'vectors';vectors(vec,rs)
   for lang,compiler in [('c',cc),('rust',rustc),('go',go)]:
    exp=wd/lang;typed(c,'project','convert',out,'--to',lang,'--lock-sha256',j['dur_lock_sha256'],'--into',exp);export_before=snapshot(exp);rc,x=call(c,out,lang,j['dur_lock_sha256'],exp,vec,compiler,pins[lang]);assert rc==0,x;assert x['matched']==len(rs) and x['native_executed'] and not x['proof'];assert snapshot(exp)==export_before
    for (n,a),row in zip(rs,x['observations']):
     want=expected(n,a,mut);v=['bool',want] if type(want) is bool else ['i64',str(want)];assert row['vm']==v and row['native']==v and row['matched'],row
    report['native_reexports'][lang]+=len(rs);report['actual_native_reexport_builds']+=1
   if mut:report['source_mutation_changes']=sum(expected(n,a,True)!=expected(n,a,False) for n,a in rs);continue
   def reject(root=r,hash=pin,dest=None):
    dest=wd/'never' if dest is None else dest;start=snapshot(root);had=dest.exists();prior=snapshot(dest) if had and dest.is_dir() else None;refusal(c,'project','import-source',root,'--from','go','--manifest-sha256',hash,'--into',dest);assert snapshot(root)==start and dest.exists()==had and (prior is None or snapshot(dest)==prior);report['negative_refusals']+=1
   reject(hash='0'*64);reject(dest=out);reject(dest=r/'nested');reject(dest=wd/'missingparent'/'out');(r/'unexpected.go').write_text('package durproject\n');reject();(r/'unexpected.go').unlink()
   rawpin=(r/'go.import').read_text();f=r/'a.go';f.write_text(LIB+'\n');reject();f.write_text(LIB);f.unlink();reject();f.write_text(LIB)
   if os.name!='nt':
    f.unlink();f.symlink_to(wd/'native-original'/'a.go');reject();f.unlink();f.write_text(LIB)
   def altered(name,text):
    f=r/name;old=f.read_text();f.write_text(text);p=manifest(r,{**files,name:text});reject(hash=p);f.write_text(old);(r/'go.import').write_text(rawpin)
   for text in ['package main\n'+LIB.split('\n',1)[1],LIB+'func bad(a int64) int64{return a+1}\n',LIB+'func bad(a int64) int64{return 1/a}\n',LIB+'func bad(a int64) int64{return bits(a,1)<<a}\n',LIB+'func main() int64{return 42}\n',LIB+'func forward() int64{return flow(1,true)}\n','package durproject\nimport "fmt"\n'+LIB.split('\n',1)[1],'package durproject\n//go:build linux\n'+LIB.split('\n',1)[1],LIB+'func same(a int64) bool{return true}\n','package durproject\nfunc broken(a int64) int64 {\n','package durproject\n','package durproject\n'+(' '*65536)]:altered('a.go',text)
   altered('main.go','package durproject\nfunc notmain() int64{return 42}\n')
   for text in [rawpin.replace('b.go','../b.go'),rawpin.replace('module a.go','module b.go'),rawpin.replace('a.go','a_linux.go'),rawpin.replace('package durproject','package main'),rawpin.rstrip('\n'),rawpin+'\n',rawpin.replace('version 0.1.0','version 0.1.0 ')]:
    (r/'go.import').write_text(text);reject(hash=digest(r/'go.import'))
   (r/'go.import').write_text(rawpin);assert snapshot(r)==before
 assert report['source_mutation_changes']==2 and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'] and digest(go)==pins['go'];print(json.dumps(report,indent=2))
if __name__=='__main__':main()
