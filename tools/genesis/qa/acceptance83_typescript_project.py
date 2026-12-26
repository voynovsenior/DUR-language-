#!/usr/bin/env python3
"""Actual TypeScript strict compile and Node ESM project Morph; finite comparisons."""
import argparse,json,subprocess,tempfile
from pathlib import Path
from acceptance65_project_morph import digest,invoke,typed,refusal,snapshot,make_fixture,vectors
from acceptance79_python_project import cross,cross_vectors,symbol
DRIVER="""
import fs from 'node:fs';
if (process.argv[1] !== 'none') await import('./'+process.argv[1]);
const d = await import('./dur_project_link.mjs');
const { DurTrap } = await import('./dur_runtime.mjs');
for (const row of JSON.parse(fs.readFileSync(0,'utf8'))) {
  try {
    const value = d[row.symbol](...row.args.map(x=>typeof x==='boolean'?x:BigInt(x)));
    if (typeof value !== 'boolean' && typeof value !== 'bigint') throw Error('bad value');
    console.log(JSON.stringify(typeof value === 'boolean' ? ['bool',value] : ['i64',value.toString()]));
  } catch(e) {
    if (!(e instanceof DurTrap)) throw e;
    console.log(JSON.stringify(['trap',e.kind]));
  }
}
"""
def expected(v):
    return ['bool',v] if type(v) is bool else ['i64',str(v)] if type(v) is int else ['trap',v]
def compile_ts(node,tsc,source,out):
    inputs=sorted(source.glob('*.mts'))
    assert inputs and not out.exists()
    p=subprocess.run([node,tsc,'--strict','--noEmitOnError','--target','ES2022','--module','NodeNext','--outDir',out,*inputs],capture_output=True,timeout=60)
    assert p.returncode==0 and not p.stderr and not p.stdout,(p.returncode,p.stdout,p.stderr)
    assert set(x.name for x in out.iterdir())=={x.with_suffix('.mjs').name for x in inputs}
def main():
    a=argparse.ArgumentParser()
    for flag in ('candidate','baseline','dur-cli','node','tsc'):a.add_argument('--'+flag,type=Path,required=True)
    opt=a.parse_args();c,b,d,node,tsc=(x.resolve() for x in (opt.candidate,opt.baseline,opt.dur_cli,opt.node,opt.tsc))
    counts={'compiled_projects':0,'native_observations':0,'unit_first_observations':0,'vm_observations':0,'old_exports_exact':0,'old_verify_exact':0,'standalone':0,'standalone_traps':0,'regenerations':0,'same_dispatch_exports':0,'prior_route_refused':0,'generated_units':0}
    with tempfile.TemporaryDirectory() as td:
        base=Path(td)
        for kind,mut in [('mixed',False),('mixed',True),('generic',False),('single',False),('cross',False)]:
            work=base/(kind+str(mut));work.mkdir();root=work/'source'
            declared=cross(root) if kind=='cross' else make_fixture(root,kind,mut)
            rows=cross_vectors() if kind=='cross' else vectors(kind,mut)
            typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');before=snapshot(root)
            for lang in ('c','rust','go','python','javascript'):
                old=work/(lang+'-old');new=work/(lang+'-new');args=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into')
                assert typed(b,*args,old)==typed(c,*args,new) and snapshot(old)==snapshot(new);counts['old_exports_exact']+=1
                args=('project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir')
                assert typed(b,*args,old)==typed(c,*args,new);counts['old_verify_exact']+=1
            out=work/'ts';args=('project','convert',root,'--to','typescript','--lock-sha256',pin,'--into')
            refusal(b,*args,out);assert not out.exists();counts['prior_route_refused']+=1
            receipt=typed(c,*args,out);j=json.loads(receipt);assert j['target']=='typescript' and j['locked'] and not j['executed'] and not j['proof']
            assert receipt==(out/'morph.json').read_bytes() and j['ir_sha256']==digest(root/'project.durir') and j['lock_sha256']==pin
            assert set(x['file'] for x in j['outputs'])|{'morph.json'}==set(snapshot(out)) and all(x['sha256']==digest(out/x['file']) for x in j['outputs'])
            actual={u['source']:set(u['functions']) for u in j['units']}
            assert all(actual[n]==v for n,v in declared.items())
            if kind in ('mixed','generic'):assert actual[None];counts['generated_units']+=1
            repeat=work/'repeat';assert typed(d,*args,repeat)==receipt and snapshot(out)==snapshot(repeat);counts['same_dispatch_exports']+=1
            verify=('project','verify-morph',root,'--to','typescript','--lock-sha256',pin,'--target-dir')
            r=typed(c,*verify,out);assert r==typed(d,*verify,repeat) and json.loads(r)['verified'];counts['regenerations']+=2
            saved=snapshot(out);compiled=work/'compiled';compile_ts(node,tsc,out,compiled);counts['compiled_projects']+=1;assert invoke(node,compiled/'dur_entry.mjs')==b'42\n';counts['standalone']+=1
            data=json.dumps([{'symbol':symbol(x.name),'args':[x if type(x) is bool else str(x) for x in x.args]} for x in rows])
            first=Path(next((x['output'] for x in j['units'] if x['source']=='lib.dur'),j['units'][0]['output'])).with_suffix('.mjs').name
            want=[expected(x.result) for x in rows]
            for first_unit,key in (('none','native_observations'),(first,'unit_first_observations')):
                p=subprocess.run([node,'--input-type=module','-e',DRIVER,first_unit],cwd=compiled,input=data,text=True,capture_output=True,timeout=60)
                assert p.returncode==0 and not p.stderr,(p.returncode,p.stderr,p.stdout[:150])
                got=[json.loads(line) for line in p.stdout.splitlines()];assert got==want,(kind,got[:5],want[:5]);counts[key]+=len(rows)
            for row in rows:
                r=json.loads(typed(c,'run',root/'project.durir','--function',row.name,*sum((['--arg',str(v).lower()] for v in row.args),[])))
                val=r['trap']['kind'] if r['outcome']=='trapped' else r['value']['bool'] if 'bool' in r['value'] else int(r['value']['int'])
                assert type(val)==type(row.result) and val==row.result;counts['vm_observations']+=1
            assert snapshot(out)==saved and snapshot(root)==before
        root=base/'trap';root.mkdir();(root/'dur.project').write_text('DURPROJECT 2\nname trap\nversion 1.0.0\nprofile typed\nentry main.dur\n');(root/'main.dur').write_text('int main(){return 1/0;}')
        typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');out=base/'trap-ts'
        typed(c,'project','convert',root,'--to','typescript','--lock-sha256',pin,'--into',out)
        compiled=base/'trap-compiled';compile_ts(node,tsc,out,compiled);counts['compiled_projects']+=1
        p=subprocess.run([node,compiled/'dur_entry.mjs'],capture_output=True,timeout=30)
        assert p.returncode==1 and p.stdout==b'' and p.stderr==b'DUR: arithmetic trap\n';counts['standalone_traps']+=1
    print(json.dumps({'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(d),'node_sha256':digest(node),'node_version':invoke(node,'--version').decode().strip(),'tsc_sha256':digest(tsc),'tsc_version':invoke(node,tsc,'--version').decode().strip(),'counts':counts,'proof':False,'unexpected':0},indent=2))
if __name__=='__main__':main()
