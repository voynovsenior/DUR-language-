#!/usr/bin/env python3
"""Actual pinned Kotlin/JVM checked source-only import, differential not proof."""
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
 if name=='precedence':a,b=args;return ((a|b)&7)^3
 if name=='compare':a,b=args;return (a^b)>0 or a==b
 if name=='inlinejoin':a,b=args;x=a^19;return ((x&b) if b<0 else (x|b))^7
 if name=='flags':a,b=args;return (not a) or b
 if name=='select':f,a,b=args;return a^b if f else a&b
 if name=='mutable':f,x=args;y=x|17 if mut else x^17;y=y^9 if f else y&63;return y^5
 raise AssertionError(name)
def native(kotlinc,java,stdlib,root,source,rows,generated,env):
 root.mkdir();f=root/('Generated.kt' if generated else 'Original.kt');f.write_text(source);drv=root/'Driver.kt';classes=root/'classes';sig={n:tuple(type(v) for v in aa) for n,aa in rows}
 lines=['private fun output(v:Long){println("i64:"+v)}','private fun output(v:Boolean){println("bool:"+v)}']
 if not generated:lines.append('private fun callEntry():Long = main()')
 lines+=['object Driver { @JvmStatic fun main(args:Array<String>){','while(true){val line=readlnOrNull() ?: break; val row=line.split(" "); when(row[0]){']
 for name,types in sig.items():
  lines.append('"'+name+'" -> {')
  for n,t in enumerate(types):lines.append(f'val a{n}:{"Boolean" if t is bool else "Long"}=row[{n+1}].{"toBooleanStrict()" if t is bool else "toLong()"}')
  target='DurProgram.dur_fn_'+name if generated else ('callEntry' if name=='main' else name);lines.append('output('+target+'('+','.join(f'a{n}' for n in range(len(types)))+'))}')
 lines+=['else->error(row[0])','}}}}'];drv.write_text('\n'.join(lines));invoke(kotlinc,'-Werror','-jvm-target','21','-d',classes,f,drv,env=env);data=''.join(n+(' '+' '.join(str(v).lower() for v in a) if a else '')+'\n' for n,a in rows);cp=os.pathsep.join(map(str,(classes,stdlib)));out=[]
 for flags in ([],['-Xint']):
  r=subprocess.run([java,*flags,'-cp',cp,'Driver'],input=data,text=True,capture_output=True,timeout=120,env=env);assert r.returncode==0 and not r.stderr,(r.returncode,r.stderr,r.stdout[:500]);v=[]
  for line in r.stdout.splitlines():
   t,x=line.split(':',1);v.append(int(x) if t=='i64' else x=='true');assert t in ('i64','bool') and (t!='bool' or x in ('true','false'))
  assert len(v)==len(rows);out.append(v)
 return out,f

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','java','kotlinc','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');ap.add_argument('--host-java21',action='store_true');p=ap.parse_args();c,b,dur,java,kotlinc,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.java,p.kotlinc,p.rustc,p.go));kroot=kotlinc.parent.parent;stdlib=kroot/'lib/kotlin-stdlib.jar';checks={kotlinc:'90750c977cc043dd2b05c69dd4e052c10377554925dd5a155e74ef732be28c7d',kroot/'lib/kotlin-compiler.jar':'0885d5546e3a18d8509ae99aaf735decc7b88e0c33fc0287b5f74bc085a7cff5',stdlib:'6558a3d233da56a20934b32159f9db5f86ed5816ef098f78a2c223dc6abb79dd'};assert all(digest(f)==h for f,h in checks.items());assert b'kotlinc-jvm 2.2.21' in subprocess.check_output([kotlinc,'-version'],stderr=subprocess.STDOUT);jroot=java.parent.parent;jfiles=[java,jroot/'lib/modules',jroot/'release'];jfiles.extend(f for f in (jroot/'lib/server/libjvm.so',jroot/'lib/server/libjvm.dylib',jroot/'bin/server/jvm.dll') if f.is_file());assert len(jfiles)==4;observed={f:digest(f) for f in jfiles};ver=subprocess.check_output([java,'-m','jdk.compiler/com.sun.tools.javac.Main','-version'],stderr=subprocess.STDOUT).decode().strip();assert (ver=='javac 21' or ver.startswith('javac 21.')) if p.host_java21 else (ver=='javac 21.0.13.1' and observed[jroot/'lib/modules']=='04c6a3549da9ce4b86d5c84c786709531dec5cb1f28389b719ec64bd75e023ac');env=dict(os.environ,JAVA_HOME=str(jroot));env.pop('JAVA_TOOL_OPTIONS',None);env.pop('_JAVA_OPTIONS',None);env.pop('JDK_JAVA_OPTIONS',None)
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_kotlin_demo.kt').read_text();rng=random.Random(71081);edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(12)];rows=[(n,a) for n in ('bits','precedence','compare','inlinejoin') for a in pairs]+[('select',(f,a,b)) for f in (False,True) for a,b in pairs]+[('mutable',(f,a)) for f in (False,True) for a in edge]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())];report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'kotlinc_version':'2.2.21','kotlin_pins':{str(f.relative_to(kroot)):h for f,h in checks.items()},'java_pin_mode':'host-java21-observed' if p.host_java21 else 'exact-local-debian','java_observed_sha256':{str(f.relative_to(jroot)):h for f,h in observed.items()},'javac_version':ver,'vectors_per_variant':len(rows),'native_original_kotlin':0,'native_reexport_kotlin':0,'vm':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'source_wire_roundtrip':0,'prior_route_refusals':0,'native_compiles':0,'negative_refusals':0,'native_syntax_controls':0,'mutant_changes_per_route':0,'unexpected':0,'proof':False}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java'}.get(f.suffix)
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
   wd=d/str(mut);wd.mkdir();original=source.replace('y=y xor 17L','y=y or 17L') if mut else source;f=wd/'source.kt';f.write_text(original);refusal(b,'import-source',f,'--from','kotlin');report['prior_route_refusals']+=1;out=wd/'source.dur';out.write_bytes(typed(c,'import-source',f,'--from','kotlin'));assert typed(dur,'import-source',f,'--from','kotlin')==out.read_bytes();wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',out));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1;want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   vv,orig=native(kotlinc,java,stdlib,wd/'orig',original,rows,False,env);report['native_compiles']+=1
   for v in vv:check('native_original_kotlin',v)
   vv,gen=native(kotlinc,java,stdlib,wd/'gen',typed(c,'convert',wire,'--to','kotlin').decode(),rows,True,env);report['native_compiles']+=1
   for v in vv:check('native_reexport_kotlin',v)
   for args in (('import-source',gen,'--from','kotlin'),('import',gen,'--from','kotlin','--ir',wire)):
    dst=wd/'no.dur';refusal(c,*args,'--out',dst);assert not dst.exists();report['negative_refusals']+=1
   v=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(x).lower()] for x in a),[])));assert j['outcome']=='returned';x=j['value'];v.append(x['bool'] if 'bool' in x else int(x['int']))
   check('vm',v)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='fun probe(x:Long):Long{%s}\nfun main():Long{return 42L;}';B='fun probe(x:Long):Boolean{%s}\nfun main():Long{return 42L;}'
  bad=[H%body for body in ('return x+1L;','return x/2L;','return -x;','return x shl 1;','return x shr 64;','return x ushr 1;','return 9223372036854775807L+1L;','return -9223372036854775808L;','return (-9223372036854775807L-1L)/-1L;','return (-9223372036854775807L-1L)%-1L;','return 1;','return 01L;','return 1l;','return x ** 2L;','return x--1L;','return\n42L;','return x\n+1L;','return +1L;','return x.inv();','return x[0];','return call(x);','return 0x1L;','val y:Long=x; y=1L; return y;','var y:Long=1L; if (x==0L){ y=2L; } else { y=3L; }; return y+1L;','val y=x;return y;','while(true){return x;}','if(x){return x;}else{return 1L;}','return ~x;','return x as Long;','return x & 1L;','return x | 1L;','return x ^ 1L;','var y:Long=x; y&=1L; return y;','return x xor true;','return x//hidden\n;','return x')]
  bad += [B%body for body in ('return !x;','return x === 0L;','return x !== 0L;','return x == true;','return x && true;','return x < true;','return true and false;')]
  bad += [source.replace('a:Long','a:Int',1),source.replace('a:Long','a:Any',1),source.replace('a:Long','a:Long?',1),source.replace('a:Long','a',1),source.replace('a:Long','a:Long=1L',1),source.replace('fun bits','fun bits<T>',1),source.replace('fun bits(a:Long,b:Long):Long','fun bits(a:Long,b:Long)',1),source.replace('fun bits','fun when',1),'fun main(){return 42L;}','package example\n'+source,'import kotlin.math.*\n'+source,'object O { '+source+' }',source+'\nprintln(main());',source.replace('return exact();','return /* hidden */exact();'),'fun main():Long {val x:Long=2L\n;return x;}']
  for i,s in enumerate(bad):
   f=d/f'bad{i}.kt';f.write_text(s);dst=d/'no.dur';rr=subprocess.run([c,'typed','import-source',f,'--from','kotlin','--out',dst],capture_output=True,timeout=120);assert rr.returncode and not dst.exists() and f.read_text()==s,(i,s,rr.stdout);report['negative_refusals']+=1
  # Exact actual kotlinc disagreement found by independent QA: missing
  # same-line separator after a joined if. Top-level adjacent functions are valid Kotlin.
  for i,s in enumerate(('fun f(a:Long,b:Long):Long { var x:Long=a xor 19L; if (b<0L){x=x and b;} else {x=x or b;} return x xor 7L; }\nfun main():Long{return f(1L,2L);}',)):
   f=d/f'syntax{i}.kt';f.write_text(s);dst=d/'no.dur';refusal(c,'import-source',f,'--from','kotlin','--out',dst);assert not dst.exists();native_bad=subprocess.run([kotlinc,'-jvm-target','21','-d',d/f'badclasses{i}',f],capture_output=True,timeout=120,env=env);assert native_bad.returncode and b'error' in native_bad.stderr,(native_bad.returncode,native_bad.stderr);report['negative_refusals']+=1;report['native_syntax_controls']+=1
  f=d/'wrong.txt';f.write_text(source);refusal(c,'import-source',f,'--from','kotlin','--out',d/'no.dur');assert not (d/'no.dur').exists();report['negative_refusals']+=1
 assert all(digest(f)==h for f,h in checks.items()) and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['mutant_changes_per_route']>0;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
