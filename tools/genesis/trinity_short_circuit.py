#!/usr/bin/env python3
"""Finite independent terminal short-circuit truth/trap/fuel differential tests."""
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
import trinity_vm as tv

# Source AST is deliberately independent of any actual emitted wire. The
# arithmetic oracle counts only operations in the selected semantic path.
EDGES=(t.MIN,t.MIN+1,-2,-1,0,1,2,63,64,t.MAX-1,t.MAX)
def R(expr): return ('return',expr)
def I(cond,yes,no): return ('if',cond,yes,no)

RATIO=('call','quotient','y','x')
ZERO=('==','x',0)
NONZERO=('!=','x',0)
POSRATIO=('>',RATIO,0)
POSDIV=('>',('/',1,'y'),0)
ADDTEST=('>',('+','x',1),0)
SHIFTTEST=('>=',('<<','x','y'),0)
FUNCS={
    'quotient': ((),R(('/','x','y'))),
    'andgate': ((),I(('and',NONZERO,POSRATIO),R(11),R(13))),
    'orgate': ((),I(('or',ZERO,POSRATIO),R(17),R(19))),
    'notgate': ((),I(('not',('or',ZERO,POSRATIO)),R(23),R(29))),
    'firsttrap': ((),I(('or',ADDTEST,POSDIV),R(31),R(37))),
    'andtrap': ((),I(('and',ADDTEST,POSDIV),R(41),R(43))),
    'shiftgate': ((),I(('or',('<','y',0),SHIFTTEST),R(47),R(53))),
    'nestedlogic': ((),I(('or',('and',('<','x',0),('or',POSRATIO,POSDIV)),
                                   ('and',('>=','x',0),SHIFTTEST)),R(59),R(61))),
    'branchlogic': ((),I(('or',ZERO,('==',RATIO,0)),
                         I(('and',('!=','y',0),POSDIV),R(67),R(71)),R(73))),
    'localgate': ((('a',('+','x',1)),),I(('and',('>','a',0),POSDIV),R(79),R(83))),
    'callorgate': ((),R(('~',('call','orgate','x','y')))),
    'probeor': ((),I(('or',ZERO,POSDIV),R(7),R(9))),
    'probeand': ((),I(('and',NONZERO,POSDIV),R(7),R(9))),
    'probenot': ((),I(('not',('or',ZERO,POSDIV)),R(7),R(9))),
}
CMP={'==':('Eq',lambda a,b:a==b),'!=':('Ne',lambda a,b:a!=b),
     '<':('Lt',lambda a,b:a<b),'<=':('Le',lambda a,b:a<=b),
     '>':('Gt',lambda a,b:a>b),'>=':('Ge',lambda a,b:a>=b)}
OP={'+':'Add','-':'Sub','*':'Mul','/':'Div','<<':'Shl','~':'BitNot'}


def function(name,mutant):
    bindings,tree=FUNCS[name]
    if mutant and name=='orgate':
        # OR-to-AND changes both truth and trap selection. Caller inherits it.
        tree=I(('and',ZERO,POSRATIO),R(17),R(19))
    return bindings,tree


class Oracle:
    def __init__(self,mutant=False,fuel=None):
        self.mutant=mutant
        self.limit=fuel
        self.ops=[]

    def charge(self,op):
        if self.limit is not None and len(self.ops)==self.limit:
            raise FuelExhausted
        self.ops.append(op)

    def arithmetic(self,tree,env):
        if isinstance(tree,int):
            self.charge('Const');return tree
        if isinstance(tree,str):
            self.charge('Arg' if tree in ('x','y') else 'Local')
            return env[tree]
        op,*parts=tree
        if op=='call':
            name,*args=parts
            values=[self.arithmetic(arg,env) for arg in args]
            self.charge('Call')
            return self.invoke(name,values)
        a=self.arithmetic(parts[0],env)
        b=self.arithmetic(parts[1],env) if len(parts)==2 else None
        self.charge(OP[op])
        if op=='+':return ir4.checked(a+b)
        if op=='-':return ir4.checked(a-b)
        if op=='*':return ir4.checked(a*b)
        if op=='/':return ir5.qr(a,b)[0]
        if op=='<<':return ir7.left(a,b)
        if op=='~':return -a-1
        raise ValueError(op)

    def condition(self,tree,env):
        op,*parts=tree
        # These combinators themselves have no charge: only each evaluated
        # comparison (and its operand operations/branch) consumes fuel.
        if op=='and':
            return self.condition(parts[1],env) if self.condition(parts[0],env) else False
        if op=='or':
            return True if self.condition(parts[0],env) else self.condition(parts[1],env)
        if op=='not':return not self.condition(parts[0],env)
        a=self.arithmetic(parts[0],env)
        b=self.arithmetic(parts[1],env)
        mnemonic,predicate=CMP[op]
        self.charge(mnemonic)
        value=predicate(a,b)
        self.charge('BranchFalse')
        return value

    def terminal(self,tree,env,branched):
        if tree[0]=='return':
            val=self.arithmetic(tree[1],env)
            if branched:self.charge('Ret')
            return val
        _,cond,yes,no=tree
        return self.terminal(yes if self.condition(cond,env) else no,env,True)

    def invoke(self,name,args):
        bindings,tree=function(name,self.mutant)
        env=dict(zip(('x','y'),args))
        for local,value in bindings:
            env[local]=self.arithmetic(value,env)
            self.charge('Bind')
        return self.terminal(tree,env,tree[0]=='if')


class FuelExhausted(ValueError): pass


def expected(name,args,mutant=False,fuel=None):
    ref=Oracle(mutant,fuel)
    try: result={'value':str(ref.invoke(name,args))}
    except OverflowError: result={'trap':'i64_overflow'}
    except ZeroDivisionError: result={'trap':'division_by_zero'}
    except ir7.InvalidShift: result={'trap':'invalid_shift'}
    except FuelExhausted: result={'trap':'fuel_exhausted'}
    return result,len(ref.ops),ref.ops


def cases():
    return [(n,args,expected(n,args)[0]) for n in FUNCS
            for args in itertools.product(EDGES,repeat=2)]


def emit_expr(tree):
    if not isinstance(tree,tuple):return str(tree)
    op,*parts=tree
    if op=='call':
        return parts[0]+'('+', '.join(emit_expr(a) for a in parts[1:])+')'
    if op in ('not','~'):return '('+('!' if op=='not' else '~')+emit_expr(parts[0])+')'
    token={'and':'&&','or':'||'}.get(op,op)
    return '('+emit_expr(parts[0])+' '+token+' '+emit_expr(parts[1])+')'


def statement(tree):
    if tree[0]=='return':return 'return '+emit_expr(tree[1])+';'
    _,cond,yes,no=tree
    return 'if '+emit_expr(cond)+' { '+statement(yes)+' } else { '+statement(no)+' }'


def source(mutant=False):
    lines=['int main() { return 0; }']
    for name in FUNCS:
        bindings,tree=function(name,mutant)
        prefix=' '.join('int '+n+' = '+emit_expr(v)+';' for n,v in bindings)
        lines.append('pure int '+name+'(int x, int y) { '+prefix+' '+statement(tree)+' }')
    return '\n'.join(lines)+'\n'


# Deliberately handwritten equivalent terminal tree, no logical operators.
# This separate profile case ensures the new syntax does not invent an IR8.
PURE_LOGIC='int main(){if (!(1<2 && 2<3) || 4==4) {return 7;}else{return 9;}}\n'
PURE_EXPANDED='int main(){if (1<2) {if (2<3) {if (4==4) {return 7;}else{return 9;}}else{return 7;}}else{return 7;}}\n'


def vm_result(raw):
    if raw.get('outcome')=='trapped':
        kind=raw.get('trap',{}).get('kind')
        if kind in ('division_by_zero','invalid_shift'):
            return {'trap':kind}
    return tv.normalize(raw)


def fuel_probes(binary,wd,mutant):
    reports=[]
    for name,args in [('probeor',(0,0)),('probeor',(1,1)),('probeor',(1,0)),
                      ('probeand',(0,0)),('probeand',(1,1)),('probeand',(1,0)),
                      ('probenot',(0,0)),('probenot',(1,1)),('probenot',(1,0))]:
        outcome,cost,ops=expected(name,args,mutant)
        full=tv.observe(binary,wd,name,args,fuel=cost,trace=64)
        actual_ops=[e['op'].split('(',1)[0] for e in full['trace'] if e['phase']=='before']
        exact=(vm_result(full)==outcome and full['fuel_used']==cost and actual_ops==ops
               and full['trace_truncated'] is False)
        short=tv.observe(binary,wd,name,args,fuel=cost-1,trace=64)
        before,used,_=expected(name,args,mutant,fuel=cost-1)
        low=(vm_result(short)==before and short['fuel_used']==used and before=={'trap':'fuel_exhausted'})
        capped=tv.observe(binary,wd,name,args,fuel=cost,trace=2)
        prefix=(vm_result(capped)==outcome and capped['fuel_used']==cost and
                capped['trace_truncated'] is True and capped['trace']==full['trace'][:2])
        reports.append({'function':name,'args':list(map(str,args)),'cost':cost,
                        'exact':exact,'one_short':low,'trace_prefix':prefix,
                        'passed':exact and low and prefix})
    return reports


def suite(binary,cc,rustc,llvm_bin,mutant=False,without_llvm=False):
    rows=cases();original=[e for _,_,e in rows]
    semantic=[expected(n,a,mutant) for n,a,_ in rows]
    altered=[r[0] for r in semantic]
    fuel_plan=[r[1] for r in semantic]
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
    with tempfile.TemporaryDirectory(prefix='dur-short-circuit-') as tmp:
        base=Path(tmp);wd=base/'dur';wd.mkdir()
        (wd/'input.dur').write_bytes(source(mutant).encode('ascii'))
        t.run([binary,'ir','input.dur','--out','fixture.durir'],wd)
        wire=(wd/'fixture.durir').read_bytes()
        if wire.splitlines()[0]!=b'DURIR 7 i64-checked':raise ValueError('mixed logical module must keep IR7')
        def vm_compare(key,route):
            actual=[tv.observe(binary,route,n,a) for n,a,_ in rows]
            compare(key,[vm_result(r) for r in actual],fuels=[r['fuel_used'] for r in actual])
        vm_compare('dur_vm',wd)
        out['fuel_probes']=fuel_probes(binary,wd,mutant)
        out['passed'] &= all(r['passed'] for r in out['fuel_probes'])
        for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
            compare('dur_'+target,values,True)
        if not without_llvm:
            compare('llvm_host',ir6.llvm_results(binary,wd,rows,cc,llvm_bin),True)
        for mode,lang,ext in [('recover',None,None),('canonical-c','c','c'),('canonical-rust','rust','rs')]:
            route=base/mode;route.mkdir()
            if mode=='recover':
                t.run([binary,'recover',wd/'fixture.durir','--out','restored.dur'],route)
            else:
                t.run([binary,'import',wd/('generated.'+ext),'--from',lang,'--ir',wd/'fixture.durir','--out','restored.dur'],route)
            restored=t.run([binary,'ir','restored.dur'],route)
            (route/'fixture.durir').write_bytes(restored)
            equal=tr.structural_ir(wire)==tr.structural_ir(restored)
            out['roundtrips'][mode]=equal;out['passed'] &= equal
            vm_compare(mode+'_vm',route)
        (wd/'logic.dur').write_bytes(PURE_LOGIC.encode('ascii'))
        (wd/'expanded.dur').write_bytes(PURE_EXPANDED.encode('ascii'))
        logic=t.run([binary,'ir','logic.dur'],wd);expanded=t.run([binary,'ir','expanded.dur'],wd)
        pure=(logic.splitlines()[0]==b'DURIR 4 i64-checked' and
              tr.structural_ir(logic)==tr.structural_ir(expanded))
        out['pure_logic_expansion_ir4']=pure;out['passed'] &= pure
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
