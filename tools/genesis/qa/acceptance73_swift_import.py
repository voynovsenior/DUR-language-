#!/usr/bin/env python3
"""Actual pinned Swift source-only import, optimized/unoptimized finite differential."""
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
 if name=='precedence':a,b=args;return (a|(b&7))^3
 if name=='compare':a,b=args;return (a^b)>0 or a==b
 if name=='flags':a,b=args;return (not a) or b
 if name=='choose':f,a,b=args;return a^b if f else a&b
 if name=='mutable':f,x=args;y=x|17 if mut else x^17;y=y^9 if f else y&63;return y^5
 if name=='invert':return ~args[0]
 raise AssertionError(name)
def native(swift,root,source,rows,generated):
 root.mkdir();f=root/('Generated.swift' if generated else 'Original.swift');f.write_text(source);drv=root/'Driver.swift';sig={n:tuple(type(v) for v in aa) for n,aa in rows}
 lines=['func output(_ v:Int64) { print("i64:"+String(v)) }','func output(_ v:Bool) { print("bool:"+String(v)) }']
 if not generated:lines.append('func callEntry() -> Int64 { return main() }')
 lines+=['@main struct Driver { static func main() throws { while let line=readLine() { let row=line.split(separator:" "); switch row[0] {']
 for name,types in sig.items():
  args=', '.join((f'(row[{i+1}]=="true")' if t is bool else f'Int64(row[{i+1}])!') for i,t in enumerate(types));target='try dur_fn_'+name if generated else ('callEntry' if name=='main' else name);lines.append(f'case "{name}": output({target}({args}))')
 lines+=['default: fatalError("unknown function")','} } } }'];drv.write_text('\n'.join(lines)+'\n');data=''.join(n+(' '+' '.join(str(v).lower() for v in a) if a else '')+'\n' for n,a in rows);out=[]
 for opt in ('-Onone','-O'):
  exe=root/('Driver'+opt);invoke(swift,'-parse-as-library','-swift-version','6','-warnings-as-errors','-module-cache-path',root/'cache',*(['-D','DUR_LIBRARY'] if generated else []),opt,f,drv,'-o',exe)
  r=subprocess.run([exe],input=data,text=True,capture_output=True,timeout=120);assert r.returncode==0 and not r.stderr,(r.returncode,r.stderr,r.stdout[:500]);v=[]
  for line in r.stdout.splitlines():
   t,x=line.split(':',1);v.append(int(x) if t=='i64' else x=='true');assert t in ('i64','bool') and (t!='bool' or x in ('true','false'))
  assert len(v)==len(rows);out.append(v)
 return out,f

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','dur-cli','swiftc','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');ap.add_argument('--host-swift6',action='store_true');p=ap.parse_args();c,b,dur,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.dur_cli,p.rustc,p.go));swift=p.swiftc.absolute();root=swift.parent.parent;pins={swift:'9f3f9b90c97f25a4038d4988ba886a794ee735f556cad10b94cbf8d39d4b6ba5',root/'bin/swift-frontend':'5028a44502bcc4d9e0085797fc502322c446bf4108936266a5503fe25e0fbfbc',root/'bin/clang-17':'93c1194cde7368acc5486a9627f46d12f0f410063f21d3964f3dc459c3277f48',root/'lib/swift/linux/libswiftCore.so':'a01acc1b67ce1474487279ca72da8e814929d6f19dc6446020e5a558deb46329'};version=invoke(swift,'--version').decode().strip();assert 'Swift version 6.' in version or 'Swift version 6 ' in version
 if p.host_swift6:observed={str(swift):digest(swift)}
 else:assert 'Swift version 6.2.3' in version and all(digest(f)==h for f,h in pins.items());observed={str(f.relative_to(root)):digest(f) for f in pins}
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_swift_demo.swift').read_text();rng=random.Random(73081);edge=[MIN,MIN+1,-65,-1,0,1,2,63,64,MAX];pairs=list(itertools.product(edge,repeat=2))+[(rng.randint(MIN,MAX),rng.randint(MIN,MAX)) for _ in range(12)];rows=[(n,a) for n in ('bits','precedence','compare') for a in pairs]+[('choose',(f,a,b)) for f in (False,True) for a,b in pairs]+[('mutable',(f,a)) for f in (False,True) for a in edge]+[('invert',(a,)) for a in edge]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())];report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(dur),'swift_version':version,'swift_pin_mode':'host-swift6-observed' if p.host_swift6 else 'exact-official-debian12','tool_sha256':observed,'vectors_per_variant':len(rows),'native_original_swift':0,'native_reexport_swift':0,'vm':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'source_wire_roundtrip':0,'prior_route_refusals':0,'native_compiles':0,'negative_refusals':0,'native_syntax_controls':0,'native_wrap_controls':0,'mutant_changes_per_route':0,'unexpected':0,'proof':False}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'import_typescript_demo.mts',ex/'JavaScalar.java',ex/'import_kotlin_demo.kt',ex/'import_csharp_demo.cs']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs'}.get(f.suffix)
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
   wd=d/str(mut);wd.mkdir();original=source.replace('y ^= Int64(17)','y |= Int64(17)') if mut else source;f=wd/'source.swift';f.write_text(original);refusal(b,'import-source',f,'--from','swift');report['prior_route_refusals']+=1;out=wd/'source.dur';out.write_bytes(typed(c,'import-source',f,'--from','swift'));assert typed(dur,'import-source',f,'--from','swift')==out.read_bytes();wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',out));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1;want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   vv,orig=native(swift,wd/'orig',original,rows,False);report['native_compiles']+=2
   for v in vv:check('native_original_swift',v)
   vv,gen=native(swift,wd/'gen',typed(c,'convert',wire,'--to','swift').decode(),rows,True);report['native_compiles']+=2
   for v in vv:check('native_reexport_swift',v)
   for args in (('import-source',gen,'--from','swift'),('import',gen,'--from','swift','--ir',wire)):
    dst=wd/'no.dur';refusal(c,*args,'--out',dst);assert not dst.exists();report['negative_refusals']+=1
   v=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(x).lower()] for x in a),[])));assert j['outcome']=='returned';x=j['value'];v.append(x['bool'] if 'bool' in x else int(x['int']))
   check('vm',v)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='func probe(_ x: Int64) -> Int64 {%s}\nfunc main() -> Int64 { return Int64(42); }';B='func probe(_ x: Int64) -> Bool {%s}\nfunc main() -> Int64 { return Int64(42); }'
  bad=[H%body for body in ('return x + Int64(1);','return x / Int64(2);','return -x;','return x << Int64(1);','return x >> Int64(64);','return Int64(9223372036854775807) + Int64(1);','return Int64(9223372036854775808);','return (-Int64(9223372036854775807) - Int64(1)) / -Int64(1);','return (-Int64(9223372036854775807) - Int64(1)) % -Int64(1);','return 1;','return Int64(01);','return Int64(0x1);','return Int64(x);','return x &+ Int64(1);','return x+ Int64(1);','return x +Int64(1);','return x+Int64(1);','return - x;','return +Int64(1);','return x.foo;','return x[0];','return call(x);','let y: Int64 = x; y = Int64(1); return y;','var y: Int64 = Int64(1); if (x == Int64(0)) { y = Int64(2); } else { y = Int64(3); }; return y + Int64(1);','let y = x; return y;','val y: Int64 = x; return y;','while true { return x; }','if (x) { return x; } else { return Int64(1); }','return x as Int64;','return x & true;','return x//hidden\n;','return x','return\nx;')]
  bad += [B%body for body in ('return !x;','return x === Int64(0);','return x !== Int64(0);','return x == true;','return x && true;','return x < true;','return true & false;','return ~true;','return x == Int64(1) == true;')]
  bad += [source.replace('a: Int64','a: Int',1),source.replace('a: Int64','a: Any',1),source.replace('a: Int64','a: Int64?',1),source.replace('_ a: Int64','a: Int64',1),source.replace('a: Int64','a: Int64 = Int64(1)',1),source.replace('func bits','func bits<T>',1),source.replace('func bits(_ a: Int64, _ b: Int64) -> Int64','func bits(_ a: Int64, _ b: Int64)',1),'func main() { return Int64(42); }','import Foundation\n'+source,'struct S { '+source+' }',source+'\nprint(main());',source.replace('return exact();','return /* hidden */exact();'),'func main() -> Int64 {let x: Int64 = Int64(2)\n;return x;}']
  for i,s in enumerate(bad):
   f=d/f'bad{i}.swift';f.write_text(s);dst=d/'no.dur';rr=subprocess.run([c,'typed','import-source',f,'--from','swift','--out',dst],capture_output=True,timeout=120);assert rr.returncode and not dst.exists() and f.read_text()==s,(i,s,rr.stdout);report['negative_refusals']+=1
  # Actual Swift syntax rejects these distinct parser-boundary cases.
  for i,s in enumerate(('func f(_ a: Int64, _ b: Int64) -> Int64 { return a+ b; }\nfunc main() -> Int64 { return f(Int64(1), Int64(2)); }','func f(_ a: Bool) -> Bool { return ! a; }\nfunc main() -> Int64 { return Int64(42); }','func f(_ a: Int64) -> Int64 { var x: Int64 = a; if (a < Int64(0)) { x ^= Int64(7); } else { x &= Int64(1); } return x; }\nfunc main() -> Int64 { return f(Int64(1)); }','func f(_ a: Int64) -> Bool { return a == Int64(1) == true; }\nfunc main() -> Int64 { return Int64(42); }','func f() -> Int64 { return Int64(1); } func main() -> Int64 { return f(); }')):
   f=d/f'syntax{i}.swift';f.write_text(s);dst=d/'no.dur';refusal(c,'import-source',f,'--from','swift','--out',dst);assert not dst.exists();rr=subprocess.run([swift,'-module-cache-path',d/'syntax-cache','-typecheck',f],capture_output=True,timeout=120);assert rr.returncode and b'error:' in rr.stderr,(rr.returncode,rr.stderr);report['negative_refusals']+=1;report['native_syntax_controls']+=1
  f=d/'wrap.swift';f.write_text('func wrap(_ x: Int64) -> Int64 { return x &+ Int64(1); }\nfunc main() -> Int64 { return wrap(Int64(9223372036854775807)); }');refusal(c,'import-source',f,'--from','swift','--out',d/'no.dur');assert not (d/'no.dur').exists();driver=d/'WrapDriver.swift';driver.write_text('func entry() -> Int64 { return main() }\n@main struct Driver { static func main() { print(entry()) } }');exe=d/'Wrap';invoke(swift,'-parse-as-library','-swift-version','6','-warnings-as-errors','-module-cache-path',d/'wrap-cache','-O',f,driver,'-o',exe);assert invoke(exe)==b'-9223372036854775808\n';report['native_wrap_controls']+=1;report['negative_refusals']+=1
  f=d/'wrong.txt';f.write_text(source);refusal(c,'import-source',f,'--from','swift','--out',d/'no.dur');assert not (d/'no.dur').exists();report['negative_refusals']+=1
 assert (p.host_swift6 or all(digest(f)==h for f,h in pins.items())) and digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['mutant_changes_per_route']>0;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
