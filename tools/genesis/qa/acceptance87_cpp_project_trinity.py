#!/usr/bin/env python3
"""Actual own-project C++17 Trinity: explicit compiler, exact trap categories."""
import argparse,json,subprocess,tempfile
from pathlib import Path
from acceptance65_project_morph import digest,invoke,typed,snapshot,make_fixture
from acceptance67_native_project_trinity import oracle,rows,vectors,call
from acceptance79_python_project import cross
from acceptance80_python_project_trinity import call as python_call
MIN,MAX=-(1<<63),(1<<63)-1
def value(kind,name,args,mut):
    if kind=='cross':
        if name=='main':return 42
        a,b=args;x=a+b if name in ('sum_ops','add_from_ops') else a^b
        return x if MIN<=x<=MAX else 'overflow'
    return oracle(kind,name,args,mut)
def main():
    a=argparse.ArgumentParser()
    for flag in ('candidate','baseline','dur-cli','cxx','cc','python'):a.add_argument('--'+flag,type=Path,required=True)
    opt=a.parse_args();c,b,d,cpp,cc,py=(x.resolve() for x in (opt.candidate,opt.baseline,opt.dur_cli,opt.cxx,opt.cc,opt.python))
    counts={'matched_runs':0,'native_observations':0,'vm_observations':0,'exact_trap_matches':0,'overflow':0,'division_by_zero':0,'invalid_shift':0,'i64':0,'bool':0,'dur_cli_observations':0,'prior_route_refused':0,'prior_exports_exact':0,'prior_verify_exact':0,'prior_native_receipts_exact':0,'prior_python_receipts_exact':0,'negative_vectors':0}
    oldcap=json.loads(typed(b,'capabilities'));newcap=json.loads(typed(c,'capabilities'));assert newcap==json.loads(typed(d,'capabilities')) and set(newcap)-set(oldcap)=={'project_morph_trinity_cpp','generic_static_trait_receiver_chains','project_source_import_cpp','nonterminal_branch_loans','shadowed_scalar_loans'} and newcap['shadowed_scalar_loans']=='extends scoped and branch scalar loan profiles with checked lexical shadowing of local owners or aliases; original initializer binding, no reference escapes or reference ABI' and newcap['nonterminal_branch_loans']=='one bounded root loan-containing nonterminal if with lexical arm scope and selected loan-free scalar continuation; no escaping references or reference ABI' and newcap['project_source_import_cpp']=='pinned flat typed C++17 namespace units and exact header prototypes; editable locked DURPROJECT3; no dependencies or execution' and newcap['generic_static_trait_receiver_chains']=='pure abstract static dispatch through typed immutable root locals and nested Self-returning methods, preserving evaluation order; no arbitrary receiver expressions or dynamic dispatch' and newcap['project_morph_trinity_cpp']=='finite Linux C++17 project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, exact arithmetic trap categories; no sandbox or proof' and oldcap['project_morph']=='pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17 export; checked artifact, editable target modules, provenance; no dependencies, execution or proof' and newcap['project_morph']=='pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin export; checked artifact, editable target modules, provenance; no dependencies, execution or proof' and oldcap['project_morph_verify']=='regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17 project; exact directory membership and bytes including metadata; read-only, no execution or proof' and newcap['project_morph_verify']=='regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin project; exact directory membership and bytes including metadata; read-only, no execution or proof' and all(newcap[k]==v for k,v in oldcap.items() if k not in ('project_morph','project_morph_verify'))
    with tempfile.TemporaryDirectory() as td:
        base=Path(td)
        for kind,mut in [('mixed',False),('mixed',True),('generic',False),('single',False),('cross',False)]:
            work=base/(kind+str(mut));work.mkdir();root=work/'source';cross(root) if kind=='cross' else make_fixture(root,kind,mut)
            if kind=='mixed':
                f=root/'ops.dur';f.write_text(f.read_text()+'\nint shift_left(int a,int b){return a<<b;} int shift_right(int a,int b){return a>>b;} int negate(int a){return -a;} int unused(int a){int ignored=a+1;return 42;}\n')
            typed(b,'project','lock',root);typed(b,'project','build',root);pin=digest(root/'dur.lock');source=snapshot(root);vec=work/'vectors.dvt'
            rs=[('main',()),('add_from_ops',(20,22)),('sum_ops',(MAX,1)),('bit_base',(MIN,MAX)),('call_back',(MIN,MAX)),('call_back',(1,2)),('add_from_ops',(MIN,0))] if kind=='cross' else rows(kind)
            vectors(vec,rs)
            for lang in ('c','rust','go','python','javascript','typescript','cpp'):
                old=work/(lang+'-old');new=work/(lang+'-new');args=('project','convert',root,'--to',lang,'--lock-sha256',pin,'--into')
                assert typed(b,*args,old)==typed(c,*args,new) and snapshot(old)==snapshot(new);counts['prior_exports_exact']+=1
                args=('project','verify-morph',root,'--to',lang,'--lock-sha256',pin,'--target-dir')
                assert typed(b,*args,old)==typed(c,*args,new);counts['prior_verify_exact']+=1
                if kind=='single' and lang=='c':
                    rc,previous=call(b,root,'c',pin,old,vec,cc,digest(cc));rc2,current=call(c,root,'c',pin,new,vec,cc,digest(cc));assert rc==rc2==0 and previous==current;counts['prior_native_receipts_exact']+=1
                if kind=='single' and lang=='python':
                    rc,previous=python_call(b,root,pin,old,vec,py,digest(py));rc2,current=python_call(c,root,pin,new,vec,py,digest(py));assert rc==rc2==0 and previous==current;counts['prior_python_receipts_exact']+=1
            target=work/'cpp-new';before=snapshot(target)
            prior=subprocess.run([b,'typed','project','trinity',root,'--to','cpp','--lock-sha256',pin,'--target-dir',target,'--vectors',vec,'--compiler',cpp,'--compiler-sha256',digest(cpp)],capture_output=True,timeout=60)
            assert prior.returncode and not prior.stdout;counts['prior_route_refused']+=1
            rc,j=call(c,root,'cpp',pin,target,vec,cpp,digest(cpp));assert rc==0,j
            assert j['target']=='cpp' and 'exact overflow' in j['native_trap_contract'] and j['compiler_invoked'] and j['compiler_pin_rechecked'] and j['native_executed'] and j['reason'] is None
            assert j['lock_sha256']==pin and j['ir_sha256']==digest(root/'project.durir') and j['morph_manifest_sha256']==digest(target/'morph.json') and j['vectors_sha256']==digest(vec) and j['compiler_sha256']==digest(cpp) and len(j['native_artifact_sha256'])==64
            assert j['vector_count']==len(rs)==j['matched']==len(j['observations'])
            for i,((n,argv),r) in enumerate(zip(rs,j['observations'])):
                v=value(kind,n,argv,mut);expected=['trap',v] if type(v) is str else ['bool',v] if type(v) is bool else ['i64',str(v)]
                assert r=={'index':i,'function':n,'args':[['bool',x] if type(x) is bool else ['i64',str(x)] for x in argv],'vm':expected,'native':expected,'matched':True},(r,expected)
                key=v if type(v) is str else 'bool' if type(v) is bool else 'i64';counts[key]+=1;counts['exact_trap_matches']+=int(type(v) is str)
            counts['matched_runs']+=1;counts['native_observations']+=len(rs);counts['vm_observations']+=len(rs)
            if kind=='mixed' and not mut:
                rc,other=call(d,root,'cpp',pin,target,vec,cpp,digest(cpp));assert rc==0 and other==j;counts['dur_cli_observations']+=len(rs)
                # Malformed ordinary vector syntax and wrong argument type do
                # not invoke the explicitly pinned compiler.
                for raw in ('DURVECTORS 1\nmain +1\n','DURVECTORS 1\nsum true 1\n'):
                    bad=work/'bad.vectors';bad.write_text(raw);rc,x=call(c,root,'cpp',pin,target,bad,cpp,digest(cpp));assert rc==2 and not x['compiler_invoked'] and not x['native_executed'];counts['negative_vectors']+=1
            assert snapshot(root)==source and snapshot(target)==before
    print(json.dumps({'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(d),'cxx_sha256':digest(cpp),'cxx_version':invoke(cpp,'--version').decode().splitlines()[0],'counts':counts,'old_capabilities_exact':len(oldcap),'proof':False,'unexpected':0},indent=2))
if __name__=='__main__':main()
