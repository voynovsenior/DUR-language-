#!/usr/bin/env python3
"""Representative native re-export regression for expanded Python source import."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import acceptance25 as a


def qualify(binary,cc,rustc,go):
    binary=binary.resolve(strict=True)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import trinity_ir8 as tr
    allrows=a.py_cases()
    # Deterministic first/middle/last boundaries plus every source function's
    # mutation witness; keep repeated selectable input only once.
    rows=[]
    for name in dict.fromkeys(r.name for r in allrows):
        group=[r for r in allrows if r.name==name]
        indices={0,len(group)//2,len(group)-1}
        changed=[i for i,r in enumerate(group) if not a.same(r.result,a.py_oracle(name,r.args,True))]
        if changed:indices.update((changed[0],changed[-1]))
        rows.extend(group[i] for i in sorted(indices))
    out={'binary_sha256':a.sha(binary.read_bytes()),'vectors':len(rows),'proof':False,'observations':{}}
    old=tr.BOOL_FNS;tr.BOOL_FNS={r.name for r in rows if type(r.result) is bool}
    try:
        with tempfile.TemporaryDirectory(prefix='dur-ir8-python-native-') as tmp:
            root=Path(tmp)
            for mutant in (False,True):
                wd=root/('mutant' if mutant else 'positive');wd.mkdir()
                original=wd/'source.py';original.write_text(a.python_mutant(a.PYTHON) if mutant else a.PYTHON,encoding='ascii')
                imported=wd/'imported.dur';imported.write_bytes(a.invoke([binary,'typed','import-source',original,'--from','python'],wd))
                ir=wd/'source.durir';ir.write_bytes(a.invoke([binary,'typed','ir',imported],wd))
                want=[a.py_oracle(r.name,r.args,mutant) for r in rows];baseline=[r.result for r in rows]
                desired={i for i,(x,y) in enumerate(zip(baseline,want)) if not a.same(x,y)}
                route={}
                for lang in ('c','rust','python','go'):
                    vals=tr.native_results(binary,ir,rows,lang,cc,rustc,go)
                    wrong={i for i,(x,y) in enumerate(zip(vals,want)) if not a.same(x,y)}
                    diff={i for i,(x,y) in enumerate(zip(vals,baseline)) if not a.same(x,y)}
                    if len(vals)!=len(rows) or wrong or diff!=desired:raise AssertionError((lang,mutant,wrong,diff^desired))
                    route[lang]={'tested':len(vals),'expected_mismatches':len(desired),'mismatches':len(diff),'unexpected':[]}
                out['observations'][wd.name]=route
    finally:tr.BOOL_FNS=old
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--cc',default='cc');p.add_argument('--rustc',default='rustc');p.add_argument('--go',required=True);p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.cc,args.rustc,args.go);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as f:f.write(text)
    print(text,end='')
if __name__=='__main__':main()
