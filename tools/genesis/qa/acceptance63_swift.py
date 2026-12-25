#!/usr/bin/env python3
"""Independent actual Swift checked Int64/Bool export qualification (not proof)."""
import argparse,hashlib,itertools,json,pathlib,random,subprocess,tempfile
from acceptance59_kotlin import calc,MIN,MAX
P=pathlib.Path

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def invoke(*args):return subprocess.check_output(args,timeout=180)
def driver(rows):
 sig={}
 for n,aa in rows:sig[n]=tuple(type(v) for v in aa)
 lines=['func output(_ v:Int64) { print("i64:"+String(v)) }','func output(_ v:Bool) { print("bool:"+String(v)) }','@main struct Driver { static func main() { while let line=readLine() { let row=line.split(separator:" "); do { switch row[0] {']
 for n,ts in sig.items():
  args=', '.join((f'(row[{i+1}]=="true")' if t is bool else f'Int64(row[{i+1}])!') for i,t in enumerate(ts));lines.append(f'case "{n}": output(try dur_fn_{n}({args}))')
 lines+=['default: fatalError("unknown function")','} } catch let t as DurTrap { print("trap:"+t.rawValue) } catch { fatalError("unexpected error: \\(error)") } } } }'];return '\n'.join(lines)+'\n'
def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','swiftc'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--host-swift6',action='store_true');p=ap.parse_args();c,b=p.candidate.resolve(),p.baseline.resolve();swift=p.swiftc.absolute();root=swift.parent.parent
 pins={swift:'9f3f9b90c97f25a4038d4988ba886a794ee735f556cad10b94cbf8d39d4b6ba5',root/'bin/swift-frontend':'5028a44502bcc4d9e0085797fc502322c446bf4108936266a5503fe25e0fbfbc',root/'bin/clang-17':'93c1194cde7368acc5486a9627f46d12f0f410063f21d3964f3dc459c3277f48',root/'lib/swift/linux/libswiftCore.so':'a01acc1b67ce1474487279ca72da8e814929d6f19dc6446020e5a558deb46329'}
 version=invoke(swift,'--version').decode().strip();assert 'Swift version 6.' in version or 'Swift version 6 ' in version
 if p.host_swift6: observed={str(swift):digest(swift)}
 else:
  assert 'Swift version 6.2.3' in version and all(digest(f)==h for f,h in pins.items());observed={str(f.relative_to(root)):digest(f) for f in pins}
 ex=P(__file__).resolve().parents[3]/'examples/genesis';text=(ex/'typed_javascript_demo.dur').read_text();rng=random.Random(53081);edge=[MIN,MIN+1,-64,-1,0,1,2,63,64,MAX-1,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(24)]
 rows=[(n,a) for n in ('add','sub','mul','divi','remi','band','bor','bxor','shl','shr','eq','ne','lt','le','gt','ge') for a in pairs]
 rows += [(n,(a,)) for n in ('bnot','neg','unused') for a in edge]+[(n,a) for n in ('beq','bne') for a in itertools.product((False,True),repeat=2)]+[('bnotbool',(a,)) for a in (False,True)]+[(n,a) for n in ('lazyand','lazyor','mixed') for a in itertools.product((False,True),edge)]+[('pick',(f,a,b)) for f in (False,True) for a,b in pairs]+[('eager',a) for a in pairs]+[('main',())]
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'swift_version':version,'swift_pin_mode':'host-swift6-observed' if p.host_swift6 else 'exact-official-debian12','tool_sha256':observed,'vectors_per_variant':len(rows),'native_swift_observations':0,'vm_observations':0,'native_compiles':0,'compile_fail_cases':0,'standalone_success':0,'standalone_traps':0,'legacy_exact_wire':0,'legacy_exact_exports':0,'negative_import_refusals':0,'trap_kinds':{}};previous=[]
 for f in sorted(ex.glob('typed*.dur')):
  old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
  if old.returncode:continue
  assert invoke(c,'typed','ir',f)==old.stdout,f;report['legacy_exact_wire']+=1
  for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp'):
   assert invoke(c,'typed','convert',f,'--to',lang)==invoke(b,'typed','convert',f,'--to',lang),(f,lang);report['legacy_exact_exports']+=1
 with tempfile.TemporaryDirectory() as work:
  for mut in (False,True):
   d=P(work)/str(int(mut));d.mkdir();f=d/'source.dur';wire=d/'source.durir';src=d/'DurProgram.swift';drv=d/'Driver.swift';drv.write_text(driver(rows));f.write_text(text.replace('return a^b;','return a|b;',1) if mut else text)
   invoke(c,'typed','ir',f,'--out',wire);source=invoke(c,'typed','convert',f,'--to','swift');assert source==invoke(c,'typed','convert',wire,'--to','swift');src.write_bytes(source)
   args=[swift,'-parse-as-library','-swift-version','6','-warnings-as-errors','-module-cache-path',d/'cache'];want=[calc(n,a,mut) for n,a in rows];previous.append(want)
   for opt in ('-Onone','-O'):
    out=d/('Driver'+opt);invoke(*args,'-D','DUR_LIBRARY',opt,src,drv,'-o',out);report['native_compiles']+=1
    raw=subprocess.run([out],input=''.join(n+' '+' '.join(str(v).lower() for v in a)+'\n' for n,a in rows),text=True,capture_output=True,timeout=120);assert raw.returncode==0 and not raw.stderr,(raw.returncode,raw.stderr)
    actual=[]
    for line in raw.stdout.splitlines():k,v=line.split(':',1);actual.append([k,v=='true' if k=='bool' else v])
    assert actual==want,[(i,a,z) for i,(a,z) in enumerate(zip(actual,want)) if a!=z][:8];report['native_swift_observations']+=len(rows)
   out=d/'DurProgram';invoke(*args,'-O',src,'-o',out);report['native_compiles']+=1;assert invoke(out)==b'42\n';report['standalone_success']+=1
   bad=d/'Bad.swift'
   for i,expr in enumerate(['let x:Int=1; _ = try dur_fn_add(x,2)','_ = try dur_fn_add(1)','_ = try dur_fn_beq(1,true)','let x:Int = try dur_fn_main(); _=x']):
    bad.write_text('func bad() throws { '+expr+' }');r=subprocess.run([*args,'-D','DUR_LIBRARY','-typecheck',src,bad],capture_output=True,timeout=120);assert r.returncode and b'error:' in r.stderr;report['compile_fail_cases']+=1
   for (n,a),expected in zip(rows,want):
    raw=json.loads(invoke(c,'typed','run',wire,'--function',n,*sum((['--arg',str(v).lower()] for v in a),[])));got=['trap',raw['trap']['kind']] if raw['outcome']=='trapped' else (['bool',raw['value']['bool']] if 'bool' in raw['value'] else ['i64',raw['value']['int']]);assert got==expected,(n,a,got,expected)
    if got[0]=='trap':report['trap_kinds'][got[1]]=report['trap_kinds'].get(got[1],0)+1
   report['vm_observations']+=len(rows)
   for a in [('import-source',src,'--from','swift'),('import',src,'--from','swift','--ir',wire)]:
    dest=d/'bad.dur';rc=subprocess.run([c,'typed',*a,'--out',dest],capture_output=True);assert rc.returncode!=0 and not dest.exists();report['negative_import_refusals']+=1
  d=P(work)/'trap';d.mkdir();f=d/'trap.dur';f.write_text('int main(){return 1/0;}');src=d/'Trap.swift';src.write_bytes(invoke(c,'typed','convert',f,'--to','swift'));out=d/'trap';invoke(swift,'-parse-as-library','-swift-version','6','-warnings-as-errors','-module-cache-path',d/'cache',src,'-o',out);report['native_compiles']+=1;r=subprocess.run([out],capture_output=True);assert r.returncode==1 and not r.stdout and r.stderr==b'DUR: arithmetic trap\n';report['standalone_traps']+=1
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['intended_mutations']=sum(a!=b for a,b in zip(*previous));assert report['intended_mutations']>0;assert set(report['trap_kinds'])=={'overflow','division_by_zero','invalid_shift'};report['unexpected']=0;report['proof']=False;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
