#!/usr/bin/env python3
"""Independent actual Node annotated JS source import differential (not a proof)."""
import argparse,hashlib,itertools,json,pathlib,random,subprocess,tempfile,sys
P=pathlib.Path
sys.path.insert(0,str(P(__file__).resolve().parents[1]))
import trinity_ir8 as tr
tr.BOOL_FNS = {"compare","flags"}

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def invoke(*args):return subprocess.check_output(args,timeout=120)
def typed(c,*args):return invoke(c,'typed',*args)
def oracle(n,a,mut):
 if n=='bits':x,y=a;return (~x)^(y&255)
 if n=='select':f,x,y=a;return oracle('bits',(x,y),mut) if f else x|y
 if n=='mutable':f,x=a;x=(x|17) if mut else (x^17);x=x&-9 if f else x|16;return x^3
 if n=='compare':x,y=a;return (x&1)==(y&1) or x<y
 if n=='flags':x,y=a;return (not x)==y
 if n=='exact':return 27
 if n=='main':return 42
 raise AssertionError(n)
def native(node,wd,source,rows,generated):
 # Native original input is a real JS module; driver appended in same lexical scope.
 # Generated output has distinct names, imported as a module to avoid main side effects.
 file=wd/('generated.mjs' if generated else 'native.mjs')
 drv=wd/('reexport-driver.mjs' if generated else 'native.mjs')
 names=sorted({n for n,_ in rows})
 prefix='import { '+','.join('dur_fn_'+n+' as '+n for n in names)+' } from "./generated.mjs";\n' if generated else source+'\n'
 if generated:file.write_text(source)
 dispatch='const f={'+','.join(names)+'};'
 records=[[n,[v if type(v) is bool else str(v) for v in aa]] for n,aa in rows]
 drv.write_text(prefix+dispatch+'\nconst rows='+json.dumps(records)+'; for (const [k,v] of rows){const r=f[k](...v.map(x=>typeof x==="boolean"?x:BigInt(x))); console.log(JSON.stringify(typeof r==="bigint"?{i:r.toString()}:{b:r}));}\n')
 invoke(node,'--check',drv);raw=invoke(node,drv)
 return [int(o['i']) if 'i' in o else o['b'] for o in map(json.loads,raw.splitlines())]

def main():
 ap=argparse.ArgumentParser()
 for a in ('candidate','baseline','node','rustc','go'):ap.add_argument('--'+a,type=P,required=True)
 ap.add_argument('--cc',default='cc');p=ap.parse_args();c,b,node,rustc,go=(q.resolve() for q in (p.candidate,p.baseline,p.node,p.rustc,p.go))
 ex=P(__file__).resolve().parents[3]/'examples/genesis';source=(ex/'import_javascript_demo.mjs').read_text();rng=random.Random(61081)
 edges=[-(1<<63),-(1<<63)+1,-65,-1,0,1,2,63,64,(1<<63)-1]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(10)]
 pairs=list(itertools.product(edges[:10],repeat=2))+list(zip(edges[10:],reversed(edges[10:])))
 rows=[(n,a) for n in ('bits','compare') for a in pairs]+[('select',(f,x,y)) for f in (False,True) for x,y in pairs]+[('mutable',(f,x)) for f in (False,True) for x in edges]+[('flags',a) for a in itertools.product((False,True),repeat=2)]+[('exact',()),('main',())]
 report={'candidate_sha256':digest(c),'baseline_sha256':digest(b),'node_sha256':digest(node),'node_version':invoke(node,'--version').decode().strip(),'vectors_per_variant':len(rows),'native_original_js':0,'native_reexport_js':0,'native_reexport_c':0,'native_reexport_rust':0,'native_reexport_go':0,'native_reexport_python':0,'vm':0,'source_wire_roundtrip':0,'old_source_wire_exact':0,'old_ir_exact':0,'old_export_exact':0,'negative_refusals':0,'prior_js_refused':0,'expected_mutant_changes_per_route':0}
 with tempfile.TemporaryDirectory() as td:
  d=P(td)
  for f in sorted((ex/'import').glob('typed*')):
   lang={'.c':'c','.rs':'rust','.py':'python','.go':'go'}.get(f.suffix)
   if not lang:continue
   old=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=120)
   if old.returncode:continue
   new=typed(c,'import-source',f,'--from',lang);assert new==old.stdout,f
   out=d/'previous.dur';out.write_bytes(new);assert typed(c,'ir',out)==typed(b,'ir',out);report['old_source_wire_exact']+=1
  for f in sorted(ex.glob('typed*.dur')):
   old=subprocess.run([b,'typed','ir',f],capture_output=True,timeout=120)
   if old.returncode:continue
   assert typed(c,'ir',f)==old.stdout,f;report['old_ir_exact']+=1
   for lang in ('c','rust','python','go','javascript','cpp','typescript','java','wat','zig','kotlin','csharp'):
    assert typed(c,'convert',f,'--to',lang)==typed(b,'convert',f,'--to',lang),(f,lang);report['old_export_exact']+=1
  for mut in (False,True):
   wd=d/str(mut);wd.mkdir();original=source.replace('x ^= 17n','x |= 17n') if mut else source;f=wd/'source.mjs';f.write_text(original)
   prev=wd/'old.dur';assert subprocess.run([b,'typed','import-source',f,'--from','js','--out',prev],capture_output=True).returncode and not prev.exists();report['prior_js_refused']+=1
   dur=wd/'source.dur';dur.write_bytes(typed(c,'import-source',f,'--from','javascript'));assert typed(c,'import-source',f,'--from','js')==dur.read_bytes()
   wire=wd/'source.durir';wire.write_bytes(typed(c,'ir',dur));assert typed(c,'ir',wire)==wire.read_bytes();report['source_wire_roundtrip']+=1
   want=[oracle(n,a,mut) for n,a in rows];spec=[tr.Case(n,a,v) for (n,a),v in zip(rows,want)]
   def check(k,v):assert len(v)==len(want) and all(type(a)==type(b) and a==b for a,b in zip(v,want)),(k,[(i,a,b) for i,(a,b) in enumerate(zip(v,want)) if a!=b][:6]);report[k]+=len(want)
   check('native_original_js',native(node,wd,original,rows,False));check('native_reexport_js',native(node,wd,typed(c,'convert',wire,'--to','js').decode(),rows,True))
   for args in (('import-source',wd/'generated.mjs','--from','js'),('import',wd/'generated.mjs','--from','javascript','--ir',wire)):
    dst=wd/'forbidden.dur';r=subprocess.run([c,'typed',*args,'--out',dst],capture_output=True,timeout=120);assert r.returncode and not dst.exists();report['negative_refusals']+=1
   vm=[]
   for n,a in rows:
    j=json.loads(typed(c,'run',wire,'--function',n,*sum((['--arg',str(v).lower()] for v in a),[])));assert j['outcome']=='returned',(n,a,j);v=j['value'];vm.append(v['bool'] if 'bool' in v else int(v['int']))
   check('vm',vm)
   for t in ('c','rust','go','python'):check('native_reexport_'+t,tr.native_results(c,wire,spec,t,p.cc,str(rustc),str(go)))
  # Native syntax/semantics often valid but intentionally outside safe DUR domain.
  H='/** @param {bigint} x @returns {bigint} */ function probe(x){ %s } /** @returns {bigint} */ function main(){return 42n;}'
  B='/** @param {bigint} x @returns {boolean} */ function probe(x){ %s } /** @returns {bigint} */ function main(){return 42n;}'
  bad=[H%body for body in ('return x+1n;','return x/2n;','return -x;','return x<<1n;','return 2n<<64n;','return 2n<<-1n;','return 9223372036854775807n+1n;','return -9223372036854775808n/-1n;','return -9223372036854775808n%-1n;','return 1;','return 01n;','return x >>> 1n;','return x ** 2n;','return x--1n;','return\n42n;','return\r42n;','return // comment\n42n;','return +1n;','return x.foo;','return x[0];','return call(x);','return 0x1n;','/** @type {bigint} */ const y=x; y=1n; return y;','/** @type {bigint} */ let y=1n; if (x===0n){ y=2n; } else { y=3n; } return y+1n;','let y=x;return y;','while(true){return x;}','if(x){return x;}else{return 1n;}','return ~true;')]
  bad += [B%body for body in ('return !x;','return x == 0n;','return x != 0n;','return x === true;','return x && true;','return x & 1n === 1n;','return x < true;')]
  bad += [source.replace('@param {bigint} a','@param {bigint} wrong',1),source.replace('function bits(a,b)','function bits(a,b,a)',1),source.replace('function bits(a,b)','function bits(a=0n,b)',1),'function main(){return 42n;}',source+'\nconsole.log(main());',source.replace('function main()','function eval()',1),source.replace('/** @returns {bigint} */\nfunction main()', '/** @returns {number} */\nfunction main()'), '/** @returns {bigint} // */\n */ function main(){return 42n;}', '/** @returns {bigint} */ function main(){return /* hidden */42n;}']
  for i,s in enumerate(bad):
   f=d/f'bad{i}.mjs';f.write_text(s);dst=d/'no.dur';r=subprocess.run([c,'typed','import-source',f,'--from','js','--out',dst],capture_output=True,timeout=120);assert r.returncode and not dst.exists() and f.read_bytes()==s.encode(),(i,s,r.stdout);report['negative_refusals']+=1
  # Wrong suffix and metadata import must not become accidental aliases.
  f=d/'wrong.txt';f.write_text(source);r=subprocess.run([c,'typed','import-source',f,'--from','js','--out',d/'no.dur'],capture_output=True);assert r.returncode and not (d/'no.dur').exists();report['negative_refusals']+=1
 assert digest(c)==report['candidate_sha256'] and digest(b)==report['baseline_sha256'], 'compiler pin changed during gate'
 report['expected_mutant_changes_per_route']=sum(oracle(n,a,False)!=oracle(n,a,True) for n,a in rows);assert report['expected_mutant_changes_per_route']>0;report['unexpected']=0;report['proof']=False;print(json.dumps(report,indent=2))
if __name__=='__main__':main()
