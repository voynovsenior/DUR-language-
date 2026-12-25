#!/usr/bin/env python3
"""Independent strict Kotlin/JVM Long/Boolean Morph qualification."""
import argparse, hashlib, itertools, json, pathlib, random, subprocess, tempfile
from expected_js_wrapper_delta import expected_export
P=pathlib.Path
MIN=-(1<<63);MAX=(1<<63)-1
class Trap(Exception): pass
def checked(n):
 if not MIN<=n<=MAX:raise Trap('overflow')
 return n
def div(a,b):
 if b==0:raise Trap('division_by_zero')
 if a==MIN and b==-1:raise Trap('overflow')
 q=abs(a)//abs(b)
 return -q if (a<0)!=(b<0) else q
def shift(a,b,left):
 if not 0<=b<=63:raise Trap('invalid_shift')
 return checked(a<<b) if left else a>>b
def calc(name,args,mut):
 try:
  if len(args)==2:a,b=args
  if len(args)==1:a,=args
  if name=='add':v=checked(a+b)
  elif name=='sub':v=checked(a-b)
  elif name=='mul':v=checked(a*b)
  elif name=='divi':v=div(a,b)
  elif name=='remi':v=a-div(a,b)*b
  elif name=='band':v=a&b
  elif name=='bor':v=a|b
  elif name=='bxor':v=a|b if mut else a^b
  elif name=='bnot':v=~a
  elif name=='shl':v=shift(a,b,True)
  elif name=='shr':v=shift(a,b,False)
  elif name=='neg':v=checked(-a)
  elif name in ('eq','beq'):v=a==b
  elif name in ('ne','bne'):v=a!=b
  elif name=='lt':v=a<b
  elif name=='le':v=a<=b
  elif name=='gt':v=a>b
  elif name=='ge':v=a>=b
  elif name=='bnotbool':v=not a
  elif name=='lazyand':v=a and div(1,b)>0
  elif name=='lazyor':v=a or div(1,b)>0
  elif name=='pick':
   flag,a,b=args
   v=checked(a+b) if flag else div(a,b)
  elif name=='eager':v=checked(checked(a+1)+div(1,b))
  elif name=='unused':checked(a+1);v=42
  elif name=='mixed':
   flag,seed=args
   x=seed
   for i in range(-1,2):x^=i
   x=x^13 if flag else x&-9
   for j in range(1,3):x^=j
   v=x
  elif name=='main':v=42
  else:raise AssertionError(name)
  return ['bool',v] if type(v) is bool else ['i64',str(v)]
 except Trap as e:return ['trap',str(e)]
def invoke(*args):return subprocess.check_output(args,timeout=120)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def native_driver(rows):
    signatures={}
    for name,args in rows:
        signature=tuple(type(a) for a in args)
        if name in signatures: assert signatures[name]==signature
        signatures[name]=signature
    lines=['private fun output(v:Long){println("i64:"+v)}',
           'private fun output(v:Boolean){println("bool:"+v)}',
           'object Driver { @JvmStatic fun main(args:Array<String>){',
           'while(true){val line=readlnOrNull() ?: break; val row=line.split(" "); try{when(row[0]){']
    for name,types in signatures.items():
        lines.append('"'+name+'" -> {')
        for n,t in enumerate(types):
            typ='Boolean' if t is bool else 'Long'
            parse='toBooleanStrict()' if t is bool else 'toLong()'
            lines.append(f'val a{n}:{typ}=row[{n+1}].{parse}')
        args=', '.join(f'a{n}' for n in range(len(types)))
        lines.append(f'output(DurProgram.dur_fn_{name}({args}))}}')
    lines.extend(['else->error(row[0])','}}catch(t:DurProgram.DurTrap){println("trap:"+t.kind.name)}}','}}'])
    return '\n'.join(lines)+'\n'

def native_results(java,classes,stdlib,rows,flags):
    import os
    cp=os.pathsep.join(map(str,(classes,stdlib)))
    data=''.join(name+' '+' '.join(str(v).lower() for v in args)+'\n' for name,args in rows)
    raw=subprocess.run([java,*flags,'-cp',cp,'Driver'],input=data,text=True,capture_output=True,timeout=120)
    assert raw.returncode==0 and not raw.stderr,(raw.returncode,raw.stderr)
    results=[]
    for line in raw.stdout.splitlines():
        kind,value=line.split(':',1)
        results.append([kind,value=='true' if kind=='bool' else value])
    return results

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','java','kotlinc'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--host-java21',action='store_true')
 p=ap.parse_args();c,b,java,kotlinc=(q.resolve() for q in (p.candidate,p.baseline,p.java,p.kotlinc))
 kroot=kotlinc.parent.parent
 stdlib=kroot/'lib/kotlin-stdlib.jar'
 checks={kotlinc:'90750c977cc043dd2b05c69dd4e052c10377554925dd5a155e74ef732be28c7d',
         kroot/'lib/kotlin-compiler.jar':'0885d5546e3a18d8509ae99aaf735decc7b88e0c33fc0287b5f74bc085a7cff5',
         stdlib:'6558a3d233da56a20934b32159f9db5f86ed5816ef098f78a2c223dc6abb79dd'}
 assert all(digest(f)==h for f,h in checks.items())
 assert b'kotlinc-jvm 2.2.21' in subprocess.check_output([kotlinc,'-version'],stderr=subprocess.STDOUT)
 jroot=java.parent.parent
 jfiles=[java,jroot/'lib/modules',jroot/'release']
 jvm=[jroot/'lib/server/libjvm.so',jroot/'lib/server/libjvm.dylib',jroot/'bin/server/jvm.dll']
 jfiles.extend(f for f in jvm if f.is_file())
 assert len(jfiles)==4
 observed={f:digest(f) for f in jfiles}
 javac_version=subprocess.check_output([java,'-m','jdk.compiler/com.sun.tools.javac.Main','-version'],stderr=subprocess.STDOUT).decode().strip()
 if p.host_java21: assert javac_version=='javac 21' or javac_version.startswith('javac 21.')
 else:
  assert javac_version=='javac 21.0.13.1'
  assert observed[jroot/'lib/modules']=='04c6a3549da9ce4b86d5c84c786709531dec5cb1f28389b719ec64bd75e023ac'
 root=P(__file__).resolve().parents[3];src=root/'examples/genesis/typed_javascript_demo.dur';text=src.read_text()
 rng=random.Random(53081);edge=[MIN,MIN+1,-64,-1,0,1,2,63,64,MAX-1,MAX]
 pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(24)]
 rows=[(name,args) for name in ('add','sub','mul','divi','remi','band','bor','bxor','shl','shr','eq','ne','lt','le','gt','ge') for args in pairs]
 rows += [(name,(n,)) for name in ('bnot','neg','unused') for n in edge]
 rows += [(name,(a,b)) for name in ('beq','bne') for a,b in itertools.product((False,True),repeat=2)]
 rows += [('bnotbool',(a,)) for a in (False,True)]
 rows += [(name,(a,b)) for name in ('lazyand','lazyor','mixed') for a,b in itertools.product((False,True),edge)]
 rows += [('pick',(a,b,c)) for a in (False,True) for b,c in pairs]
 rows += [('eager',args) for args in pairs]+[('main',())]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),kotlinc_version='2.2.21',kotlinc_implementation_sha256=checks[kroot/'lib/kotlin-compiler.jar'],java_module_sha256=observed[jroot/'lib/modules'],javac_version=javac_version.removeprefix('javac '),java_pin_mode='host-java21-observed' if p.host_java21 else 'exact-local-debian',java_observed_sha256={str(f.relative_to(jroot)):h for f,h in observed.items()},native_compiles=0,compile_fail_cases=0,vectors_per_variant=len(rows),native_kotlin_observations=0,vm_observations=0,legacy_exact_wire=0,legacy_exact_exports=0,expected_js_wrapper_delta=0,negative_import_refusals=0,trap_kinds={})
 previous=[]
 with tempfile.TemporaryDirectory() as work:
  for f in sorted((root/'examples/genesis').glob('typed*.dur')):

   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert invoke(c,'typed','ir',f)==old.stdout,f
   report['legacy_exact_wire']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig'):
    old=invoke(b,'typed','convert',f,'--to',lang)
    expected=expected_export(old,lang,True)
    assert invoke(c,'typed','convert',f,'--to',lang)==expected,(f,lang)
    if expected!=old: report['expected_js_wrapper_delta']+=1
    else: report['legacy_exact_exports']+=1
  for mut in [False,True]:
   d=P(work)/str(int(mut));d.mkdir();f=d/'source.dur';wire=d/'source.durir';target=d/'DurProgram.kt';drv=d/'Driver.kt';classes=d/'classes'
   f.write_text(text.replace('return a^b;','return a|b;',1) if mut else text)
   invoke(c,'typed','ir',f,'--out',wire)
   source_kt=invoke(c,'typed','convert',f,'--to','kotlin')
   assert source_kt==invoke(c,'typed','convert',wire,'--to','kotlin')
   target.write_bytes(source_kt)
   drv.write_text(native_driver(rows))
   invoke(kotlinc,'-Werror','-jvm-target','21','-d',classes,target,drv)
   report['native_compiles']+=1
   want=[calc(name,args,mut) for name,args in rows];previous.append(want)
   for flags in ([],['-Xint']):
    native=native_results(java,classes,stdlib,rows,flags)
    assert native==want,[(i,a,z) for i,(a,z) in enumerate(zip(native,want)) if a!=z][:8]
    report['native_kotlin_observations']+=len(rows)
   for i,expr in enumerate(["val i:Int=2;DurProgram.dur_fn_add(i,3L)","DurProgram.dur_fn_add(2L)","DurProgram.dur_fn_beq(1L,true)","val wrong:Int=DurProgram.dur_fn_main()"]):
    bad=d/f'Bad{i}.kt';bad.write_text(f'fun bad{i}(){{{expr}}}')
    badout=d/f'badout{i}'
    failure=subprocess.run([kotlinc,'-Werror','-jvm-target','21','-classpath',classes,'-d',badout,bad],capture_output=True,timeout=120)
    assert failure.returncode!=0 and b'error:' in failure.stderr
    assert not (badout/f'Bad{i}Kt.class').exists()
    report['compile_fail_cases']+=1
   for (name,args),expected in zip(rows,want):
    raw=json.loads(invoke(c,'typed','run',wire,'--function',name,*sum((['--arg',str(v).lower()] for v in args),[])))
    got=['trap',raw['trap']['kind']] if raw['outcome']=='trapped' else (['bool',raw['value']['bool']] if 'bool' in raw['value'] else ['i64',raw['value']['int']])
    assert got==expected,(name,args,got,expected)
    if got[0]=='trap':report['trap_kinds'][got[1]]=report['trap_kinds'].get(got[1],0)+1
   report['vm_observations']+=len(rows)
   import os
   assert invoke(java,'-cp',os.pathsep.join(map(str,(classes,stdlib))),'DurProgram')==b'42\n'
   for args in [('import-source',target,'--from','kotlin'),('import',target,'--from','kotlin','--ir',wire)]:
    dest=d/'bad.dur'
    rc=subprocess.run([c,'typed',*args,'--out',dest],capture_output=True)
    assert rc.returncode!=0 and not dest.exists();report['negative_import_refusals']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*previous));assert report['intended_mutations']>0
 assert set(report['trap_kinds'])=={'overflow','division_by_zero','invalid_shift'}
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
