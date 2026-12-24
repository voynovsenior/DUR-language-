#!/usr/bin/env python3
"""Finite native/source-only Rust/Python signed literal shift witnesses."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import trinity as t
import trinity_ir4 as ir4
import trinity_ir6 as ir6
import trinity_recovery as tr
import trinity_vm as tv

# Signed arithmetic is independent of host shift operators.
MIN,MAX=-(2**63),2**63-1
BATCH=96
RIGHT_VALUES=(MIN,MIN+1,-6148914691236517206,-7,-1,0,1,7,6148914691236517205,MAX-1,MAX)


@dataclass(frozen=True)
class Case:
    name:str
    op:str
    lhs:int
    count:int


def math_shift(op,lhs,count):
    if not (MIN<=lhs<=MAX and 0<=count<=63):
        raise ValueError('operand outside signed i64/count range')
    factor=2**count
    value=lhs*factor if op=='<<' else lhs//factor if op=='>>' else None
    if value is None or not MIN<=value<=MAX:raise ValueError('unrepresentable shift')
    return value


def cases():
    rows=[]
    for count in range(64):
        factor=2**count
        lo,hi=MIN//factor,MAX//factor
        # Exact safe extrema plus adjacent inner values, zero and ±1 where
        # representable. Boundary values outside i64 are never fed to native code.
        for lhs in sorted({lo,lo+1,hi-1,hi,0,-1,1}):
            if lo<=lhs<=hi:
                rows.append(Case(f'left{len(rows):04d}','<<',lhs,count))
    for count in range(64):
        for lhs in RIGHT_VALUES:
            rows.append(Case(f'right{len(rows):04d}','>>',lhs,count))
    return rows


def altered_case(case,mutant):
    # Both mutations stay inside the proved-safe literal subset, yet alter a
    # value at the signed boundary and a negative arithmetic-right value.
    if mutant and (case.op,case.lhs,case.count)==('<<',-1,63):
        return Case(case.name,case.op,case.lhs,62)
    if mutant and (case.op,case.lhs,case.count)==('>>',-7,1):
        return Case(case.name,case.op,case.lhs,2)
    return case


def expect(case):
    return {'value':str(math_shift(case.op,case.lhs,case.count))}


def expression(case,lang,mutant=False):
    a=altered_case(case,mutant)
    suffix='i64' if lang=='rust' else ''
    return f'(({a.lhs}{suffix})) {a.op} (({a.count}{suffix}))'


def source(batch,lang,mutant=False):
    if lang=='rust':
        lines=['fn main() -> i64 { 0i64 }']
        lines.extend(f'fn {c.name}() -> i64 {{ {expression(c,lang,mutant)} }}' for c in batch)
    elif lang=='python':
        lines=['def main() -> int:', '    return 0','']
        for c in batch:lines.extend([f'def {c.name}() -> int:',f'    return {expression(c,lang,mutant)}',''])
    else:raise ValueError(lang)
    return '\n'.join(lines)+'\n'


def native_original(wd,lang,batch,mutant,rustc):
    text=source(batch,lang,mutant)
    if lang=='rust':
        # The admitted source fragment's main returns i64, not Rust's hosted
        # main signature. Keep all tested literal function definitions exactly
        # as imported, rename only the unused entry stub, then append driver.
        native=text.replace('fn main()', 'fn source_main()',1)
        native += 'fn main() {\n'+''.join(f'println!("{{}}", {c.name}());\n' for c in batch)+'}\n'
        src=wd/'original_runner.rs';src.write_bytes(native.encode('ascii'))
        t.run([rustc,'--edition=2021','-C','overflow-checks=yes',src,'-o',wd/'native-original'],wd)
        stdout=t.run([wd/'native-original'],wd)
    else:
        original=wd/'input.py';original.write_bytes(text.encode('ascii'))
        runner=wd/'original_runner.py'
        lines=['import runpy','from pathlib import Path','module=runpy.run_path(str(Path(__file__).with_name("input.py")))']
        for c in batch:
            lines.extend([f'value=module[{c.name!r}]()',
                          'if type(value) is not int: raise ValueError("non-int result")',
                          'print(value)'])
        runner.write_bytes(('\n'.join(lines)+'\n').encode('ascii'))
        stdout=t.run([sys.executable,'-I','-B',runner],wd)
    return t.parse_output(stdout,len(batch))


def rejection_fragments(lang):
    suffix='i64' if lang=='rust' else ''
    def lit(x):return str(x)+suffix
    fragments=[]
    # Every positive count: one integer immediately outside each representable
    # signed result boundary. They are valid literal operands, unsafe results.
    for count in range(1,64):
        factor=2**count
        for lhs in (MIN//factor-1,MAX//factor+1):
            fragments.append(f'({lit(lhs)}) << ({lit(count)})')
    for count in (MIN,-2,-1,64,65,MAX):
        for op in ('<<','>>'):
            fragments.append(f'{lit(1)} {op} ({lit(count)})')
    fragments.extend([
        f'{lit(1)} << ({lit(1)} | {lit(2)})',
        f'({lit(1)} << {lit(2)}) << {lit(1)}',
        f'{lit(1)} >> unknown',
        ('(!1i64) << 2i64' if lang=='rust' else '(~1) << 2'),
    ])
    if lang=='rust':
        fragments.extend(['1i64 << 2i32','1i64 >> 1u64','1i64 << (1i64 + 1i64)'])
    else:
        fragments.extend(['1 << True','1 >> False','1 << (1 + 1)'])
    def wrap(expr):
        return f'fn main() -> i64 {{ {expr} }}\n' if lang=='rust' else f'def main() -> int:\n    return {expr}\n'
    texts=[wrap(x) for x in fragments]
    if lang=='rust':
        texts.extend(['fn main() -> i64 { let x:i64 = 2i64; x << 1i64 }\n',
                      'fn main() -> i64 { let x:i64 = 2i64; 1i64 >> x }\n'])
    else:
        texts.extend(['def main() -> int:\n    x: int = 2\n    return x << 1\n',
                      'def main() -> int:\n    x: int = 2\n    return 1 >> x\n'])
    return texts


def reject_cases(binary,wd):
    counts={}
    for lang,ext in [('rust','rs'),('python','py'),('c','c')]:
        texts=rejection_fragments(lang) if lang!='c' else [
            'int64_t main(void){return 1 << 2;}\n',
            'int64_t main(void){return -7 >> 1;}\n',
        ]
        failed=[]
        for i,text in enumerate(texts):
            src=wd/f'reject-{lang}-{i}.{ext}';src.write_bytes(text.encode('ascii'))
            dst=wd/f'rejected-{lang}-{i}.dur'
            p=subprocess.run([binary,'import-source',src,'--from',lang,'--out',dst],cwd=wd,capture_output=True,timeout=30)
            if p.returncode==0 or dst.exists() or p.stdout:
                failed.append(i)
        counts[lang]={'tested':len(texts),'unexpected_acceptances':failed,'passed':not failed}
    return counts


def suite(binary,cc,rustc,llvm_bin=None,mutant=False):
    all_cases=cases()
    out={'binary_sha256':t.digest(binary.read_bytes()),'vectors':len(all_cases),'batch_size':BATCH,
         'negative_control':mutant,'llvm_requested':llvm_bin is not None,'observations':{},
         'roundtrips':{},'cross_language_ir_batches':0,'passed':True}
    expected_mismatches=sum(expect(c)!=expect(altered_case(c,mutant)) for c in all_cases)
    out['expected_mismatches']=expected_mismatches
    def compare(key,batch,actual):
        original=[expect(c) for c in batch]
        goal=[expect(altered_case(c,mutant)) for c in batch]
        intended={i for i,(a,b) in enumerate(zip(original,goal)) if a!=b}
        errors={i for i,(a,b) in enumerate(zip(actual,original)) if a!=b}
        unexpected={i for i,(a,b) in enumerate(zip(actual,goal)) if a!=b}
        okay=len(actual)==len(batch) and errors==intended and not unexpected
        row=out['observations'].setdefault(key,{'tested':0,'mismatches':0,'unexpected':[],'passed':True})
        row['tested']+=len(actual);row['mismatches']+=len(errors)
        row['unexpected'].extend(batch[i].name for i in sorted(unexpected | (errors^intended))[:10])
        row['passed'] &= okay;out['passed'] &= okay
    with tempfile.TemporaryDirectory(prefix='dur-foreign-literal-shifts-') as tmp:
        base=Path(tmp)
        rejectdir=base/'reject';rejectdir.mkdir()
        out['rejections']=reject_cases(binary,rejectdir)
        out['passed'] &= all(info['passed'] for info in out['rejections'].values())
        for begin in range(0,len(all_cases),BATCH):
            batch=all_cases[begin:begin+BATCH]
            rows=[(c.name,(),expect(c)) for c in batch]
            structures={}
            for lang,ext in [('rust','rs'),('python','py')]:
                wd=base/f'{lang}-{begin}';wd.mkdir()
                src=wd/('input.'+ext);src.write_bytes(source(batch,lang,mutant).encode('ascii'))
                compare(lang+'_original',batch,native_original(wd,lang,batch,mutant,rustc))
                t.run([binary,'import-source',src,'--from',lang,'--out','imported.dur'],wd)
                t.run([binary,'ir','imported.dur','--out','fixture.durir'],wd)
                wire=(wd/'fixture.durir').read_bytes()
                if wire.splitlines()[0]!=b'DURIR 7 i64-checked':raise ValueError('safe imported shifts must retain IR7')
                # Every test function has exactly one genuine shift op;
                # no replacing the witness with a precomputed literal.
                shift_rows=sum(row in (b'shl',b'shr') for row in wire.splitlines())
                if shift_rows!=len(batch):raise ValueError('missing or extra shift row')
                structures[lang]=tr.structural_ir(wire)
                def vm_values(route):return [tv.normalize(tv.observe(binary,route,c.name,())) for c in batch]
                compare(lang+'_imported_vm',batch,vm_values(wd))
                for target,values in ir4.execute_exports(binary,wd,rows,cc,rustc):
                    compare(lang+'_imported_'+target,batch,values)
                if llvm_bin is not None:
                    compare(lang+'_imported_llvm_host',batch,ir6.llvm_results(binary,wd,rows,cc,llvm_bin))
                recover=wd/'recover';recover.mkdir()
                t.run([binary,'recover',wd/'fixture.durir','--out','recovered.dur'],recover)
                restored=t.run([binary,'ir','recovered.dur'],recover)
                (recover/'fixture.durir').write_bytes(restored)
                equal=structures[lang]==tr.structural_ir(restored)
                counts=out['roundtrips'].setdefault(lang,{'tested':0,'equal':0})
                counts['tested']+=1;counts['equal']+=int(equal);out['passed'] &= equal
                compare(lang+'_recovered_vm',batch,vm_values(recover))
            equal=structures['rust']==structures['python']
            out['cross_language_ir_batches']+=int(equal);out['passed'] &= equal
    out['batches']=(len(all_cases)+BATCH-1)//BATCH
    if mutant and not expected_mismatches:out['passed']=False
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dur',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc')
    p.add_argument('--llvm-bin',type=Path,help='optional native host LLVM lane')
    p.add_argument('--negative-control',action='store_true');p.add_argument('--report',type=Path)
    a=p.parse_args()
    try:report=suite(a.dur.resolve(strict=True),a.cc,a.rustc,a.llvm_bin,a.negative_control)
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as e:report={'passed':False,'error':str(e)}
    text=json.dumps(report,indent=2,sort_keys=True)+'\n'
    if a.report:a.report.write_text(text,encoding='utf-8')
    print(text,end='')
    return 0 if report['passed'] else 1


if __name__=='__main__':sys.exit(main())
