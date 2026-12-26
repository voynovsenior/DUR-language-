#!/usr/bin/env python3
"""Actual own strict C++17/UBSan project and independent oracle versus DUR source import."""
import argparse,hashlib,itertools,json,pathlib,subprocess,tempfile
P=pathlib.Path
def digest(x):return hashlib.sha256(x if isinstance(x,bytes) else x.read_bytes()).hexdigest()
def call(exe,*args,ok=True,**kw):
    p=subprocess.run([exe,*map(str,args)],capture_output=True,timeout=90,**kw)
    assert (p.returncode==0)==ok,(p.returncode,p.stdout,p.stderr)
    return p.stdout if ok else p.stderr
def literal(v):
    if v==-(1<<63):return 'std::int64_t{INT64_MIN}'
    return f'std::int64_t{{{"" if v>=0 else "-"}INT64_C({abs(v)})}}'
def native_fixture(cxx,root,build,rows):
    build.mkdir()
    flags=['-std=c++17','-O1','-pedantic-errors','-Wall','-Wextra','-fsanitize=undefined','-fno-sanitize-recover=all']
    sources=sorted(root.glob('*.cpp'))
    call(cxx,*flags,'-c',*sources,cwd=build)
    objects=[build/x.with_suffix('.o').name for x in sources];assert all(x.is_file() for x in objects)
    text=['#include "durproject.hpp"','#include <iostream>','#include <type_traits>','int main() {','std::cout << std::boolalpha;']
    for name,args,_ in rows:
        expression='dur_source::'+name+'('+','.join(map(literal,args))+')'
        text.append('{auto value='+expression+'; std::cout << (std::is_same_v<decltype(value),bool> ? "bool " : "i64 ") << value << "\\n";}')
    text.append('}')
    harness=build/'harness.cpp';harness.write_text('\n'.join(text)+'\n');exe=build/'harness'
    call(cxx,*flags,'-I',root,harness,*objects,'-o',exe)
    result=call(exe)
    return result.decode().splitlines(),len(objects)
def main():
    a=argparse.ArgumentParser()
    for flag in ('candidate','baseline','dur-cli','cxx'):a.add_argument('--'+flag,type=P,required=True)
    opt=a.parse_args();c,b,d,cpp=(x.resolve() for x in (opt.candidate,opt.baseline,opt.dur_cli,opt.cxx))
    counts={'matched':0,'imports':0,'prior_route_refused':0,'negative_syntax':0,'native_compiles':0,'native_objects':0,'native_math_oracle':0,'prior_source_exact':0,'prior_ir_exact':0,'prior_capability_keys_exact':0}
    oldcap=json.loads(call(b,'typed','capabilities'));newcap=json.loads(call(c,'typed','capabilities'));assert newcap==json.loads(call(d,'typed','capabilities'))
    assert set(newcap)-set(oldcap)=={'project_source_import_cpp','nonterminal_branch_loans','shadowed_scalar_loans'} and newcap['shadowed_scalar_loans']=='extends scoped and branch scalar loan profiles with checked lexical shadowing of local owners or aliases; original initializer binding, no reference escapes or reference ABI' and newcap['project_source_import_cpp']=='pinned flat typed C++17 namespace units and exact header prototypes; editable locked DURPROJECT3; no dependencies or execution' and newcap['nonterminal_branch_loans']=='one bounded root loan-containing nonterminal if with lexical arm scope and selected loan-free scalar continuation; no escaping references or reference ABI' and oldcap['project_morph']=='pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17 export; checked artifact, editable target modules, provenance; no dependencies, execution or proof' and newcap['project_morph']=='pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin export; checked artifact, editable target modules, provenance; no dependencies, execution or proof' and oldcap['project_morph_verify']=='regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17 project; exact directory membership and bytes including metadata; read-only, no execution or proof' and newcap['project_morph_verify']=='regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin project; exact directory membership and bytes including metadata; read-only, no execution or proof' and all(newcap[k]==v for k,v in oldcap.items() if k not in ('project_morph','project_morph_verify'))
    counts['prior_capability_keys_exact']=len(oldcap)
    with tempfile.TemporaryDirectory() as td:
        fixtures=P(__file__).resolve().parents[3]/'examples/genesis'
        for f in sorted(list((fixtures/'import').glob('typed*'))+[fixtures/'import_javascript_demo.mjs',fixtures/'import_typescript_demo.mts',fixtures/'JavaScalar.java',fixtures/'import_kotlin_demo.kt',fixtures/'import_csharp_demo.cs',fixtures/'import_swift_demo.swift',fixtures/'import_zig_demo.zig',fixtures/'import_cpp_demo.cpp',fixtures/'import_wat_demo.wat']):
            lang={'.c':'c','.rs':'rust','.py':'python','.go':'go','.mjs':'js','.mts':'ts','.java':'java','.kt':'kotlin','.cs':'cs','.swift':'swift','.zig':'zig','.cpp':'cpp','.wat':'wat'}.get(f.suffix)
            if not lang:continue
            prior=subprocess.run([b,'typed','import-source',f,'--from',lang],capture_output=True,timeout=60)
            if prior.returncode:continue
            current=call(c,'typed','import-source',f,'--from',lang);assert current==prior.stdout;counts['prior_source_exact']+=1
            translation=P(td)/'old.dur';translation.write_bytes(current);assert call(c,'typed','ir',translation)==call(b,'typed','ir',translation);counts['prior_ir_exact']+=1
        root=P(td)/'source';root.mkdir()
        sources={
          'lib.cpp':'#include "durproject.hpp"\nnamespace dur_source {\nstd::int64_t result(std::int64_t a, std::int64_t b) { if (same(a,b)) { return answer(); } else { return pick(false); } }\nstd::int64_t mix(std::int64_t a, std::int64_t b) { return mixbits(a,b); }\nbool compare(std::int64_t a, std::int64_t b) { return same(a,b); }\nstd::int64_t main() { return result(std::int64_t{21},std::int64_t{21}); }\n}\n',
          'logic.cpp':'#include "durproject.hpp"\nnamespace dur_source {\nbool same(std::int64_t a, std::int64_t b) { return a == b; }\nstd::int64_t mixbits(std::int64_t a, std::int64_t b) { return a ^ b; }\n}\n',
          'math.cpp':'#include "durproject.hpp"\nnamespace dur_source {\nstd::int64_t answer() { return std::int64_t{40} + std::int64_t{2}; }\nstd::int64_t pick(bool flag) { if (flag) { return std::int64_t{2}; } else { return std::int64_t{41}; } }\n}\n',
        }
        header='#ifndef DURPROJECT_HPP\n#define DURPROJECT_HPP\n#include <cstdint>\nnamespace dur_source {\nstd::int64_t answer();\nbool compare(std::int64_t a, std::int64_t b);\nstd::int64_t main();\nstd::int64_t mix(std::int64_t a, std::int64_t b);\nstd::int64_t mixbits(std::int64_t a, std::int64_t b);\nstd::int64_t pick(bool flag);\nstd::int64_t result(std::int64_t a, std::int64_t b);\nbool same(std::int64_t a, std::int64_t b);\n}\n#endif\n'
        def write_manifest():
            for n,s in sources.items():(root/n).write_text(s)
            (root/'durproject.hpp').write_text(header)
            manifest=f'CPPSOURCEPROJECT 1\nname cppproject\nversion 1.0.0\nnamespace dur_source\nheader durproject.hpp {digest(root/"durproject.hpp")}\n'
            for n in ('lib.cpp','logic.cpp','math.cpp'):
                manifest+=f'{"entry" if n=="lib.cpp" else "module"} {n} {digest(root/n)}\n'
            (root/'cpp.import').write_text(manifest);return digest(root/'cpp.import')
        pin=write_manifest();snapshot={p.name:digest(p) for p in root.iterdir()}
        args=('typed','project','import-source',root,'--from','cpp','--manifest-sha256',pin,'--into')
        call(b,*args,P(td)/'old',ok=False);counts['prior_route_refused']+=1
        edge=[-(1<<63),-(1<<63)+1,-1,0,1,42,(1<<63)-1]
        rows=[('result',(x,y),42 if x==y else 41) for x,y in itertools.product(edge,repeat=2)]
        rows += [('mix',(x,y),x^y) for x,y in itertools.product(edge,repeat=2)]
        rows += [('compare',(x,y),x==y) for x,y in itertools.product(edge,repeat=2)]
        rows.append(('main',(),42))
        native,objects=native_fixture(cpp,root,P(td)/'native',rows)
        expect=['bool '+str(v).lower() if type(v) is bool else 'i64 '+str(v) for _,_,v in rows]
        assert native==expect;counts['native_compiles']+=1;counts['native_objects']+=objects;counts['native_math_oracle']+=len(rows)
        for cli,folder in ((c,'new'),(d,'new-cli')):
            target=P(td)/folder;j=json.loads(call(cli,*args,target))
            assert j['profile']=='genesis-typed-cpp-project-source-import-v1' and j['source_manifest_sha256']==pin and j['source_header_sha256']==digest(root/'durproject.hpp') and j['source_only'] and not j['executed'] and not j['proof']
            counts['imports']+=1
            assert len(j['source_units'])==3 and digest(target/'project.durir')==j['dur_ir_sha256']
            for row in j['source_units']:
                assert digest(root/row['source'])==row['source_sha256'] and digest(target/row['output'])==row['output_sha256']
            for name,argv,v in rows:
                vm=json.loads(call(cli,'typed','run',target/'project.durir','--function',name,*sum((['--arg',str(x)] for x in argv),[])))
                assert vm['outcome']=='returned' and vm['value']==({'bool':v} if type(v) is bool else {'int':str(v)})
                counts['matched']+=1
            assert {p.name:digest(p) for p in root.iterdir()}==snapshot
        old=sources['lib.cpp']
        # Ordinary unsupported syntax: missing canonical include or definition.
        for n,s in enumerate((old.replace('#include "durproject.hpp"\n',''),old.replace('std::int64_t main() { return result(std::int64_t{21},std::int64_t{21}); }\n',''))):
            sources['lib.cpp']=s;pin=write_manifest();out=P(td)/f'unsupported{n}'
            call(c,'typed','project','import-source',root,'--from','cpp','--manifest-sha256',pin,'--into',out,ok=False)
            assert not out.exists();counts['negative_syntax']+=1
        sources['lib.cpp']=old;header=header.replace('bool compare(std::int64_t a, std::int64_t b);','std::int64_t compare(std::int64_t a, std::int64_t b);');pin=write_manifest()
        out=P(td)/'header-mismatch';call(c,'typed','project','import-source',root,'--from','cpp','--manifest-sha256',pin,'--into',out,ok=False)
        assert not out.exists();counts['negative_syntax']+=1
    print(json.dumps({'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(d),'cxx_sha256':digest(cpp),'cxx_version':call(cpp,'--version').decode().splitlines()[0],'counts':counts,'proof':False,'unexpected':0},indent=2))
if __name__=='__main__':main()
