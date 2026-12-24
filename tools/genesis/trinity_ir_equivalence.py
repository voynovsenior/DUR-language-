#!/usr/bin/env python3
"""Independent finite witnesses for Sentinel L4 restricted scalar equivalence."""
import argparse
from dataclasses import dataclass
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import trinity as t
import trinity_ir4 as ir4
import trinity_ir5 as ir5
import trinity_ir6 as ir6
import trinity_ir7 as ir7
import trinity_vm as tv

# These expressions are independently evaluated, never reconstructed from the
# checker's normalization result. Both original and proposed rewrite are
# actually lowered by the trusted compiler and executed on a bounded corpus.
EDGES=(t.MIN,t.MAX,-1,0,1,63,64)
CHILDREN={
    'arg':'x',
    'div':('/','x','y'),
    'shift':('<<','x','y'),
    'ordered':('+',('+','x',1),('/',1,'y')),
}
RULES={
    'addright':lambda x:('+',x,0),
    'addleft':lambda x:('+',0,x),
    'subzero':lambda x:('-',x,0),
    'mulright':lambda x:('*',x,1),
    'mulleft':lambda x:('*',1,x),
    'divone':lambda x:('/',x,1),
    'andright':lambda x:('&',x,-1),
    'andleft':lambda x:('&',-1,x),
    'orright':lambda x:('|',x,0),
    'orleft':lambda x:('|',0,x),
    'xorright':lambda x:('^',x,0),
    'xorleft':lambda x:('^',0,x),
    'shlzero':lambda x:('<<',x,0),
    'shrzero':lambda x:('>>',x,0),
}


@dataclass(frozen=True)
class Pair:
    name:str
    before:object
    after:object
    proved:bool


def pairs():
    positive=[Pair(rule+child,wrap(expr),expr,True)
              for rule,wrap in RULES.items() for child,expr in CHILDREN.items()]
    negative=[
        Pair('eraseproduct',('*',('/','x','y'),0),0,False),
        Pair('erasesubtract',('-',('+','x',1),('+','x',1)),0,False),
        Pair('zerodivide',('/',0,'x'),0,False),
        Pair('swaptraporder',('+',('+','x',1),('/',1,'y')),('+',('/',1,'y'),('+','x',1)),False),
        Pair('reassociate',('+',('+','x',1),-1),'x',False),
        Pair('invalidshift',('<<','x',64),'x',False),
        Pair('differentconstant',('+','x',2),('+','x',3),False),
        # Deliberately conservative refusals, even if the bounded observations
        # happen to agree: the checker has no commutation or annihilation rule.
        Pair('unsupportedcommute',('+','x',1),('+',1,'x'),False),
        Pair('unsupportedzero',('&','x',0),0,False),
    ]
    return positive+negative


def evaluate(expr,env):
    if type(expr) is int:return expr
    if isinstance(expr,str):return env[expr]
    op,*parts=expr
    # Evaluate left strictly before right. Overflow/invalid shift/division
    # exceptions preserve the first failing arithmetic category.
    a=evaluate(parts[0],env); b=evaluate(parts[1],env)
    if op=='+':return ir4.checked(a+b)
    if op=='-':return ir4.checked(a-b)
    if op=='*':return ir4.checked(a*b)
    if op=='/':return ir5.qr(a,b)[0]
    if op=='<<':return ir7.left(a,b)
    if op=='>>':return ir7.right(a,b)
    if op in ('&','|','^'):return ir6.bits({'&':'and','|':'or','^':'xor'}[op],a,b)
    raise ValueError(op)


def expected(expr,args):
    try:return {'value':str(evaluate(expr,dict(zip(('x','y'),args))))}
    except OverflowError:return {'trap':'i64_overflow'}
    except ZeroDivisionError:return {'trap':'division_by_zero'}
    except ir7.InvalidShift:return {'trap':'invalid_shift'}


def emit(expr):
    if not isinstance(expr,tuple):return str(expr)
    op,a,b=expr
    return '('+emit(a)+' '+op+' '+emit(b)+')'


def source(pair_list,side):
    return 'int main() { return 0; }\n'+''.join(
        f'pure int {p.name}(int x, int y) {{ return {emit(getattr(p,side))}; }}\n'
        for p in pair_list)


def load_checker():
    path=Path(__file__).resolve().parent/'sentinel'
    sys.path.insert(0,str(path))
    try:import verify_ir_equivalence as checker
    finally:sys.path.pop(0)
    return checker


def lower(binary,wd,text,label):
    src=wd/(label+'.dur');src.write_bytes(text.encode('ascii'))
    return t.run([binary,'ir',src],wd)


def pair_proofs(binary,wd,checker,pair_list):
    results=[]
    for p in pair_list:
        before=lower(binary,wd,source([p],'before'),p.name+'-before')
        after=lower(binary,wd,source([p],'after'),p.name+'-after')
        report=checker.compare(before,after,p.name)
        status=report.get('status')
        # Source -1 is lowered as const1;neg, not direct const-1.
        # The deliberately narrow checker does not fold negation.
        wanted='VERIFIED_EQUIVALENT' if p.proved and not p.name.startswith('and') else 'UNKNOWN'
        fields_ok=(('proof_kind' in report and 'normal_form_sha256' in report) if wanted=='VERIFIED_EQUIVALENT'
                   else ('proof_kind' not in report and 'normal_form_sha256' not in report))
        results.append({'case':p.name,'expected':wanted,'status':status,
                        'passed':status==wanted and fields_ok,'before_sha256':t.digest(before),'after_sha256':t.digest(after)})
    return results


def direct_and_proofs(binary,wd,checker,pair_list):
    results=[]
    for p in pair_list:
        if not (p.proved and p.name.startswith('and')):continue
        route=wd/p.name;route.mkdir()
        original=lower(binary,route,source([p],'before'),'before')
        after=lower(binary,route,source([p],'after'),'after')
        if original.count(b'const 1\nneg\n')!=1:
            raise ValueError('expected one literal source negation in AND fixture')
        direct=original.replace(b'const 1\nneg\n',b'const -1\n',1)
        path=route/'fixture.durir';path.write_bytes(direct)
        t.run([binary,'check',path],route)
        proof=checker.compare(direct,after,p.name)
        rows=[ir7.vm(binary,route,p.name,a) for a in itertools.product(EDGES,repeat=2)]
        want=[expected(p.before,a) for a in itertools.product(EDGES,repeat=2)]
        passed=(proof.get('status')=='VERIFIED_EQUIVALENT' and rows==want)
        results.append({'case':p.name,'status':proof.get('status'),'vm_tested':len(rows),
                        'vm_mismatches':sum(a!=b for a,b in zip(rows,want)),'passed':passed})
    return results


def source_replay_control(binary,wd,checker):
    original=Pair('witness',('+','x',0),'x',True)
    a=wd/'before.durir';b=wd/'after.durir'
    a.write_bytes(lower(binary,wd,source([original],'before'),'before'))
    b.write_bytes(lower(binary,wd,source([original],'after'),'after'))
    before=wd/'before.dur';after=wd/'after.dur'
    first=checker.compare_files(a,b,'witness',binary,before,after)
    changed=after.read_bytes().replace(b'return x;',b'return y;')
    if changed==after.read_bytes():raise ValueError('source replay mutation did not apply')
    after.write_bytes(changed)
    second=checker.compare_files(a,b,'witness',binary,before,after)
    matched=(first.get('status')=='VERIFIED_EQUIVALENT' and first.get('source_replay_match') is True)
    refused=(second.get('status')=='UNKNOWN' and second.get('source_replay_match') is False
             and 'proof_kind' not in second and 'normal_form_sha256' not in second)
    return {'matched':matched,'mismatch_refused':refused,'passed':matched and refused}


def scope_controls(binary,wd,checker):
    results=[]
    texts={
        'branch':'int main(){return 0;} pure int witness(int x,int y){if(x==0){return x;}else{return y;}}',
        'local':'int main(){return 0;} pure int witness(int x,int y){int a=x;return a;}',
        'call':'int main(){return 0;} pure int helper(int x){return x;} pure int witness(int x,int y){return helper(x);}',
        'extra':'int main(){return 0;} pure int extra(int x){return x;} pure int witness(int x,int y){return x;}',
    }
    for name,text in texts.items():
        wire=lower(binary,wd,text,name)
        status=checker.compare(wire,wire,'witness').get('status')
        results.append({'case':name,'status':status,'passed':status=='UNKNOWN'})
    before=lower(binary,wd,'int main(){return 0;} pure int witness(int x,int y){return x;}','arity-before')
    after=lower(binary,wd,'int main(){return 0;} pure int witness(int x){return x;}','arity-after')
    status=checker.compare(before,after,'witness').get('status')
    results.append({'case':'arity','status':status,'passed':status=='UNKNOWN'})
    scoped=lower(binary,wd,'int main(){return 0;} pure int witness(int x,int y){return x/y;}','wire')
    for name,bad in [('noncanonical_header',scoped.replace(b'DURIR 5',b'DURIR 1',1)),
                     ('invalid_arg',scoped.replace(b'arg 0',b'arg 2',1)),
                     ('unknown_row',scoped.replace(b'div\n',b'garbage\n',1)),
                     ('truncated',scoped[:-1]),('bad_header',b'DURIR 99 i64-checked\n')]:
        if bad==scoped:raise ValueError('mutation did not apply')
        status=checker.compare(bad,bad,'witness').get('status')
        results.append({'case':name,'status':status,'passed':status=='UNKNOWN'})
    return results


def fuel_control(binary,wd,checker):
    dirs={}
    for side,expr in [('before',('+','x',0)),('after','x')]:
        route=wd/side;route.mkdir()
        (route/'fixture.durir').write_bytes(lower(binary,route,
            source([Pair('witness',expr,expr,True)],'before'),'fuel'))
        dirs[side]=route
    a,b=(dirs[s]/'fixture.durir' for s in ('before','after'))
    proof=checker.compare(a.read_bytes(),b.read_bytes(),'witness')
    before=tv.observe(binary,dirs['before'],'witness',(1,0),fuel=8,trace=64)
    after=tv.observe(binary,dirs['after'],'witness',(1,0),fuel=8,trace=64)
    poor_before=tv.observe(binary,dirs['before'],'witness',(1,0),fuel=1,trace=64)
    poor_after=tv.observe(binary,dirs['after'],'witness',(1,0),fuel=1,trace=64)
    scope=json.dumps(proof,sort_keys=True).lower()
    passed=(proof.get('status')=='VERIFIED_EQUIVALENT' and 'fuel' in scope and 'trace' in scope
            and tv.normalize(before)==tv.normalize(after)=={'value':'1'}
            and before['fuel_used']==3 and after['fuel_used']==1 and before['trace']!=after['trace']
            and tv.normalize(poor_before)=={'trap':'fuel_exhausted'}
            and tv.normalize(poor_after)=={'value':'1'})
    return {'passed':passed,'proof_status':proof.get('status'),'before_fuel':before['fuel_used'],
            'after_fuel':after['fuel_used'],'limited_before':tv.normalize(poor_before),
            'limited_after':tv.normalize(poor_after)}


def suite(binary,cc,rustc,llvm_bin=None):
    checker=load_checker()
    ps=pairs()
    out={'binary_sha256':t.digest(binary.read_bytes()),'positive_pairs':sum(p.proved for p in ps),
         'negative_pairs':sum(not p.proved for p in ps),'llvm_requested':llvm_bin is not None,
         'observations':{},'differential':{},'passed':True}
    with tempfile.TemporaryDirectory(prefix='dur-ir-equivalence-witness-') as tmp:
        base=Path(tmp)
        proofdir=base/'proof';proofdir.mkdir()
        out['proofs']=pair_proofs(binary,proofdir,checker,ps)
        out['passed'] &= all(r['passed'] for r in out['proofs'])
        directdir=base/'direct';directdir.mkdir()
        out['direct_const_and_proofs']=direct_and_proofs(binary,directdir,checker,ps)
        out['passed'] &= all(r['passed'] for r in out['direct_const_and_proofs'])
        replaydir=base/'source-replay';replaydir.mkdir()
        out['source_replay']=source_replay_control(binary,replaydir,checker)
        out['passed'] &= out['source_replay']['passed']
        scopedir=base/'scope';scopedir.mkdir()
        out['scope_controls']=scope_controls(binary,scopedir,checker)
        out['passed'] &= all(r['passed'] for r in out['scope_controls'])
        fueldir=base/'fuel';fueldir.mkdir();out['fuel_exclusion']=fuel_control(binary,fueldir,checker)
        out['passed'] &= out['fuel_exclusion']['passed']
        observations={}
        # All pair functions fit in one module (plus main); use actual native
        # output runners for both original and proposed rewrites separately.
        for side in ('before','after'):
            wd=base/side;wd.mkdir()
            (wd/'fixture.durir').write_bytes(lower(binary,wd,source(ps,side),'fixture'))
            rows=[(p.name,a,expected(getattr(p,side),a)) for p in ps
                  for a in itertools.product(EDGES,repeat=2)]
            def compare(key,values,collapsed=False):
                goal=[ir5.collapse(e) if collapsed else e for _,_,e in rows]
                mismatches=[i for i,(a,b) in enumerate(zip(values,goal)) if a!=b]
                okay=len(values)==len(rows) and not mismatches
                out['observations'][side+'_'+key]={'tested':len(values),'mismatches':len(mismatches),
                                                    'unexpected_indices':mismatches[:10],'passed':okay}
                out['passed'] &= okay
                observations[(side,key)]=values
            compare('vm',[ir7.vm(binary,wd,n,a) for n,a,_ in rows])
            for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
                compare(target,values,True)
            if llvm_bin is not None:compare('llvm_host',ir6.llvm_results(binary,wd,rows,cc,llvm_bin),True)
        # Compare actual before/after observations as well as comparison to
        # each independently calculated side's expected arithmetic semantics.
        for key in ('vm','c','rust','python')+ (('llvm_host',) if llvm_bin is not None else ()):
            group={}
            index=0
            for p in ps:
                count=0;want=0
                for a in itertools.product(EDGES,repeat=2):
                    before=expected(p.before,a);after=expected(p.after,a)
                    if key!='vm':before,after=ir5.collapse(before),ir5.collapse(after)
                    want+=before!=after
                    count+=observations[('before',key)][index]!=observations[('after',key)][index]
                    index+=1
                group[p.name]=count
                out['passed'] &= count==want and (not p.proved or count==0)
            out['differential'][key]={'proved_pair_differences':sum(group[p.name] for p in ps if p.proved),
                                      'unproved_pair_differences':sum(group[p.name] for p in ps if not p.proved),
                                      'unproved_by_pair':{p.name:group[p.name] for p in ps if not p.proved}}
    out['vectors_per_side']=len(ps)*len(EDGES)**2
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path,help='optional native host LLVM observations');p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:report=suite(a.dur.resolve(strict=True),a.cc,a.rustc,a.llvm_bin)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError,ImportError) as e:
        report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report:a.report.write_text(text,encoding='utf-8')
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__':sys.exit(main())
