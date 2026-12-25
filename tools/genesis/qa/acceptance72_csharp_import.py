#!/usr/bin/env python3
"""Actual pinned offline Roslyn/CoreCLR import, finite differential not proof."""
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
 if name=='precedence':a,b=args;return a|((b&7)^3)
 if name=='compare':a,b=args;return (a^b)>0 or a==b
 if name=='flags':a,b=args;return (not a) or b
 if name=='choose':f,a,b=args;return a^b if f else a&b
 if name=='mutable':f,x=args;y=x|17 if mut else x^17;y=y^9 if f else y&63;return y^5
 if name=='invert':return ~args[0]
 raise AssertionError(name)
def native(dotnet,common,root,source,rows,generated):
 root.mkdir();f=root/('Generated.cs' if generated else 'Original.cs');f.write_text(source);drv=root/'Driver.cs';sig={n:tuple(type(v) for v in aa) for n,aa in rows}
 lines=['using System; using System.Globalization;','public static class Driver {','static void Output(long v) => Console.WriteLine("i64:"+v.ToString(CultureInfo.InvariantCulture));','static void Output(bool v) => Console.WriteLine("bool:"+(v?"true":"false"));','public static int Main(){ string? line; while((line=Console.ReadLine())!=null){var row=line.Split(\' \'); switch(row[0]) {']
 for name,types in sig.items():
  args=', '.join(('bool.Parse' if t is bool else 'long.Parse')+f'(row[{i+1}])' for i,t in enumerate(types));target='DurProgram.dur_fn_'+name if generated else 'ScalarProgram.'+name;lines.append(f'case "{name}": Output({target}({args})); break;')
 lines+=['default:throw new Exception(row[0]);','}}return 0;}}'];drv.write_text('\n'.join(lines));data=''.join(n+(' '+' '.join(str(v).lower() for v in a) if a else '')+'\n' for n,a in rows);out=[]
 for opt in ('+','-'):
  exe=root/('Driver'+opt+'.dll');exe.with_suffix('.runtimeconfig.json').write_text(json.dumps({'runtimeOptions':{'tfm':'net10.0','framework':{'name':'Microsoft.NETCore.App','version':'10.0.16'}}}));invoke(*common,'-target:exe','-main:Driver','-checked-','-optimize'+opt,'-out:'+str(exe),f,drv)
  r=subprocess.run([dotnet,exe],input=data,text=True,capture_output=True,timeout=120);assert r.returncode==0 and not r.stderr,(r.returncode,r.stderr,r.stdout[:500]);v=[]
  for line in r.stdout.splitlines():
   t,x=line.split(':',1);v.append(int(x) if t=='i64' else x=='true');assert t in ('i64','bool') and (t!='bool' or x in ('true','false'))
  assert len(v)==len(rows);out.append(v)
 return out,f

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','dotnet','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,dur,dotnet,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.dotnet,p.rustc,p.go));root=dotnet.parent;csc=root/'sdk/10.0.405/Roslyn/bincore/csc.dll';runtime=root/'shared/Microsoft.NETCore.App/10.0.16';ref=root/'packs/Microsoft.NETCore.App.Ref/10.0.16/ref/net10.0';pins={dotnet:'288647045e707e5f1bdb1123049f41bbbe676431ecfbcd42fe9ae7a6ec4e9faf',csc:'0136e1d934fb500b2390b3ebf4aaaf0758fcb69fd9ffacd11cabaa3aa16e46b8',runtime/'libcoreclr.so':'c748a894a435e6665ede96cec5e25a4d1ab0be845adf74578ce93cf50c3934a3',runtime/'System.Private.CoreLib.dll':'cf83ea343eff6c46193cfc4dce02480338cb34a620e00e8d47452424d3ae52d8'};assert all(digest(f)==h for f,h in pins.items());assert invoke(dotnet,'--version').strip()==b'10.0.405';refs=sorted(ref.glob('*.dll'));assert refs;common=[dotnet,csc,'-nologo','-noconfig','-nostdlib+','-warnaserror+','-nullable:enable',*['-reference:'+str(f) for f in refs]]
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_csharp_demo.cs').read_text();rng=random.Random(72081);edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(12)];rows=[(n,a) for n in ('bits','precedence','compare') for a in pairs]+[('choose',(f,a,b)) for f in (False,True) for a,b in pairs]+[('mutable',(f,a)) for f in (False,True) for a in edge]+[('invert',(a,)) for a in edge]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())];report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'sdk':'10.0.405','runtime':'10.0.16','tool_sha256':{str(f.relative_to(root)):h for f,h in pins.items()},'vectors_per_variant':len(rows),'native_original_csharp':0,'native_reexport_csharp':0,'vm':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'source_wire_roundtrip':0,'prior_route_refusals':0,'native_compiles':0,'negative_refusals':0,'native_syntax_controls':0,'native_wrap_controls':0,'mutant_changes_per_route':0,'unexpected':0,'proof':False}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin'}.get(f.suffix)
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
   wd=d/str(mut);wd.mkdir();original=source.replace('y^=17L','y|=17L') if mut else source;f=wd/'source.cs';f.write_text(original);refusal(b,'import-source',f,'--from','csharp');report['prior_route_refusals']+=1;out=wd/'source.dur';out.write_bytes(typed(c,'import-source',f,'--from','csharp'));assert typed(dur,'import-source',f,'--from','cs')==out.read_bytes() and typed(c,'import-source',f,'--from','cs')==out.read_bytes();wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',out));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1;want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   vv,orig=native(dotnet,common,wd/'orig',original,rows,False);report['native_compiles']+=2
   for v in vv:check('native_original_csharp',v)
   vv,gen=native(dotnet,common,wd/'gen',typed(c,'convert',wire,'--to','csharp').decode(),rows,True);report['native_compiles']+=2
   for v in vv:check('native_reexport_csharp',v)
   for args in (('import-source',gen,'--from','cs'),('import',gen,'--from','csharp','--ir',wire)):
    dst=wd/'no.dur';refusal(c,*args,'--out',dst);assert not dst.exists();report['negative_refusals']+=1
   v=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(x).lower()] for x in a),[])));assert j['outcome']=='returned';x=j['value'];v.append(x['bool'] if 'bool' in x else int(x['int']))
   check('vm',v)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='public static class ScalarProgram {public static long probe(long x){%s} public static long main(){return 42L;}}';B='public static class ScalarProgram {public static bool probe(long x){%s} public static long main(){return 42L;}}'
  bad=[H%body for body in ('return x+1L;','return x/2L;','return -x;','return x<<1;','return x>>64;','return x>>>1;','return 9223372036854775807L+1L;','return -9223372036854775808L;','return (-9223372036854775807L-1L)/-1L;','return (-9223372036854775807L-1L)%-1L;','return 1;','return 01L;','return 1l;','return x ** 2L;','return x--1L;','return +1L;','return x.ToString();','return x[0];','return call(x);','return 0x1L;','const long y=x; return y;','long y=1L; if (x==0L){ y=2L; } else { y=3L; } return y+1L;','var y=x;return y;','while(true){return x;}','if(x){return x;}else{return 1L;}','return x as long;','return checked(x+1L);','return unchecked(x+1L);','return x & true;','return x//hidden\n;','return x')]
  bad += [B%body for body in ('return !x;','return x === 0L;','return x !== 0L;','return x == true;','return x && true;','return x < true;','return true & false;','return ~true;')]
  bad += [source.replace('long a','int a',1),source.replace('long a','object a',1),source.replace('long a','long? a',1),source.replace('long a','a',1),source.replace('long a','long a=1L',1),source.replace('long bits','long bits<T>',1),source.replace('public static long bits','private static long bits',1),source.replace('public static long bits','public long bits',1),'public static long main(){return 42L;}','namespace Example { '+source+' }','using System;\n'+source,'public class ScalarProgram { public static long main(){return 42L;} }',source+'\npublic static class Extra {}',source.replace('return exact();','return /* hidden */exact();'),'public static class ScalarProgram { public static long ScalarProgram(){return 1L;} public static long main(){return 42L;} }']
  for i,s in enumerate(bad):
   f=d/f'bad{i}.cs';f.write_text(s);dst=d/'no.dur';rr=subprocess.run([c,'typed','import-source',f,'--from','cs','--out',dst],capture_output=True,timeout=120);assert rr.returncode and not dst.exists() and f.read_text()==s,(i,s,rr.stdout);report['negative_refusals']+=1
  for i,s in enumerate(('public static class ScalarProgram { public static long ScalarProgram(){return 1L;} public static long main(){return 42L;} }','public static class ScalarProgram { public static long main(){return 42L} }')):
   f=d/f'syntax{i}.cs';f.write_text(s);dst=d/'no.dur';refusal(c,'import-source',f,'--from','cs','--out',dst);assert not dst.exists();badout=d/f'Bad{i}.dll';rr=subprocess.run([*common,'-target:library','-out:'+str(badout),f],capture_output=True,timeout=120);assert rr.returncode and not badout.exists() and b'error' in rr.stdout+rr.stderr,(rr.returncode,rr.stdout,rr.stderr);report['negative_refusals']+=1;report['native_syntax_controls']+=1
  f=d/'wrap.cs';f.write_text('public static class ScalarProgram { public static long probe(long x){return x+1L;} public static long main(){return probe(9223372036854775807L);} }');refusal(c,'import-source',f,'--from','cs','--out',d/'no.dur');assert not (d/'no.dur').exists();driver=d/'WrapDriver.cs';driver.write_text('public static class Driver { public static void Main(){System.Console.WriteLine(ScalarProgram.main());} }');exe=d/'Wrap.dll';exe.with_suffix('.runtimeconfig.json').write_text(json.dumps({'runtimeOptions':{'tfm':'net10.0','framework':{'name':'Microsoft.NETCore.App','version':'10.0.16'}}}));invoke(*common,'-checked-','-target:exe','-main:Driver','-out:'+str(exe),f,driver);assert invoke(dotnet,exe)==b'-9223372036854775808\n';report['native_wrap_controls']+=1;report['negative_refusals']+=1
  f=d/'wrong.txt';f.write_text(source);refusal(c,'import-source',f,'--from','cs','--out',d/'no.dur');assert not (d/'no.dur').exists();report['negative_refusals']+=1
 assert all(digest(f)==h for f,h in pins.items()) and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['mutant_changes_per_route']>0;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
