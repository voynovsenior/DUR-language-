"""Independent abstract source-tree oracle for IR3; no compiler IR interpretation."""
from dataclasses import dataclass
import itertools
import operator
import re
import subprocess
from trinity import MIN, MAX, EDGES
from trinity_ir2 import expression as expr

CMP = {'==':operator.eq, '!=':operator.ne, '<':operator.lt,
       '<=':operator.le, '>':operator.gt, '>=':operator.ge}

@dataclass(frozen=True)
class Function:
    params: str
    bindings: tuple
    returns: object


FUNCS = {
    # Two distinct sentinels detect wrong branch, not merely wrong arithmetic.
    **{'cmp'+name: Function('xy', (), ('if', (op,'x','y'), 137, -29))
       for name,op in [('eq','=='),('ne','!='),('lt','<'),('le','<='),
                       ('gt','>'),('ge','>=')]},
    'neg': Function('x', (), ('-', 'x')),
    'square': Function('x', (), ('*','x','x')),
    'armtrue': Function('xy', (), ('if', ('==','x',0), ('call','neg','y'), 42)),
    'armfalse': Function('xy', (), ('if', ('!=','x',0), 42, ('call','neg','y'))),
    'condleft': Function('xy', (), ('if', ('<', ('+','x',1), 'y'), 9, 8)),
    'condright': Function('xy', (), ('if', ('>=','x', ('call','neg','y')), 5, 6)),
    'bindfirst': Function('xy', (('a', ('+','x',1)),),
                  ('if', ('==','a','y'), ('call','square','x'), 'a')),
    'selectsq': Function('xy', (), ('if', ('<','x','y'), ('call','square','x'), ('call','square','y'))),
    'callbranch': Function('xy', (('a', ('call','cmplt','x','y')),), ('+', 'a', 1)),
    'constantbranch': Function('', (), ('if', ('<',0,1), 49, 1)),
    'mutatearms': Function('xy', (), ('if', ('<=','x','y'), 123, 321)),
}


def evaluate(tree, env):
    if isinstance(tree, int): return tree
    if isinstance(tree, str): return env[tree]
    op, *kids = tree
    if op == 'if':
        cond, yes, no = kids
        return evaluate(yes if evaluate(cond, env) else no, env)
    if op == 'call':
        fn, *args = kids
        return invoke(fn, [evaluate(a,env) for a in args])
    if op in CMP:
        a, b = [evaluate(a,env) for a in kids]
        return CMP[op](a,b)
    vs = [evaluate(a,env) for a in kids]
    v = -vs[0] if len(vs)==1 else {'+':operator.add,'-':operator.sub,'*':operator.mul}[op](*vs)
    if not MIN <= v <= MAX: raise OverflowError
    return v


def invoke(name, args):
    f = FUNCS[name]
    if len(args)!=len(f.params): raise ValueError('oracle arity mismatch')
    env=dict(zip(f.params,args))
    for local,value in f.bindings: env[local]=evaluate(value,env)
    return evaluate(f.returns,env)


def source(mutate=False):
    lines=['int main() { return 0; }']
    for name,f in FUNCS.items():
        ret=f.returns
        if mutate and name=='cmplt': ret=('if',('<','y','x'),137,-29)
        if mutate and name=='mutatearms': ret=('if',('<=','x','y'),321,123)
        args=', '.join('int '+x for x in f.params)
        body=' '.join('int '+n+' = '+expr(t)+';' for n,t in f.bindings)
        if isinstance(ret,tuple) and ret[0]=='if':
            _,cond,yes,no=ret
            stmt='if '+expr(cond)+' { return '+expr(yes)+'; } else { return '+expr(no)+'; }'
        else:
            stmt='return '+expr(ret)+';'
        lines.append('pure int '+name+'('+args+') { '+body+' '+stmt+' }')
    return '\n'.join(lines)+'\n'


def fixtures():
    out=[]
    for name,f in FUNCS.items():
        for args in itertools.product(EDGES,repeat=len(f.params)):
            try: exp={'value':str(invoke(name,args))}
            except OverflowError: exp={'trap':'i64_overflow'}
            out.append((name,args,exp))
    return out


BAD = {
    'no_else':'int main(){if(1<2){return 1;} return 2;}',
    'arm_binding':'int main(){if(1<2){int x=1;return x;}else{return 2;}}',
    'nested_branch':'int main(){if(1<2){if(2<3){return 1;}else{return 0;}}else{return 2;}}',
    'non_compare':'int main(){if(true){return 1;}else{return 0;}}',
    'and_compare':'int main(){if(1<2 && 2<3){return 1;}else{return 0;}}',
    'after_branch':'int main(){if(1<2){return 1;}else{return 0;} return 3;}',
}


def check_rejections(binary, wd):
    rows=[]
    def reject(label,src,ext):
        pth=wd/('bad.'+ext); pth.write_text(src,encoding='ascii')
        out=wd/(label+'.durir')
        p=subprocess.run([binary,'ir',str(pth),'--out',str(out)],cwd=wd,
                         capture_output=True,timeout=30)
        rows.append({'case':label,'source':src,'exit':p.returncode,
                     'diagnostic':p.stderr.decode(errors='replace')[-1000:],
                     'rejected':p.returncode>0 and not out.exists()})
    for label,src in BAD.items(): reject(label,src,'dur')
    orig=wd/'wire-src.dur';orig.write_text(source(),encoding='ascii')
    wire=subprocess.run([binary,'ir',str(orig)],cwd=wd,capture_output=True,check=True,timeout=30).stdout.decode('ascii')
    if not wire.startswith('DURIR 3 '): raise ValueError('expected canonical IR3')
    mutations={
        'wire_branch_oob':re.sub(r'(?m)^brfalse \d+$','brfalse 99999',wire,count=1),
        'wire_branch_self':re.sub(r'(?m)^brfalse \d+$','brfalse 0',wire,count=1),
        'wire_missing_ret':re.sub(r'(?m)^ret\n','',wire,count=1),
        'wire_forget_cmp':re.sub(r'(?m)^(eq|ne|lt|le|gt|ge)$','add',wire,count=1),
        'wire_downgrade':wire.replace('DURIR 3 ','DURIR 2 ',1),
    }
    for label,src in mutations.items():
        if src==wire: raise ValueError('mutation did not apply: '+label)
        reject(label,src,'durir')
    return rows
