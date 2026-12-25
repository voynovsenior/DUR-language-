#!/usr/bin/env python3
"""Actual Java21 source-only primitive import qualification, not proof."""
import argparse,hashlib,itertools,json,pathlib,random,subprocess,tempfile,sys
from acceptance61_js_import import oracle,digest,invoke,typed
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS={'compare','flags'}
def native(java,wd,source,rows,generated,flags,classes):
 data=''.join(n+' '+' '.join(str(v).lower() for v in aa)+'\n' for n,aa in rows)
 raw=subprocess.run([java,*flags,'-cp',classes,'Driver'],input=data,text=True,capture_output=True,timeout=120)
 assert raw.returncode==0 and not raw.stderr,(raw.returncode,raw.stderr)
 result=[]
 for line in raw.stdout.splitlines():
  k,v=line.split(':',1);result.append(int(v) if k=='i' else v=='true')
 return result

def compile_native(java,wd,source,rows,generated):
 wd.mkdir(); cls='DurProgram' if generated else 'JavaScalar';f=wd/(cls+'.java');f.write_text(source);drv=wd/'Driver.java';classes=wd/'classes';classes.mkdir();sig={}
 for n,aa in rows:sig[n]=tuple(type(v) for v in aa)
 lines=['import java.io.*;', 'public final class Driver {', 'static void out(long v){System.out.println("i:"+v);}', 'static void out(boolean v){System.out.println("b:"+v);}', 'public static void main(String[] args) throws IOException{BufferedReader in=new BufferedReader(new InputStreamReader(System.in));String line;while((line=in.readLine())!=null){String[] row=line.split(" ");switch(row[0]){']
 for n,ts in sig.items():
  expr=', '.join(('Boolean.parseBoolean' if t is bool else 'Long.parseLong')+f'(row[{i+1}])' for i,t in enumerate(ts));method=('dur_fn_' if generated else '')+n;lines.append(f'case "{n}": out({cls}.{method}({expr}));break;')
 lines+=['default:throw new IllegalArgumentException(row[0]);','}}}}'];drv.write_text('\n'.join(lines));invoke(java,'-m','jdk.compiler/com.sun.tools.javac.Main','-Xlint:all','-Werror','-d',classes,f,drv);return classes

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','java','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');ap.add_argument('--host-java21',action='store_true');p=ap.parse_args();c,b,java,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.java,p.rustc,p.go))
 jroot=java.parent.parent;javac=invoke(java,'-m','jdk.compiler/com.sun.tools.javac.Main','-version').decode().strip();assert javac=='javac 21' or javac.startswith('javac 21.')
 pins={java:'4b384afb65f3d79edb5b8d0a089e7d50073c954e7a0b2775fc4c47ca50355d70',jroot/'lib/modules':'04c6a3549da9ce4b86d5c84c786709531dec5cb1f28389b719ec64bd75e023ac',jroot/'lib/server/libjvm.so':'62f54c53f8befe1cb98609dbca52fd70088f86656ccbcbb8d76328af1b7e6eea',jroot/'release':'7c62f38a96da5ad023e5884844cf1b64b05d01b346065ae234d3b330995a7a11'}
 jvm=[jroot/n for n in ('lib/server/libjvm.so','lib/server/libjvm.dylib','bin/server/jvm.dll') if (jroot/n).is_file()];assert len(jvm)==1
 obs={f:digest(f) for f in (java,jroot/'lib/modules',jroot/'release',jvm[0])};assert p.host_java21 or (javac=='javac 21.0.13.1' and obs==pins)
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'JavaScalar.java').read_text();rng=random.Random(61081);edges=[-(1<<63),-(1<<63)+1,-65,-1,0,1,2,63,64,(1<<63)-1]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(10)];pairs=list(itertools.product(edges[:10],repeat=2))+list(zip(edges[10:],reversed(edges[10:])));rows=[(n,a) for n in ('bits','compare') for a in pairs]+[('select',(f,x,y)) for f in (False,True) for x,y in pairs]+[('mutable',(f,x)) for f in (False,True) for x in edges]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())]
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'javac_version':javac,'java_pin_mode':'host-java21-observed' if p.host_java21 else 'exact-local-debian','java_observed_sha256':{str(f.relative_to(jroot)):h for f,h in obs.items()},'vectors_per_variant':len(rows),'native_original_java':0,'native_reexport_java':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'vm':0,'source_wire_roundtrip':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'negative_refusals':0,'prior_java_refused':0,'native_compiles':0,'expected_mutant_changes_per_route':0}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f;out=d/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['old_source_wire_exact']+=1
  for f in sorted(ex.glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert typed(c,'ir',f)==old.stdout,f;report['old_ir_exact']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp'):
    assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['old_export_exact']+=1
  for mut in (False,True):
   wd=d/str(mut);wd.mkdir();original=source.replace('x ^= 17L','x |= 17L') if mut else source;f=wd/'JavaScalar.java';f.write_text(original);prev=wd/'old.dur';assert subprocess.run([b,'typed','import-source',f,'--from','java','--out',prev],capture_output=True).returncode and not prev.exists();report['prior_java_refused']+=1
   dur=wd/'source.dur';dur.write_bytes(typed(c,'import-source',f,'--from','java'));wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',dur));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1
   want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   for generated in (False,True):
    s=typed(c,'convert',wire,'--to','java').decode() if generated else original;classes=compile_native(java,wd/str(generated),s,rows,generated);report['native_compiles']+=1
    for flags in ([],['-Xint']):check('native_reexport_java' if generated else 'native_original_java',native(java,wd,s,rows,generated,flags,classes))
   for args in (('import-source',wd/'True/DurProgram.java','--from','java'),('import',wd/'True/DurProgram.java','--from','java','--ir',wire)):
    dst=wd/'forbidden.dur';assert subprocess.run([c,'typed',*args,'--out',dst],capture_output=True).returncode and not dst.exists();report['negative_refusals']+=1
   vm=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(v).lower()] for v in a),[])));assert j['outcome']=='returned';v=j['value'];vm.append(v['bool'] if 'bool' in v else int(v['int']))
   check('vm',vm)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='public final class JavaScalar{public static long probe(long x){%s} public static long main(){return 42L;}}';B='public final class JavaScalar{public static boolean probe(long x){%s} public static long main(){return 42L;}}'
  bad=[H%body for body in ('return x+1L;','return x/2L;','return -x;','return x<<1L;','return 2L<<64L;','return 2L<<-1L;','return 9223372036854775807L+1L;','return -9223372036854775808L/-1L;','return -9223372036854775808L%-1L;','return 1;','return 01L;','return x >>> 1L;','return x ** 2L;','return x--1L;','return +1L;','return x.foo;','return x[0];','return call(x);','return 0x1L;','final long y=x; y=1L; return y;','long y=1L; if (x==0L){ y=2L; } else { y=3L; } return y+1L;','int y=1;return y;','while(true){return x;}','if(x){return x;}else{return 1L;}','return ~true;')]
  bad += [B%body for body in ('return !x;','return x === 0L;','return x !== 0L;','return x == true;','return x && true;','return x & 1L == 1L;','return x < true;')]
  bad += [source.replace('public static long bits','public long bits',1),source.replace('public final class','public class',1),source.replace('public static long bits','public static Long bits',1),source.replace('public static long bits(long a,long b)','public static long bits(long a,long a)',1),source.replace('public static long bits','public static long wait',1),source.replace('public static long bits','public static long goto',1),source.replace('public static long bits','public static long final',1),source+' class Extra {}',source.replace('return x;','// \\u000areturn 1L;\nreturn x;',1),source.replace('return x;','return /* hidden */ x;',1),source.replace('return x;','return\x00 x;',1)]
  for i,s in enumerate(bad):
   f=d/'JavaScalar.java';f.write_bytes(s.encode());dst=d/'no.dur';r=subprocess.run([c,'typed','import-source',f,'--from','java','--out',dst],capture_output=True,timeout=120);assert r.returncode and not dst.exists() and f.read_bytes()==s.encode(),(i,s,r.stdout);report['negative_refusals']+=1
  for name in ('wrong.txt','WrongPublicName.java'):
   f=d/name;f.write_text(source);assert subprocess.run([c,'typed','import-source',f,'--from','java','--out',d/'no.dur'],capture_output=True).returncode and not (d/'no.dur').exists();report['negative_refusals']+=1
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['expected_mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['expected_mutant_changes_per_route']>0;report['unexpected']=0;report['proof']=False;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
