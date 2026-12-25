#!/usr/bin/env python3
"""Independent actual strict tsc + Node TypeScript source-only import (not proof)."""
import argparse,hashlib,itertools,json,pathlib,random,subprocess,tempfile,sys
from acceptance61_js_import import oracle,digest,invoke,typed,native as native_js
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS={'compare','flags'}
def run_ts(node,tsc,wd,source,rows,generated):
 wd.mkdir();f=wd/('Generated.mts' if generated else 'Driver.mts');drv=wd/'Driver.mts';out=wd/'out';sig={}
 for n,aa in rows:sig[n]=tuple(type(v) for v in aa)
 if generated:f.write_text(source);prefix='import { '+','.join('dur_fn_'+n+' as '+n for n in sig)+' } from "./Generated.mjs";\n'
 else:prefix=source+'\n'
 records=[[n,[v if type(v) is bool else str(v) for v in aa]] for n,aa in rows]
 lines=[prefix,'const rows:[string,(string|boolean)[]][]='+json.dumps(records)+';', 'function emit(v:bigint|boolean):void {console.log(JSON.stringify(typeof v==="bigint"?{i:v.toString()}:{b:v}));}', 'for (const [k,v] of rows){switch(k){']
 for n,ts in sig.items():
  args=', '.join((f'(v[{i}]===true)' if t is bool else f'BigInt(v[{i}] as string)') for i,t in enumerate(ts));lines.append(f'case "{n}": emit({n}({args}));break;')
 lines+=['default:throw new Error(k);','}}'];drv.write_text('\n'.join(lines));invoke(node,tsc,'--strict','--target','ES2020','--module','NodeNext','--moduleResolution','NodeNext','--noEmitOnError','--outDir',out,drv,*([f] if generated else []));raw=invoke(node,out/'Driver.mjs');return [int(o['i']) if 'i' in o else o['b'] for o in map(json.loads,raw.splitlines())]

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','node','tsc','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,node,tsc,rustc,go=(x.resolve() for x in (p.candidate,p.baseline,p.node,p.tsc,p.rustc,p.go))
 root=tsc.parent.parent;pins={tsc:'8d5fa5bd883fec0979fc2004f1fe1d99aef40570155d550eadc0b03b55513bf0',root/'lib/tsc.js':'2cffde0b8c6760dfb0b5b0382bbb7e00ba6a8b2d981b9205b256a700a481d983',root/'lib/_tsc.js':'e8f349eabd48486bdb2bf9dc1a00c89d58297270c54b745838879e2859194419'};assert all(digest(f)==h for f,h in pins.items());assert invoke(node,tsc,'--version').strip()==b'Version 5.9.3'
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_typescript_demo.mts').read_text();rng=random.Random(61081);edges=[-(1<<63),-(1<<63)+1,-65,-1,0,1,2,63,64,(1<<63)-1]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(10)];pairs=list(itertools.product(edges[:10],repeat=2))+list(zip(edges[10:],reversed(edges[10:])));rows=[(n,a) for n in ('bits','compare') for a in pairs]+[('select',(f,x,y)) for f in (False,True) for x,y in pairs]+[('mutable',(f,x)) for f in (False,True) for x in edges]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())]
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'tsc_version':'5.9.3','tsc_sha256':{str(f.relative_to(root)):digest(f) for f in pins},'node_sha256':digest(node),'node_version':invoke(node,'--version').decode().strip(),'vectors_per_variant':len(rows),'native_original_ts':0,'native_reexport_ts':0,'native_reexport_js':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'vm':0,'source_wire_roundtrip':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'negative_refusals':0,'prior_ts_refused':0,'native_compiles':0,'expected_mutant_changes_per_route':0}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted(list((ex/'import').glob('typed*'))+[ex/'import_javascript_demo.mjs',ex/'JavaScalar.java']):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.java':'java'}.get(f.suffix)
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
   wd=d/str(mut);wd.mkdir();original=source.replace('x ^= 17n','x |= 17n') if mut else source;f=wd/'source.mts';f.write_text(original);prev=wd/'old.dur';assert subprocess.run([b,'typed','import-source',f,'--from','ts','--out',prev],capture_output=True).returncode and not prev.exists();report['prior_ts_refused']+=1
   dur=wd/'source.dur';dur.write_bytes(typed(c,'import-source',f,'--from','typescript'));assert typed(c,'import-source',f,'--from','ts')==dur.read_bytes(); ts=wd/'source.ts';ts.write_text(original);assert typed(c,'import-source',ts,'--from','ts')==dur.read_bytes();wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',dur));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1
   want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   check('native_original_ts',run_ts(node,tsc,wd/'orig',original,rows,False));report['native_compiles']+=1
   check('native_reexport_ts',run_ts(node,tsc,wd/'gen',typed(c,'convert',wire,'--to','ts').decode(),rows,True));report['native_compiles']+=1
   for args in (('import-source',wd/'gen/Generated.mts','--from','ts'),('import',wd/'gen/Generated.mts','--from','typescript','--ir',wire)):
    dst=wd/'forbidden.dur';assert subprocess.run([c,'typed',*args,'--out',dst],capture_output=True).returncode and not dst.exists();report['negative_refusals']+=1
   check('native_reexport_js',native_js(node,wd,typed(c,'convert',wire,'--to','js').decode(),rows,True))
   vm=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(v).lower()] for v in a),[])));assert j['outcome']=='returned';v=j['value'];vm.append(v['bool'] if 'bool' in v else int(v['int']))
   check('vm',vm)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  H='function probe(x:bigint):bigint{%s} function main():bigint{return 42n;}' ;B='function probe(x:bigint):boolean{%s} function main():bigint{return 42n;}'
  bad=[H%body for body in ('return x+1n;','return x/2n;','return -x;','return x<<1n;','return 2n<<64n;','return 2n<<-1n;','return 9223372036854775807n+1n;','return -9223372036854775808n/-1n;','return -9223372036854775808n%-1n;','return 1;','return 01n;','return x >>> 1n;','return x ** 2n;','return x--1n;','return\n42n;','return\r42n;','return // comment\n42n;','return +1n;','return x.foo;','return x[0];','return call(x);','return 0x1n;','const y:bigint=x; y=1n; return y;','let y:bigint=1n; if (x===0n){ y=2n; } else { y=3n; } return y+1n;','let y=x;return y;','while(true){return x;}','if(x){return x;}else{return 1n;}','return ~true;','return x as bigint;')]
  bad += [B%body for body in ('return !x;','return x == 0n;','return x != 0n;','return x === true;','return x && true;','return x & 1n === 1n;','return x < true;')]
  bad += [source.replace('a:bigint','a:number',1),source.replace('a:bigint','a:any',1),source.replace('a:bigint','a:bigint|boolean',1),source.replace('a:bigint','a',1),source.replace('a:bigint','a?:bigint',1),source.replace('a:bigint','a:bigint=1n',1),source.replace('function bits','function bits<T>',1),source.replace('function bits(a:bigint,b:bigint):bigint','function bits(a:bigint,b:bigint)',1),source.replace('function bits','function type',1),'function main(){return 42n;}',source+'\nconsole.log(main());',source.replace('function main():bigint','function main():number',1),'export default function main():bigint{return 42n;}',source.replace('return 42n;','return /* hidden */42n;')]
  for i,s in enumerate(bad):
   f=d/f'bad{i}.mts';f.write_bytes(s.encode());dst=d/'no.dur';r=subprocess.run([c,'typed','import-source',f,'--from','ts','--out',dst],capture_output=True,timeout=120);assert r.returncode and not dst.exists() and f.read_bytes()==s.encode(),(i,s,r.stdout);report['negative_refusals']+=1
  f=d/'wrong.txt';f.write_text(source);assert subprocess.run([c,'typed','import-source',f,'--from','ts','--out',d/'no.dur'],capture_output=True).returncode and not (d/'no.dur').exists();report['negative_refusals']+=1
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'];report['expected_mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['expected_mutant_changes_per_route']>0;report['unexpected']=0;report['proof']=False;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
