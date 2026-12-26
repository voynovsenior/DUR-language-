#!/usr/bin/env python3
"""Actual own-project C++17 separate-object Morph execution; finite comparisons."""
import argparse,json,subprocess,tempfile
from pathlib import Path
from acceptance65_project_morph import digest,invoke,typed,refusal,snapshot,make_fixture,vectors
from acceptance79_python_project import cross,cross_vectors,symbol
def literal(v):
    if type(v) is bool:return str(v).lower()
    if v==-(1<<63):return 'std::int64_t{INT64_MIN}'
    return f'std::int64_t{{{"" if v>=0 else "-"}INT64_C({abs(v)})}}'
def compile_units(compiler,source,build):
    build.mkdir()
    units=sorted(source.glob('unit_*.cpp'))
    flags=['-std=c++17','-O1','-Wall','-Wextra','-pedantic-errors','-fsanitize=undefined','-fno-sanitize-recover=all']
    p=subprocess.run([compiler,*flags,'-c',*units],cwd=build,capture_output=True,timeout=90)
    assert p.returncode==0,(p.returncode,p.stderr)
    objects=[build/u.with_suffix('.o').name for u in units];assert all(x.is_file() for x in objects)
    p=subprocess.run([compiler,*flags,'-c',source/'dur_entry.cpp'],cwd=build,capture_output=True,timeout=90)
    assert p.returncode==0,(p.returncode,p.stderr)
    exe=build/'dur-program';p=subprocess.run([compiler,*flags,build/'dur_entry.o',*objects,'-o',exe],capture_output=True,timeout=90)
    assert p.returncode==0,(p.returncode,p.stderr)
    return objects,exe
def execute_vectors(compiler,source,build,objects,rows):
    # A finite own C++ caller, using the public exact-type wrappers. Every
    # vector calls one statically known function; no foreign code is executed.
    text=['#include "dur_project.hpp"','int main() {','std::cout << std::boolalpha;']
    for row in rows:
        expression='dur_genesis::'+symbol(row.name)+'('+','.join(map(literal,row.args))+')'
        text.append('try { auto value='+expression+'; std::cout << (std::is_same_v<decltype(value),bool> ? "bool " : "i64 ") << value << "\\n"; } catch (const dur_genesis::DurTrap& trap) { std::cout << "trap " << trap.category() << "\\n"; }')
    text.append('}')
    driver=build/'vectors.cpp';driver.write_text('\n'.join(text)+'\n')
    exe=build/'vectors';p=subprocess.run([compiler,'-std=c++17','-O0','-pedantic-errors','-fsanitize=undefined','-fno-sanitize-recover=all','-I',source,driver,*objects,'-o',exe],capture_output=True,timeout=90)
    assert p.returncode==0,(p.returncode,p.stderr)
    p=subprocess.run([exe],capture_output=True,timeout=30)
    assert p.returncode==0 and not p.stderr,(p.returncode,p.stderr)
    expect=[('bool '+str(x.result).lower()) if type(x.result) is bool else ('i64 '+str(x.result)) if type(x.result) is int else ('trap '+x.result) for x in rows]
    assert p.stdout.decode().splitlines()==expect
def main():
    a=argparse.ArgumentParser()
    for flag in ('candidate','baseline','dur-cli','cxx'):a.add_argument('--'+flag,type=Path,required=True)
    opt=a.parse_args();c,b,d,cpp=(x.resolve() for x in (opt.candidate,opt.baseline,opt.dur_cli,opt.cxx))
    counts={'compiled_projects':0,'objects':0,'native_observations':0,'vm_observations':0,'old_exports_exact':0,'old_verify_exact':0,'standalone':0,'standalone_traps':0,'regenerations':0,'same_dispatch_exports':0,'prior_route_refused':0,'generated_units':0,'exact_type_compile_fail':0}
    with tempfile.TemporaryDirectory() as td:
        base=Path(td)
        for kind,mut in [('mixed',False),('mixed',True),('generic',False),('single',False),('cross',False)]:
            work=base/(kind+str(mut));work.mkdir();root=work/'source'
            declared=cross(root) if kind=='cross' else make_fixture(root,kind,mut)
            rows=cross_vectors() if kind=='cross' else vectors(kind,mut)
            typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');before=snapshot(root)
            for lang in ('c','rust','go','python','javascript','typescript'):
                old=work/(lang+'-old');new=work/(lang+'-new');args=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into')
                assert typed(b,*args,old)==typed(c,*args,new) and snapshot(old)==snapshot(new);counts['old_exports_exact']+=1
                args=('project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir')
                assert typed(b,*args,old)==typed(c,*args,new);counts['old_verify_exact']+=1
            out=work/'cpp';args=('project','convert',root,'--to','cpp','--lock-sha256',pin,'--into')
            refusal(b,*args,out);assert not out.exists();counts['prior_route_refused']+=1
            receipt=typed(c,*args,out);j=json.loads(receipt);assert j['target']=='cpp' and j['locked'] and not j['executed'] and not j['proof']
            assert receipt==(out/'morph.json').read_bytes() and j['ir_sha256']==digest(root/'project.durir') and j['lock_sha256']==pin
            assert set(x['file'] for x in j['outputs'])|{'morph.json'}==set(snapshot(out)) and all(x['sha256']==digest(out/x['file']) for x in j['outputs'])
            actual={u['source']:set(u['functions']) for u in j['units']}
            assert all(actual[n]==v for n,v in declared.items())
            if kind in ('mixed','generic'):assert actual[None];counts['generated_units']+=1
            repeat=work/'repeat';assert typed(d,*args,repeat)==receipt and snapshot(out)==snapshot(repeat);counts['same_dispatch_exports']+=1
            verify=('project','verify-morph',root,'--to','cpp','--lock-sha256',pin,'--target-dir')
            r=typed(c,*verify,out);assert r==typed(d,*verify,repeat) and json.loads(r)['verified'];counts['regenerations']+=2
            saved=snapshot(out);build=work/'compiled';objects,exe=compile_units(cpp,out,build);counts['compiled_projects']+=1;counts['objects']+=len(objects)+1
            assert invoke(exe)==b'42\n';counts['standalone']+=1
            execute_vectors(cpp,out,build,objects,rows);counts['native_observations']+=len(rows)
            if kind=='mixed' and not mut:
                bad=build/'wrong_type.cpp';bad.write_text('#include "dur_project.hpp"\nint main() { return dur_genesis::dur_fn_sum(1,2); }\n')
                p=subprocess.run([cpp,'-std=c++17','-pedantic-errors','-I',out,'-fsyntax-only',bad],capture_output=True,timeout=30)
                assert p.returncode!=0 and b'deleted' in p.stderr;counts['exact_type_compile_fail']+=1
            for row in rows:
                r=json.loads(typed(c,'run',root/'project.durir','--function',row.name,*sum((['--arg',str(v).lower()] for v in row.args),[])))
                val=r['trap']['kind'] if r['outcome']=='trapped' else r['value']['bool'] if 'bool' in r['value'] else int(r['value']['int'])
                assert type(val)==type(row.result) and val==row.result;counts['vm_observations']+=1
            assert snapshot(out)==saved and snapshot(root)==before
        root=base/'trap';root.mkdir();(root/'dur.project').write_text('DURPROJECT 2\nname trap\nversion 1.0.0\nprofile typed\nentry main.dur\n');(root/'main.dur').write_text('int main(){return 1/0;}')
        typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');out=base/'trap-cpp'
        typed(c,'project','convert',root,'--to','cpp','--lock-sha256',pin,'--into',out)
        objects,exe=compile_units(cpp,out,base/'trap-build');counts['compiled_projects']+=1;counts['objects']+=len(objects)+1
        p=subprocess.run([exe],capture_output=True,timeout=30);assert p.returncode==1 and p.stdout==b'' and p.stderr==b'DUR: arithmetic trap\n';counts['standalone_traps']+=1
    print(json.dumps({'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(d),'cxx_sha256':digest(cpp),'cxx_version':invoke(cpp,'--version').decode().splitlines()[0],'counts':counts,'proof':False,'unexpected':0},indent=2))
if __name__=='__main__':main()
