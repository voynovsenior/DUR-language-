#!/usr/bin/env python3
"""Independent finite VM witnesses for the scoped typed i64 neutral proof checker."""
import argparse
import itertools
import json
from pathlib import Path
import sys
import tempfile
import acceptance27 as a


def expected(x,y):
    if y==0:return 'division_by_zero'
    if x==a.MIN and y==-1:return 'overflow'
    q=abs(x)//abs(y)
    return -q if (x<0)!=(y<0) else q


def observed(binary,path,x,y):
    r=json.loads(a.invoke([binary,'typed','run',path,'--function','f','--arg',str(x),'--arg',str(y)],path.parent))
    if r['outcome']=='trapped':return r['trap']['kind']
    return a.value(r)


def qualify(binary):
    binary=binary.resolve(strict=True)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'sentinel'))
    import verify_ir_equivalence as l4
    inputs=list(itertools.product(a.EDGES,repeat=2))
    identities=['0+E','E+0','E-0','1*E','E*1','E/1','0|E','E|0','0^E','E^0','E<<0','E>>0']
    counts={'verified_source_pairs':0,'actual_vm_observations':0,'verified_wire_pairs':0,'unknown_with_counterexample':0}
    with tempfile.TemporaryDirectory(prefix='dur-ir8-l4-independent-') as td:
        root=Path(td)
        def make(name,expr):
            src=root/(name+'.dur');src.write_text(f'int f(int x,int y){{return {expr};}} int main(){{return 0;}}')
            wire=src.with_suffix('.durir');wire.write_bytes(a.invoke([binary,'typed','ir',src],root));return src,wire
        after,aw=make('after','x/y')
        for i,identity in enumerate(identities):
            before,bw=make('before'+str(i),identity.replace('E','(x/y)'))
            proof=l4.compare_files(bw,aw,'f',binary,before,after)
            if proof['status']!='VERIFIED_EQUIVALENT' or not proof['source_replay_match']:raise AssertionError((identity,proof))
            counts['verified_source_pairs']+=1
            for x,y in inputs:
                want=expected(x,y)
                for wire in (bw,aw):
                    v=observed(binary,wire,x,y)
                    if not a.same(v,want):raise AssertionError((identity,x,y,want,v))
                    counts['actual_vm_observations']+=1
        # Canonical direct const -1 is admitted by checker, but source spelling
        # lowers to const1/neg, so these pair checks deliberately omit replay.
        for i,rows in enumerate([['arg 0','arg 1','div','const -1','bitand'],['const -1','arg 0','arg 1','div','bitand']]):
            wire=root/('wire'+str(i)+'.durir')
            wire.write_text('DURIR 8 i64-bool-checked\nfn f 0 1 i64 x:i64 y:i64\n'+'\n'.join(rows)+'\nret\nend\nfn main 2 3 i64\nconst 0\nret\nend\n')
            proof=l4.compare_files(wire,aw,'f')
            if proof['status']!='VERIFIED_EQUIVALENT':raise AssertionError(proof)
            counts['verified_wire_pairs']+=1
            for x,y in inputs:
                for p in (wire,aw):
                    v=observed(binary,p,x,y)
                    if not a.same(v,expected(x,y)):raise AssertionError((rows,x,y,v))
                    counts['actual_vm_observations']+=1
        for i,(before,after_expr,args) in enumerate([('x/y*0','0',(1,0)),('(x/y)+(x<<y)','(x<<y)+(x/y)',(a.MIN,-1)),('x/(-1)','x',(a.MIN,1)),('x<<64','x',(1,0))]):
            _,bw=make('negative-before'+str(i),before);_,other=make('negative-after'+str(i),after_expr)
            proof=l4.compare_files(bw,other,'f')
            if proof['status']!='UNKNOWN':raise AssertionError(proof)
            left=observed(binary,bw,*args);right=observed(binary,other,*args)
            if a.same(left,right):raise AssertionError((before,after_expr,args,left,right))
            counts['unknown_with_counterexample']+=1;counts['actual_vm_observations']+=2
    return {'binary_sha256':a.sha(binary.read_bytes()),'counts':counts,'proof_scope':'checker selected pure i64 neutral identity; finite VM oracle evidence only'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as f:f.write(text)
    print(text,end='')
