#!/usr/bin/env python3
"""Independent exact C# .NET checked scalar export qualification, offline Roslyn."""
import argparse, hashlib, itertools, json, pathlib, random, subprocess, tempfile, os
from acceptance59_kotlin import calc, MIN, MAX
P=pathlib.Path

def invoke(*args):return subprocess.check_output(args,timeout=120)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def driver(rows):
 sig={}
 for n,a in rows:sig[n]=tuple(type(v) for v in a)
 lines=['using System; using System.Globalization;', 'public static class Driver {', 'static void Output(long v) => Console.WriteLine("i64:"+v.ToString(CultureInfo.InvariantCulture));', 'static void Output(bool v) => Console.WriteLine("bool:"+(v?"true":"false"));', 'public static int Main(){ string? line; while((line=Console.ReadLine())!=null){var row=line.Split(\' \'); try { switch(row[0]) {']
 for n,ts in sig.items():
  args=', '.join(('bool.Parse' if t is bool else 'long.Parse')+f'(row[{i+1}])' for i,t in enumerate(ts))
  lines.append(f'case "{n}": Output(DurProgram.dur_fn_{n}({args})); break;')
 lines+=['default: throw new Exception(row[0]);','}} catch(DurProgram.DurTrap t){Console.WriteLine("trap:"+(t.Kind switch { DurProgram.DurError.Overflow=>"overflow",DurProgram.DurError.DivisionByZero=>"division_by_zero",DurProgram.DurError.InvalidShift=>"invalid_shift",_=>throw new Exception()}));}}','return 0;}}']
 return '\n'.join(lines)
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dotnet'):ap.add_argument('--'+a,type=P,required=True)
 p=ap.parse_args();c,b,dotnet=(q.resolve() for q in (p.candidate,p.baseline,p.dotnet))
 root=dotnet.parent; csc=root/'sdk/10.0.405/Roslyn/bincore/csc.dll'; runtime=root/'shared/Microsoft.NETCore.App/10.0.16';ref=root/'packs/Microsoft.NETCore.App.Ref/10.0.16/ref/net10.0'
 pins={dotnet:'288647045e707e5f1bdb1123049f41bbbe676431ecfbcd42fe9ae7a6ec4e9faf',csc:'0136e1d934fb500b2390b3ebf4aaaf0758fcb69fd9ffacd11cabaa3aa16e46b8',runtime/'libcoreclr.so':'c748a894a435e6665ede96cec5e25a4d1ab0be845adf74578ce93cf50c3934a3',runtime/'System.Private.CoreLib.dll':'cf83ea343eff6c46193cfc4dce02480338cb34a620e00e8d47452424d3ae52d8'}
 assert all(digest(f)==h for f,h in pins.items());assert invoke(dotnet,'--version').strip()==b'10.0.405'
 refs=sorted(ref.glob('*.dll'));assert refs
 common=[dotnet,csc,'-nologo','-noconfig','-nostdlib+','-warnaserror+','-nullable:enable',*['-reference:'+str(f) for f in refs]]
 report=dict(candidate_sha256=digest(c),baseline_sha256=digest(b),sdk='10.0.405',runtime='10.0.16',tool_sha256={str(f.relative_to(root)):h for f,h in pins.items()},native_compiles=0,compile_fail_cases=0,exact_argument_refusals=0,native_csharp_observations=0,vm_observations=0,legacy_exact_wire=0,legacy_exact_exports=0,negative_import_refusals=0,trap_kinds={})
 ex=P(__file__).resolve().parents[3]/'examples/genesis'; text=(ex/'typed_javascript_demo.dur').read_text(); rng=random.Random(53081);edge=[MIN,MIN+1,-64,-1,0,1,2,63,64,MAX-1,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(24)]
 rows=[(n,a) for n in ('add','sub','mul','divi','remi','band','bor','bxor','shl','shr','eq','ne','lt','le','gt','ge') for a in pairs]
 rows += [(n,(a,)) for n in ('bnot','neg','unused') for a in edge]+[(n,a) for n in ('beq','bne') for a in itertools.product((False,True),repeat=2)]
 rows += [('bnotbool',(a,)) for a in (False,True)]+[(n,a) for n in ('lazyand','lazyor','mixed') for a in itertools.product((False,True),edge)]+[('pick',(f,a,b)) for f in (False,True) for a,b in pairs]+[('eager',a) for a in pairs]+[('main',())]
 report['vectors_per_variant']=len(rows); previous=[]
 for f in sorted(ex.glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert invoke(c,'typed','ir',f)==old.stdout,f;report['legacy_exact_wire']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin'):
   assert invoke(c,'typed','convert',f,'--to',lang)==invoke(b,'typed','convert',f,'--to',lang),(f,lang);report['legacy_exact_exports']+=1
 with tempfile.TemporaryDirectory() as work:
  for mut in (False,True):
   d=P(work)/str(int(mut));d.mkdir();f=d/'source.dur';wire=d/'source.durir';src=d/'DurProgram.cs';drv=d/'Driver.cs';drv.write_text(driver(rows));f.write_text(text.replace('return a^b;','return a|b;',1) if mut else text)
   invoke(c,'typed','ir',f,'--out',wire);source=invoke(c,'typed','convert',f,'--to','csharp');assert source==invoke(c,'typed','convert',wire,'--to','cs');src.write_bytes(source)
   want=[calc(n,a,mut) for n,a in rows];previous.append(want)
   config={'runtimeOptions':{'tfm':'net10.0','framework':{'name':'Microsoft.NETCore.App','version':'10.0.16'}}}
   for opt in ('+','-'):
    out=d/('Driver'+opt+'.dll');out.with_suffix('.runtimeconfig.json').write_text(json.dumps(config))
    invoke(*common,'-target:exe','-main:Driver','-optimize'+opt,'-out:'+str(out),src,drv);report['native_compiles']+=1
    raw=subprocess.run([dotnet,out],input=''.join(n+' '+' '.join(str(v).lower() for v in a)+'\n' for n,a in rows),text=True,capture_output=True,timeout=120)
    assert raw.returncode==0 and not raw.stderr,raw.stderr
    actual=[]
    for line in raw.stdout.splitlines():
     k,v=line.split(':',1);actual.append([k,v=='true' if k=='bool' else v])
    assert actual==want,[(i,a,z) for i,(a,z) in enumerate(zip(actual,want)) if a!=z][:8];report['native_csharp_observations']+=len(rows)
   out=d/'DurProgram.dll';out.with_suffix('.runtimeconfig.json').write_text(json.dumps(config));invoke(*common,'-target:exe','-out:'+str(out),src);report['native_compiles']+=1;assert invoke(dotnet,out)==b'42\n'
   bad=d/'Bad.cs';bad.write_text('public static class Bad { public static int Main(){int n=0;'+''.join('try { '+e+'; return 1; } catch(System.ArgumentException){n++;}' for e in ('DurProgram.dur_fn_add(1,2L)','DurProgram.dur_fn_add(null,2L)','DurProgram.dur_fn_add(1.0,2L)','DurProgram.dur_fn_beq(1L,true)','DurProgram.dur_fn_add((ulong)1,2L)','DurProgram.dur_fn_add(true,2L)'))+'return n==6?0:2;}}');badout=d/'Bad.dll';badout.with_suffix('.runtimeconfig.json').write_text(json.dumps(config));invoke(*common,'-target:exe','-main:Bad','-out:'+str(badout),src,bad);report['native_compiles']+=1;assert invoke(dotnet,badout)==b'';report['exact_argument_refusals']+=6
   for i,e in enumerate(('DurProgram.dur_fn_add(1L)','int x=DurProgram.dur_fn_main()')):
    bad.write_text('public static class Bad { public static void Test(){'+e+';}}');badout=d/f'No{i}.dll';failure=subprocess.run([*common,'-target:library','-out:'+str(badout),src,bad],capture_output=True);assert failure.returncode!=0 and not badout.exists();report['compile_fail_cases']+=1
   for (n,a),expected in zip(rows,want):
    raw=json.loads(invoke(c,'typed','run',wire,'--function',n,*sum((['--arg',str(v).lower()] for v in a),[])));got=['trap',raw['trap']['kind']] if raw['outcome']=='trapped' else (['bool',raw['value']['bool']] if 'bool' in raw['value'] else ['i64',raw['value']['int']]);assert got==expected,(n,a,got,expected)
    if got[0]=='trap':report['trap_kinds'][got[1]]=report['trap_kinds'].get(got[1],0)+1
   report['vm_observations']+=len(rows)
   for a in [('import-source',src,'--from','csharp'),('import',src,'--from','csharp','--ir',wire)]:
    dest=d/'bad.dur';rc=subprocess.run([c,'typed',*a,'--out',dest],capture_output=True);assert rc.returncode!=0 and not dest.exists();report['negative_import_refusals']+=1
 report['intended_mutations']=sum(a!=b for a,b in zip(*previous));assert report['intended_mutations']>0;assert set(report['trap_kinds'])=={'overflow','division_by_zero','invalid_shift'};print(json.dumps(report,indent=2))
if __name__=='__main__':main()
