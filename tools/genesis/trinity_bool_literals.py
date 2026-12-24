#!/usr/bin/env python3
"""Finite Bool literal terminal-condition differential tests, not a proof."""
import argparse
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
import trinity_recovery as tr
import trinity_short_circuit as sc
import trinity_vm as tv

# Literals are legal only in condition positions. Signed expressions in this
# fixture retain the ordinary checked scalar semantics.
R,I=sc.R,sc.I
EDGES=sc.EDGES
POSDIV=('>',('/',1,'y'),0)
SHIFT=('>=',('<<','x','y'),0)
FUNCS={
    'puretrue': ((),I(True,R(3),R(5))),
    'purefalse': ((),I(False,R(7),R(9))),
    'skipor': ((),I(('or',True,POSDIV),R(11),R(13))),
    'skipand': ((),I(('and',False,POSDIV),R(17),R(19))),
    'takeor': ((),I(('or',False,POSDIV),R(23),R(29))),
    'takeand': ((),I(('and',True,POSDIV),R(31),R(37))),
    'notgate': ((),I(('not',('or',False,('>',('+','x',1),0))),R(41),R(43))),
    'nested': ((),I(('or',('and',True,('or',('!=','x',0),False)),
                          ('and',False,POSDIV)),R(47),R(53))),
    'shiftgate': ((),I(('or',False,SHIFT),R(59),R(61))),
    'shiftguard': ((),I(('and',('>', 'x',0),('or',True,SHIFT)),R(67),R(71))),
    'localgate': ((('a',('+','x',1)),),I(('and',True,('>','a',0)),R(73),R(79))),
    'literalswitch': ((),I(('or',False,POSDIV),R(83),R(89))),
    'callliteral': ((),R(('~',('call','literalswitch','x','y')))),
    'branchliterals': ((),I(('and',True,('==','x',0)),
                             I(('not',False),R(97),R(101)),
                             I(('or',False,POSDIV),R(103),R(107)))),
}


def function(name,mutant):
    bindings,tree=FUNCS[name]
    if mutant and name=='literalswitch':
        tree=I(('or',True,POSDIV),R(83),R(89))
    return bindings,tree


class Oracle(sc.Oracle):
    def arithmetic(self,tree,env):
        if type(tree) is bool: raise ValueError('Bool is not an integer source value')
        return super().arithmetic(tree,env)

    def condition(self,tree,env):
        if type(tree) is bool:
            # The specified canonical lowering is 0==0 or 0==1. Both
            # comparisons have the same four-op charge, then the selected
            # continuation executes. Truth is independent of actual IR.
            for op in ('Const','Const','Eq','BranchFalse'):
                self.charge(op)
            return tree
        return super().condition(tree,env)

    def invoke(self,name,args):
        bindings,tree=function(name,self.mutant)
        env=dict(zip(('x','y'),args))
        for local,value in bindings:
            env[local]=self.arithmetic(value,env)
            self.charge('Bind')
        return self.terminal(tree,env,tree[0]=='if')


def expected(name,args,mutant=False,fuel=None):
    ref=Oracle(mutant,fuel)
    try: result={'value':str(ref.invoke(name,args))}
    except OverflowError: result={'trap':'i64_overflow'}
    except ZeroDivisionError: result={'trap':'division_by_zero'}
    except ir7.InvalidShift: result={'trap':'invalid_shift'}
    except sc.FuelExhausted: result={'trap':'fuel_exhausted'}
    return result,len(ref.ops),ref.ops


def cases():
    return [(n,a,expected(n,a)[0]) for n in FUNCS
            for a in itertools.product(EDGES,repeat=2)]


def expr(tree):
    if type(tree) is bool:return 'true' if tree else 'false'
    if not isinstance(tree,tuple):return str(tree)
    op,*parts=tree
    if op=='call':return parts[0]+'('+', '.join(expr(a) for a in parts[1:])+')'
    if op in ('not','~'):return '('+('!' if op=='not' else '~')+expr(parts[0])+')'
    return '('+expr(parts[0])+' '+{'and':'&&','or':'||'}.get(op,op)+' '+expr(parts[1])+')'


def statement(tree):
    if tree[0]=='return':return 'return '+expr(tree[1])+';'
    _,cond,yes,no=tree
    return 'if ('+expr(cond)+') { '+statement(yes)+' } else { '+statement(no)+' }'


def source(mutant=False):
    lines=['int main() { return 0; }']
    for name in FUNCS:
        bindings,tree=function(name,mutant)
        prefix=' '.join('int '+n+' = '+expr(v)+';' for n,v in bindings)
        lines.append('pure int '+name+'(int x, int y) { '+prefix+' '+statement(tree)+' }')
    return '\n'.join(lines)+'\n'


# Handwritten independent canonical signed-comparison expansions. No new
# wire version or Bool-valued instructions are required.
PROFILE_PAIRS=(
    ('true','int main(){if(true){return 3;}else{return 5;}}',
            'int main(){if(0==0){return 3;}else{return 5;}}',3),
    ('false','int main(){if(false){return 3;}else{return 5;}}',
             'int main(){if(0==1){return 3;}else{return 5;}}',3),
    ('complex','int main(){if(!(true&&false)||false){return 3;}else{return 5;}}',
             'int main(){if(0==0){if(0==1){if(0==1){return 3;}else{return 5;}}else{return 3;}}else{return 3;}}',4),
)
REJECT=(
    ('return_bool','int main(){return true;}'),
    ('local_bool','int main(){int a=true;return a;}'),
    ('bool_parameter','pure int f(bool x){if(x){return 3;}else{return 5;}} int main(){return 0;}'),
    ('bool_result','pure bool f(){return true;} int main(){return 0;}'),
    ('bool_compare','int main(){if(true==false){return 3;}else{return 5;}}'),
    ('truthiness','int main(){if(1){return 3;}else{return 5;}}'),
    ('arithmetic_bool','int main(){return true+1;}'),
    ('call_bool','pure int f(int x){return x;} int main(){return f(true);}'),
    ('return_logical','int main(){return true&&false;}'),
    ('local_logical','int main(){int x=true||false;return x;}'),
)


def profile_checks(binary,wd):
    result={}
    for name,literal,expanded,version in PROFILE_PAIRS:
        literal_path=wd/(name+'-literal.dur');literal_path.write_bytes((literal+'\n').encode('ascii'))
        expanded_path=wd/(name+'-expanded.dur');expanded_path.write_bytes((expanded+'\n').encode('ascii'))
        a=t.run([binary,'ir',literal_path],wd);b=t.run([binary,'ir',expanded_path],wd)
        result[name]=(a.splitlines()[0]==f'DURIR {version} i64-checked'.encode() and
                      tr.structural_ir(a)==tr.structural_ir(b))
    return result


def rejections(binary,wd):
    reports=[]
    for name,src in REJECT:
        path=wd/(name+'.dur');path.write_bytes((src+'\n').encode('ascii'))
        out=wd/(name+'.durir')
        result=subprocess.run([binary,'ir',path,'--out',out],cwd=wd,capture_output=True,timeout=30)
        passed=result.returncode!=0 and not out.exists() and not result.stdout
        reports.append({'case':name,'passed':passed,'exit':result.returncode})
    return reports


def fuel_probes(binary,wd,mutant):
    # Explicit probes include the mutated function itself, not just unchanged
    # fixture functions. The exact call/branch cost is read from the oracle.
    probes=[('puretrue',(0,0)),('purefalse',(0,0)),('skipor',(1,0)),('skipand',(1,0)),
            ('takeor',(1,0)),('takeand',(1,1)),('notgate',(t.MAX,0)),
            ('literalswitch',(0,0)),('literalswitch',(0,-1)),('branchliterals',(0,0))]
    reports=[]
    for name,args in probes:
        outcome,cost,ops=expected(name,args,mutant)
        full=tv.observe(binary,wd,name,args,fuel=cost,trace=64)
        actual_ops=[e['op'].split('(',1)[0] for e in full['trace'] if e['phase']=='before']
        exact=(sc.vm_result(full)==outcome and full['fuel_used']==cost and actual_ops==ops
               and full['trace_truncated'] is False)
        short=tv.observe(binary,wd,name,args,fuel=cost-1,trace=64)
        before,used,_=expected(name,args,mutant,fuel=cost-1)
        low=(sc.vm_result(short)==before and short['fuel_used']==used and before=={'trap':'fuel_exhausted'})
        capped=tv.observe(binary,wd,name,args,fuel=cost,trace=2)
        prefix=(sc.vm_result(capped)==outcome and capped['fuel_used']==cost and
                capped['trace_truncated'] is True and capped['trace']==full['trace'][:2])
        reports.append({'function':name,'args':list(map(str,args)),'cost':cost,'exact':exact,
                        'one_short':low,'trace_prefix':prefix,'passed':exact and low and prefix})
    return reports


def suite(binary,cc,rustc,llvm_bin,mutant=False,without_llvm=False):
    rows=cases();original=[e for _,_,e in rows]
    semantic=[expected(n,a,mutant) for n,a,_ in rows]
    altered=[r[0] for r in semantic];fuel_plan=[r[1] for r in semantic]
    intended={i for i,(a,b) in enumerate(zip(original,altered)) if a!=b}
    out={'binary_sha256':t.digest(binary.read_bytes()),'vectors':len(rows),
         'oracle_overflows':original.count({'trap':'i64_overflow'}),
         'oracle_zero_division':original.count({'trap':'division_by_zero'}),
         'oracle_invalid_shift':original.count({'trap':'invalid_shift'}),
         'negative_control':mutant,'expected_mismatches':len(intended),'observations':{},
         'roundtrips':{},'llvm_requested':not without_llvm,'passed':True}
    def compare(key,values,collapsed=False,fuels=None):
        base=[ir5.collapse(e) if collapsed else e for e in original]
        goal=[ir5.collapse(e) if collapsed else e for e in altered]
        errors={i for i,(a,b) in enumerate(zip(values,base)) if a!=b}
        unexpected={i for i,(a,b) in enumerate(zip(values,goal)) if a!=b}
        fuel_errors=set() if fuels is None else {i for i,(a,b) in enumerate(zip(fuels,fuel_plan)) if a!=b}
        passed=len(values)==len(rows) and errors==intended and not unexpected and not fuel_errors
        if fuels is not None:passed &= len(fuels)==len(rows)
        out['observations'][key]={'tested':len(values),'mismatches':len(errors),
                                  'unexpected_indices':sorted(unexpected | (errors^intended))[:10],
                                  'fuel_tested':len(fuels) if fuels is not None else 0,
                                  'fuel_mismatches':len(fuel_errors),'passed':passed}
        out['passed'] &= passed
    with tempfile.TemporaryDirectory(prefix='dur-bool-literals-') as tmp:
        base=Path(tmp);wd=base/'dur';wd.mkdir()
        (wd/'input.dur').write_bytes(source(mutant).encode('ascii'))
        t.run([binary,'ir','input.dur','--out','fixture.durir'],wd)
        wire=(wd/'fixture.durir').read_bytes()
        if wire.splitlines()[0]!=b'DURIR 7 i64-checked':raise ValueError('mixed logical module must keep IR7')
        def vm_compare(key,route):
            actual=[tv.observe(binary,route,n,a) for n,a,_ in rows]
            compare(key,[sc.vm_result(r) for r in actual],fuels=[r['fuel_used'] for r in actual])
        vm_compare('dur_vm',wd)
        out['fuel_probes']=fuel_probes(binary,wd,mutant)
        out['passed'] &= all(r['passed'] for r in out['fuel_probes'])
        out['literal_profiles']=profile_checks(binary,wd)
        out['passed'] &= all(out['literal_profiles'].values())
        out['rejections']=rejections(binary,wd)
        out['passed'] &= all(r['passed'] for r in out['rejections'])
        for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
            compare('dur_'+target,values,True)
        if not without_llvm:compare('llvm_host',ir6.llvm_results(binary,wd,rows,cc,llvm_bin),True)
        for mode,lang,ext in [('recover',None,None),('canonical-c','c','c'),('canonical-rust','rust','rs')]:
            route=base/mode;route.mkdir()
            if mode=='recover':t.run([binary,'recover',wd/'fixture.durir','--out','restored.dur'],route)
            else:t.run([binary,'import',wd/('generated.'+ext),'--from',lang,'--ir',wd/'fixture.durir','--out','restored.dur'],route)
            restored=t.run([binary,'ir','restored.dur'],route);(route/'fixture.durir').write_bytes(restored)
            equal=tr.structural_ir(wire)==tr.structural_ir(restored)
            out['roundtrips'][mode]=equal;out['passed'] &= equal
            vm_compare(mode+'_vm',route)
    if mutant and not intended:out['passed']=False
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path);p.add_argument('--without-llvm',action='store_true')
    p.add_argument('--negative-control',action='store_true');p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:report=suite(a.dur.resolve(strict=True),a.cc,a.rustc,a.llvm_bin,a.negative_control,a.without_llvm)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report:a.report.write_text(text,encoding='utf-8')
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__':sys.exit(main())
