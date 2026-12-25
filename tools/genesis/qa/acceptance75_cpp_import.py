#!/usr/bin/env python3
"""Actual pinned C++17 source-only checked scalar import, finite differential."""
import argparse,itertools,json,os,pathlib,random,subprocess,tempfile,sys
from acceptance65_project_morph import digest,invoke,typed,refusal
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS={'compare','flags'}
MIN,MAX=-(1<<63),(1<<63)-1

def oracle(name,args,mut):
 if name in ('main','exact'):return 42
 if name=='bits':a,b=args;return (a&b)^(a|b)
 if name=='precedence':a,b=args;return a | ((b&7)^3)
 if name=='compare':a,b=args;return (a^b)>0 or a==b
 if name=='flags':a,b=args;return (not a) or b
 if name=='choose':f,a,b=args;return a^b if f else a&b
 if name=='mutableValue':f,x=args;y=x|17 if mut else x^17;y=y^9 if f else y&63;return y^5
 if name=='invert':return ~args[0]
 raise AssertionError(name)
def native(cxx,root,source,rows,generated):
 root.mkdir();f=root/'module.cpp';f.write_text(source);drv=root/'driver.cpp';sig={n:tuple(type(v) for v in aa) for n,aa in rows}
 lines=['#define DUR_GENESIS_NO_MAIN','#include "module.cpp"','#include <iostream>','#include <string>',
        'void output_value(std::int64_t v){std::cout << "i64:" << v << "\\n";}',
        'void output_value(bool v){std::cout << "bool:" << (v ? "true":"false") << "\\n";}',
        'int main(){std::string name;while(std::cin>>name){']
 for pos,(name,types) in enumerate(sig.items()):
  lines.append(('if' if pos==0 else 'else if')+'(name=="'+name+'"){')
  for n,t in enumerate(types):lines.append(('bool' if t is bool else 'std::int64_t')+f' a{n}{{}};if(!(std::cin>>a{n}))return 2;')
  target='dur_genesis::dur_fn_'+name if generated else 'dur_source::'+name
  lines.append('output_value('+target+'('+','.join(f'a{n}' for n in range(len(types)))+'));}')
 lines+=['else{return 3;}','}}'];drv.write_text('\n'.join(lines)+'\n')
 data=''.join(n+(' '+' '.join(str(int(v)) if type(v) is bool else str(v) for v in a) if a else '')+'\n' for n,a in rows);out=[]
 for mode in ('-O0','-O2'):
  exe=root/('Driver'+mode[1:]);invoke(cxx,'-std=c++17','-pedantic-errors','-fsanitize=undefined','-fno-sanitize-recover=all',mode,drv,'-o',exe);r=subprocess.run([exe],input=data,text=True,capture_output=True,timeout=120);assert r.returncode==0 and not r.stderr,(r.returncode,r.stderr,r.stdout[:500]);v=[]
  for line in r.stdout.splitlines():
   t,x=line.split(':',1);v.append(int(x) if t=='i64' else x=='true');assert t in ('i64','bool') and (t!='bool' or x in ('true','false'))
  assert len(v)==len(rows);out.append(v)
 return out,f

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','cxx','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,cxx,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.cxx,p.rustc,p.go))

 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_cpp_demo.cpp').read_text();rng=random.Random(74081);edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(12)];rows=[(n,a) for n in ('bits','precedence','compare') for a in pairs]+[('choose',(f,a,b)) for f in (False,True) for a,b in pairs]+[('mutableValue',(f,a)) for f in (False,True) for a in edge]+[('invert',(a,)) for a in edge]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())];report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'cxx_version':invoke(cxx,'--version').decode().splitlines()[0],'cxx_sha256':digest(cxx),'vectors_per_variant':len(rows),'native_original_cpp':0,'native_reexport_cpp':0,'vm':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'source_wire_roundtrip':0,'prior_route_refusals':0,'native_compiles':0,'negative_refusals':0,'native_syntax_controls':0,'native_ub_controls':0,'mutant_changes_per_route':0,'unexpected':0,'proof':False}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt',ex/'import_csharp_demo.cs',ex/'import_swift_demo.swift',ex/'import_zig_demo.zig']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift','.zig':'zig'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f;out=d/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['old_source_wire_exact']+=1
  for f in sorted(ex.glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert typed(c,'ir',f)==old.stdout,f;report['old_ir_exact']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'):
    assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['old_export_exact']+=1
  for mut in (False,True):
   wd=d/str(mut);wd.mkdir();original=source.replace('y ^= std::int64_t{17}','y |= std::int64_t{17}') if mut else source;f=wd/'source.cpp';f.write_text(original);refusal(b,'import-source',f,'--from','cpp');report['prior_route_refusals']+=1;out=wd/'source.dur';out.write_bytes(typed(c,'import-source',f,'--from','cpp'));assert typed(dur,'import-source',f,'--from','cpp')==out.read_bytes();wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',out));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1;want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   vv,orig=native(cxx,wd/'orig',original,rows,False);report['native_compiles']+=2
   for v in vv:check('native_original_cpp',v)
   vv,gen=native(cxx,wd/'gen',typed(c,'convert',wire,'--to','cpp').decode(),rows,True);report['native_compiles']+=2
   for v in vv:check('native_reexport_cpp',v)
   for args in (('import-source',gen,'--from','cpp'),('import',gen,'--from','cpp','--ir',wire)):
    dst=wd/'no.dur';refusal(c,*args,'--out',dst);assert not dst.exists();report['negative_refusals']+=1
   v=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(x).lower()] for x in a),[])));assert j['outcome']=='returned';x=j['value'];v.append(x['bool'] if 'bool' in x else int(x['int']))
   check('vm',v)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='#include <cstdint>\nnamespace dur_source {std::int64_t probe(std::int64_t x){%s} std::int64_t main(){return probe(std::int64_t{42});}}'
  B='#include <cstdint>\nnamespace dur_source {bool probe(std::int64_t x){%s} std::int64_t main(){return std::int64_t{42};}}'
  bad=[H%body for body in ('return x + std::int64_t{1};','return x / std::int64_t{2};','return -x;','return x << std::int64_t{1};','return std::int64_t{9223372036854775807}+std::int64_t{1};','return std::int64_t{9223372036854775808};','return (-std::int64_t{9223372036854775807}-std::int64_t{1})/-std::int64_t{1};','return 1;','return std::int64_t{01};','return std::int64_t{0x1};','return std::int64_t{x};','return x % std::int64_t{0};','return +x;','return x.foo;','return x[0];','return call(x);','const std::int64_t y=x;y=std::int64_t{1};return y;','std::int64_t y=std::int64_t{1};if(x==std::int64_t{0}){y=std::int64_t{2};}else{y=std::int64_t{3};}return y+std::int64_t{1};','auto y=x;return y;','while(true){return x;}','if(x){return x;}else{return std::int64_t{1};}','return x & true;','return x//hidden\n;','return x','return std::int64_t{4} & true;')]
  bad += [B%body for body in ('return !x;','return x === std::int64_t{0};','return x == true;','return x && true;','return x < true;','return true & false;','return ~true;')]
  bad += [source.replace('std::int64_t a','long a',1),source.replace('namespace dur_source','namespace other'),source.replace('#include <cstdint>','#include <cstdlib>'),source.replace('bits(','switch(',1),source.replace('bits(','__foo(',1),source.replace('bits(','INT64_MAX(',1),source.replace('bits(','class(',1),source+'\n#include <iostream>',source.replace('return exact();','return /* hidden */exact();'),'#include <cstdint>\nnamespace dur_source { std::int64_t main(){ return later(); } std::int64_t later(){return std::int64_t{42};} }']
  for i,s in enumerate(bad):
   f=d/f'bad{i}.cpp';f.write_text(s);dst=d/'no.dur';rr=subprocess.run([c,'typed','import-source',f,'--from','cpp','--out',dst],capture_output=True,timeout=120);assert rr.returncode and not dst.exists() and f.read_text()==s,(i,s,rr.stdout);report['negative_refusals']+=1
  for i,s in enumerate((H%'const std::int64_t y=x;y=std::int64_t{1};return y;',H%'return x',source.replace('bits(','switch(',1),bad[-1],H%'return std::int64_t{9223372036854775808};')):
   wd=d/f'syntax{i}';wd.mkdir();f=wd/'module.cpp';f.write_text(s);dst=d/'no.dur';refusal(c,'import-source',f,'--from','cpp','--out',dst);assert not dst.exists();rr=subprocess.run([cxx,'-std=c++17','-pedantic-errors','-fsyntax-only',f],capture_output=True,timeout=120);assert rr.returncode and b'error:' in rr.stderr,(rr.returncode,rr.stderr);report['negative_refusals']+=1;report['native_syntax_controls']+=1
  # Prove actual dynamic overflow is UB, not a checked-language equivalence.
  wd=d/'ub';wd.mkdir();f=wd/'module.cpp';f.write_text(H%'return x + std::int64_t{9223372036854775807};');refusal(c,'import-source',f,'--from','cpp','--out',d/'no.dur');assert not (d/'no.dur').exists();driver=wd/'driver.cpp';driver.write_text('#include "module.cpp"\n#include <iostream>\nint main(){std::int64_t v;std::cin>>v;std::cout<<dur_source::probe(v);}')
  exe=wd/'ub';invoke(cxx,'-std=c++17','-O0','-fsanitize=undefined','-fno-sanitize-recover=all',driver,'-o',exe);rr=subprocess.run([exe],input=b'1\n',capture_output=True,timeout=120);assert rr.returncode and b'signed integer overflow' in rr.stderr;report['native_ub_controls']=1;report['negative_refusals']+=1
  f=d/'wrong.txt';f.write_text(source);refusal(c,'import-source',f,'--from','cpp','--out',d/'no.dur');assert not (d/'no.dur').exists();report['negative_refusals']+=1
 assert digest(cxx)==report['cxx_sha256'] and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['mutant_changes_per_route']>0;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
