"""Own ordinary local TS source project, strict tsc and finite math comparisons."""
import argparse,collections,hashlib,itertools,json,subprocess,tempfile
from pathlib import Path
H=lambda b:hashlib.sha256(b).hexdigest()
def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=60)
def ok(exe,*a):
 p=run(exe,*a);assert p.returncode==0 and not p.stderr,(a,p.stderr);return p.stdout
def snap(root):return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,H(p.read_bytes()) if p.is_file()else None)for p in (root,*root.rglob('*'))}
DRIVER="""import fs from 'node:fs'; import * as m from './durmain.mjs';for(const [f,a,b] of JSON.parse(fs.readFileSync(0,'utf8'))){let x=m[f](BigInt(a),BigInt(b));console.log(JSON.stringify(typeof x==='boolean'?['bool',x]:['i64',String(x)]));}"""
def main(p):
 c,ref=p.candidate.resolve(),p.reference.resolve(); d=p.dur.resolve();node=p.node.resolve();tsc=p.tsc.resolve();counts=collections.Counter();assert subprocess.check_output([node,tsc,'--version']).strip()==b'Version 5.9.3'
 with tempfile.TemporaryDirectory() as td:
  w=Path(td); root=w/'source';root.mkdir()
  files={'durmain.mts':"import { parity } from './durunitlogic.mjs';\nimport { above } from './durunitpred.mjs';\nexport function mix(a: bigint,b: bigint): bigint { if (above(a,b)) { return parity(a,b); } else { return parity(a,a); } }\nexport function cmp(a: bigint,b: bigint): boolean { return above(a,b); }\nexport function main(): bigint { return mix(22n,20n); }\n",'durunitlogic.mts':'export function parity(a: bigint,b: bigint): bigint { return a ^ b; }\n','durunitpred.mts':'export function above(a: bigint,b: bigint): boolean { return a > b; }\n'}
  def manifest():
   for f,data in files.items():(root/f).write_text(data)
   rows=['TYPESCRIPTSOURCEPROJECT 1','name independent','version 1.0.0','modules independent']+[f'{"entry"if x=="durmain.mts"else "module"} {x} {H((root/x).read_bytes())}'for x in files]
   f=root/'typescript.import';f.write_text('\n'.join(rows)+'\n');return H(f.read_bytes())
  pin=manifest();before=snap(root);args=('project','import-source',root,'--from','typescript','--manifest-sha256',pin,'--into');assert run(ref,*args,w/'old').returncode and not (w/'old').exists()
  compiled=w/'compiled';inputs=sorted(root.glob('*.mts'));t=subprocess.run([node,tsc,'--strict','--noEmitOnError','--target','ES2022','--module','NodeNext','--outDir',compiled,*inputs],capture_output=True,timeout=60);assert not t.returncode and not t.stdout and not t.stderr;counts['strict_compiled']+=1
  edge=(-(1<<63),-(1<<63)+1,-7,-1,0,1,7,(1<<63)-2,(1<<63)-1);rows=[];wants=[]
  for a,b in itertools.product(edge,repeat=2):
   for fn in ('mix','cmp'):
    rows.append([fn,str(a),str(b)]);wants.append(['bool',a>b]if fn=='cmp'else ['i64',str(a^b if a>b else 0)])
  native=subprocess.run([node,'--input-type=module','-e',DRIVER],cwd=compiled,input=json.dumps(rows),text=True,capture_output=True,timeout=60);assert not native.returncode and not native.stderr and [json.loads(x)for x in native.stdout.splitlines()]==wants;counts['node_numeric']+=len(rows)
  first=None
  for i,exe in enumerate((c,d)):
   dest=w/f'import{i}';j=json.loads(ok(exe,*args,dest));assert j['source_only'] and not j['executed'] and not j['proof'] and j['source_manifest_sha256']==pin and len(j['source_units'])==3;assert snap(root)==before
   assert H((dest/'project.durir').read_bytes())==j['dur_ir_sha256']
   for row in j['source_units']:assert H((root/row['source']).read_bytes())==row['source_sha256'] and H((dest/row['output']).read_bytes())==row['output_sha256']
   state={f.name:f.read_bytes()for f in dest.iterdir()};assert first is None or state==first;first=state;counts['exact_import']+=1
   for (fn,a,b),want in zip(rows,wants):
    value=json.loads(ok(exe,'run',dest/'project.durir','--function',fn,'--arg',a,'--arg',b))
    assert value['outcome']=='returned' and value['value']=={('bool'if want[0]=='bool'else 'int'):want[1]},(value,want);counts['vm_numeric']+=1
   for args2 in [args,('project','import-source',root,'--from','typescript','--manifest-sha256','0'*64,'--into')]:
    pre=snap(w);result=run(exe,*args2,dest);assert result.returncode and snap(w)==pre;counts['ordinary_refusal']+=1
  old=files['durmain.mts'];files['durmain.mts']=old.replace("import { above } from './durunitpred.mjs';\n",'');badpin=manifest();pre=snap(w);bad=w/'bad';assert run(c,'project','import-source',root,'--from','typescript','--manifest-sha256',badpin,'--into',bad).returncode and not bad.exists() and snap(w)==pre;counts['missing_import_refusal']+=1
 p.report.write_text(json.dumps({'candidate':H(c.read_bytes()),'dur':H(d.read_bytes()),'reference':H(ref.read_bytes()),'tsc':H(tsc.read_bytes()),'counts':counts,'unexpected':0,'proof':False},indent=2)+'\n')
if __name__=='__main__':
 a=argparse.ArgumentParser()
 for n in ('candidate','dur','reference','node','tsc','report'):a.add_argument('--'+n,type=Path,required=True)
 main(a.parse_args())
