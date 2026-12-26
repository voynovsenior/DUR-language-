#!/usr/bin/env python3
"""Actual own JSDoc JavaScript ESM and independent integer oracle vs DUR source-project import."""
import argparse,hashlib,itertools,json,pathlib,subprocess,tempfile
P=pathlib.Path
def digest(x):return hashlib.sha256(x if isinstance(x,bytes) else x.read_bytes()).hexdigest()
def call(exe,*args,ok=True,**kw):
    p=subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60,**kw)
    assert (p.returncode==0)==ok,(p.returncode,p.stdout,p.stderr)
    return p.stdout if ok else p.stderr
DRIVER="""
import * as p from './durmain.mjs';
import fs from 'node:fs';
for (const row of JSON.parse(fs.readFileSync(0,'utf8'))) {
 const v=p[row[0]](...row[1].map(BigInt));
 console.log(JSON.stringify(typeof v==='boolean'?['bool',v]:['i64',v.toString()]));
}
"""
def main():
    a=argparse.ArgumentParser()
    for flag in ('candidate','baseline','dur-cli','node'):a.add_argument('--'+flag,type=P,required=True)
    opt=a.parse_args();c,b,d,node=(x.resolve() for x in (opt.candidate,opt.baseline,opt.dur_cli,opt.node))
    counts={'matched':0,'imports':0,'prior_route_refused':0,'negative_syntax':0,'native_syntax_checks':0,'native_math_oracle':0,'closed_module_refusals':0,'prior_source_exact':0,'prior_ir_exact':0,'prior_capability_keys_exact':0,'prior_project_receipts_exact':0}
    oldcap=json.loads(call(b,'typed','capabilities'))
    newcap=json.loads(call(c,'typed','capabilities'))
    assert newcap==json.loads(call(d,'typed','capabilities'))
    assert set(newcap)-set(oldcap)=={'project_source_import_javascript','static_trait_defaults','generic_static_trait_dispatch','generic_static_trait_receiver_chains','project_morph_trinity_cpp','project_source_import_cpp','nonterminal_branch_loans','shadowed_scalar_loans'} and newcap['shadowed_scalar_loans']=='extends scoped and branch scalar loan profiles with checked lexical shadowing of local owners or aliases; original initializer binding, no reference escapes or reference ABI' and newcap['nonterminal_branch_loans']=='one bounded root loan-containing nonterminal if with lexical arm scope and selected loan-free scalar continuation; no escaping references or reference ABI' and newcap['project_source_import_cpp']=='pinned flat typed C++17 namespace units and exact header prototypes; editable locked DURPROJECT3; no dependencies or execution' and newcap['generic_static_trait_receiver_chains']=='pure abstract static dispatch through typed immutable root locals and nested Self-returning methods, preserving evaluation order; no arbitrary receiver expressions or dynamic dispatch' and newcap['project_morph_trinity_cpp']=='finite Linux C++17 project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, exact arithmetic trap categories; no sandbox or proof' and newcap['static_trait_defaults']=='pure bounded static scalar value defaults instantiating each declared Bool/i64 receiver; original frontend rechecks even overridden bodies; no dynamic dispatch or aggregate receivers' and newcap['generic_static_trait_dispatch']=='explicit scalar generic specialization with direct named generic input receivers and direct pure static trait bounds; concrete static erasure; no dynamic dispatch, projections or aggregate types' and oldcap['project_morph']=='pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript export; checked artifact, editable target modules, provenance; no dependencies, execution or proof' and newcap['project_morph']=='pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin export; checked artifact, editable target modules, provenance; no dependencies, execution or proof' and oldcap['project_morph_verify']=='regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript project; exact directory membership and bytes including metadata; read-only, no execution or proof' and newcap['project_morph_verify']=='regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin project; exact directory membership and bytes including metadata; read-only, no execution or proof' and all(newcap[k]==v for k,v in oldcap.items() if k not in ('project_morph','project_morph_verify'))
    counts['prior_capability_keys_exact']=len(oldcap)
    with tempfile.TemporaryDirectory() as td:
        fixtures=P(__file__).resolve().parents[3]/'examples/genesis'
        for f in sorted(list((fixtures/'import').glob('typed*'))+[fixtures/'import_javascript_demo.mjs',fixtures/'import_typescript_demo.mts',fixtures/'JavaScalar.java',fixtures/'import_kotlin_demo.kt',fixtures/'import_csharp_demo.cs',fixtures/'import_swift_demo.swift',fixtures/'import_zig_demo.zig',fixtures/'import_cpp_demo.cpp',fixtures/'import_wat_demo.wat']):
            lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift','.zig':'zig','.cpp':'cpp','.wat':'wat'}.get(f.suffix)
            if not lang:continue
            prior=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=60)
            if prior.returncode:continue
            current=call(c,'typed','import-source',f,'--from',lang)
            assert current==prior.stdout;counts['prior_source_exact']+=1
            translation=P(td)/'old.dur';translation.write_bytes(current)
            assert call(c,'typed','ir',translation)==call(b,'typed','ir',translation);counts['prior_ir_exact']+=1
        # Compare prior Python and TypeScript project source receipts and exact generated bytes.
        project_fixtures={
            'python':('PYTHONSOURCEPROJECT','py','from durunitmath import answer\n\ndef main() -> int:\n    return answer()\n','def answer() -> int:\n    return 40 + 2\n'),
            'typescript':('TYPESCRIPTSOURCEPROJECT','mts',"import { answer } from './durunitmath.mjs';\nexport function main(): bigint { return answer(); }\n","export function answer(): bigint { return 40n + 2n; }\n"),
        }
        for lang,(magic,ext,entry,module) in project_fixtures.items():
            src=P(td)/(lang+'-prior');src.mkdir()
            mainfile=src/f'durmain.{ext}';modfile=src/f'durunitmath.{ext}'
            mainfile.write_text(entry);modfile.write_text(module)
            manifest=src/f'{lang}.import'
            manifest.write_text(f'{magic} 1\nname prior\nversion 1.0.0\nmodules independent\nentry {mainfile.name} {digest(mainfile)}\nmodule {modfile.name} {digest(modfile)}\n')
            args=('typed','project','import-source',src,'--from',lang,'--manifest-sha256',digest(manifest),'--into')
            old=P(td)/(lang+'-out-old');new=P(td)/(lang+'-out-new')
            assert call(b,*args,old)==call(c,*args,new)
            assert {x.name:digest(x) for x in old.iterdir()}=={x.name:digest(x) for x in new.iterdir()}
            counts['prior_project_receipts_exact']+=1
        root=P(td)/'source';root.mkdir()
        sources={
          'durmain.mjs':"import { same, xor } from './durunitlogic.mjs';\nimport { answer, pick } from './durunitmath.mjs';\n/** @param {bigint} a @param {bigint} b @returns {bigint} */ export function result(a,b) { if (same(a,b)) { return answer(); } else { return pick(false); } }\n/** @param {bigint} a @param {bigint} b @returns {bigint} */ export function mix(a,b) { return xor(a,b); }\n/** @param {bigint} a @param {bigint} b @returns {boolean} */ export function compare(a,b) { return same(a,b); }\n/** @returns {bigint} */ export function main() { return result(21n,21n); }\n",
          'durunitlogic.mjs':"/** @param {bigint} a @param {bigint} b @returns {boolean} */ export function same(a,b) { return a === b; }\n/** @param {bigint} a @param {bigint} b @returns {bigint} */ export function xor(a,b) { return a ^ b; }\n",
          'durunitmath.mjs':"/** @returns {bigint} */ export function answer() { return 40n + 2n; }\n/** @param {boolean} flag @returns {bigint} */ export function pick(flag) { if (flag) { return 2n; } else { return 41n; } }\n",
        }
        def write_manifest():
            for n,s in sources.items():(root/n).write_text(s)
            manifest='JAVASCRIPTSOURCEPROJECT 1\nname jsproject\nversion 1.0.0\nmodules independent\n'
            for n in ('durmain.mjs','durunitlogic.mjs','durunitmath.mjs'):
                manifest+=f'{"entry" if n=="durmain.mjs" else "module"} {n} {digest(root/n)}\n'
            (root/'javascript.import').write_text(manifest)
            return digest(root/'javascript.import')
        pin=write_manifest();snapshot={p.name:digest(p) for p in root.iterdir()}
        args=('typed','project','import-source',root,'--from','javascript','--manifest-sha256',pin,'--into')
        call(b,*args,P(td)/'old',ok=False);counts['prior_route_refused']+=1
        for unit in sorted(root.glob('*.mjs')):
            call(node,'--check',unit)
            counts['native_syntax_checks']+=1
        edge=[-(1<<63),-(1<<63)+1,-1,0,1,42,(1<<63)-1]
        rows=[('result',(x,y),42 if x==y else 41) for x,y in itertools.product(edge,repeat=2)]
        rows += [('mix',(x,y),x^y) for x,y in itertools.product(edge,repeat=2)]
        rows += [('compare',(x,y),x==y) for x,y in itertools.product(edge,repeat=2)]
        rows.append(('main',(),42))
        data=json.dumps([[name,[str(x) for x in argv]] for name,argv,_ in rows]).encode()
        raw=call(node,'--input-type=module','-e',DRIVER,cwd=root,input=data)
        native=[json.loads(line) for line in raw.splitlines()]
        expected=[['bool',value] if type(value) is bool else ['i64',str(value)] for _,_,value in rows]
        assert native==expected;counts['native_math_oracle']+=len(expected)
        for cli,folder in ((c,'new'),(d,'new-cli')):
            target=P(td)/folder;j=json.loads(call(cli,*args,target))
            assert j['profile']=='genesis-typed-javascript-project-source-import-v1' and j['source_manifest_sha256']==pin and j['source_only'] and not j['executed'] and not j['proof']
            counts['imports']+=1
            assert len(j['source_units'])==3 and digest(target/'project.durir')==j['dur_ir_sha256']
            for row in j['source_units']:
                assert digest(root/row['source'])==row['source_sha256'] and digest(target/row['output'])==row['output_sha256']
            for (name,argv,_),value in zip(rows,expected):
                vm=json.loads(call(cli,'typed','run',target/'project.durir','--function',name,*sum((['--arg',str(v)] for v in argv),[])))
                assert vm['outcome']=='returned' and vm['value']=={('bool' if value[0]=='bool' else 'int'):value[1]}
                counts['matched']+=1
            assert {p.name:digest(p) for p in root.iterdir()}==snapshot
        old=sources['durmain.mjs']
        # Unsupported ordinary syntax: missing exact import row and alias form.
        for n,s in enumerate((old.replace("import { same, xor } from './durunitlogic.mjs';\n",''),old.replace('same, xor','same as same, xor'))):
            sources['durmain.mjs']=s;pin=write_manifest();out=P(td)/f'unsupported{n}'
            call(c,'typed','project','import-source',root,'--from','javascript','--manifest-sha256',pin,'--into',out,ok=False)
            assert not out.exists();counts['negative_syntax']+=1
        sources['durmain.mjs']=old
        sources['durunitlogic.mjs']=sources['durunitlogic.mjs'].replace('return a ^ b;', 'return answer();')
        pin=write_manifest();out=P(td)/'missing-helper-import'
        call(c,'typed','project','import-source',root,'--from','javascript','--manifest-sha256',pin,'--into',out,ok=False)
        assert not out.exists();counts['closed_module_refusals']+=1
    print(json.dumps({'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(d),'node_sha256':digest(node),'node_version':call(node,'--version').decode().strip(),'counts':counts,'proof':False,'unexpected':0},indent=2))
if __name__=='__main__':main()
