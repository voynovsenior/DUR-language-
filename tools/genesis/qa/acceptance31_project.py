#!/usr/bin/env python3
"""Independent read-only DPM external lock-pin authority / bounded execution."""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
from pathlib import Path
import tempfile
import acceptance31 as a

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def snapshot(root):
    # No symlink following; only synthetic local fixtures.
    return tuple((str(p.relative_to(root)),('link',str(p.readlink())) if p.is_symlink() else ('file',p.read_bytes()) if p.is_file() else ('dir',None)) for p in sorted(root.iterdir()))

def qualify(binary,reference,reference_supports_pinned=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();details={}
    def check(ok,k,why):
        if not ok:raise AssertionError((k,why))
        counts[k]+=1
    with tempfile.TemporaryDirectory(prefix='dur-dpm-pin-qa-') as td:
        root=Path(td)
        def project(name,entry,helper=None):
            p=root/name;p.mkdir()
            (p/'dur.project').write_text(f'DURPROJECT {3 if helper else 2}\nname {name}\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module helper.dur\n' if helper else ''),encoding='ascii')
            (p/'main.dur').write_text(entry,encoding='ascii')
            if helper:(p/'helper.dur').write_text(helper,encoding='ascii')
            return p
        def invoke(op,p,*args,exe=binary,reject=False):
            return a.invoke([exe,'typed','project',op,p,*args],root,reject=reject)
        def lock_build(p):
            invoke('lock',p);invoke('build',p)
            pin=sha(p/'dur.lock')
            return pin
        def observed(op,p,pin,budget,*,reject=False,exe=binary):
            before=snapshot(p) if p.is_dir() and not p.is_symlink() else None
            raw=invoke(op,p,'--lock-sha256',pin,'--budget',str(budget),reject=reject,exe=exe)
            if before is not None:check(before==snapshot(p),'readonly',op)
            if reject:return raw
            report=json.loads(raw)
            check(report['profile']=='genesis-typed-project-verified-v1' and report['lock_sha256']==pin and report['ir_sha256']==sha(p/'project.durir') and report['artifact_verified'] is True and report['function']=='main' and report['budget']==int(budget) and report['scope']=='pure typed IR; not authentication or OS isolation','authority-fields',op)
            return report
        def verify_then_run(p,pin,want,trap=None):
            v=observed('verify',p,pin,65536)
            check(v['executed'] is False and not {'outcome','value','trap','fuel_used'}&v.keys(),'no-execution','verify evidence only')
            limit=v['max_fuel']
            check(1<=limit<=65536,'fuel-bound',limit)
            r=observed('run-verified',p,pin,limit)
            check(r['executed'] is True and r['fuel_used']<=limit and r['max_fuel']==limit,'bounded-execution',r)
            if trap:
                check(r['outcome']=='trapped' and r['trap']['kind']==trap and 'value' not in r,'trap-outcome',r)
            else:check(r['outcome']=='returned' and r['value']=={'int':str(want)} and 'trap' not in r,'return-outcome',r)
            if limit>1:
                observed('verify',p,pin,limit-1,reject=True);observed('run-verified',p,pin,limit-1,reject=True);check(True,'budget-failclosed',limit)
            details[p.name]={'pin':pin,'ir_sha256':r['ir_sha256'],'max_fuel':limit,'fuel_used':r['fuel_used'],'outcome':r['outcome']}
        # DPM2 actual new array, plus DPM3 function-only cross-module source.
        local=project('array-lock','int twice(int x){return x+x;} int main(){int[2] a=[twice(21),0];return a[0];}')
        pin=lock_build(local);verify_then_run(local,pin,42)
        multi=project('multi-lock','int main(){return helper(21);}', 'int helper(int x){return x+x;}')
        original=lock_build(multi);verify_then_run(multi,original,42)
        # Historical phase33 lacked the authority command. Starting with
        # phase34, match the exact prior report on the same immutable fixture.
        for op in ('verify','run-verified'):
            if reference_supports_pinned:
                current=observed(op,multi,original,100)
                prior=observed(op,multi,original,100,exe=reference)
                check(current==prior,'baseline-exact',op)
            else:
                observed(op,multi,original,100,reject=True,exe=reference);check(True,'baseline-refusal',op)
        # Treat externally supplied old SHA as trust anchor even after a
        # malicious actor regenerates valid lock and IR for modified source.
        (multi/'helper.dur').write_text('int helper(int x){return x+x+1;}')
        for op in ('verify','run-verified'):observed(op,multi,original,100,reject=True)
        for f in ('dur.lock','project.durir'):(multi/f).unlink()
        replaced=lock_build(multi)
        check(original!=replaced,'authority-change','independent SHA differs')
        for op in ('verify','run-verified'):observed(op,multi,original,100,reject=True)
        verify_then_run(multi,replaced,43);check(True,'new-authority-only','explicitly trusted replacement pin')
        # Verify exact artifact presence / bytes, not just lock and sources.
        art=multi/'project.durir';exact=art.read_bytes()
        for changed in (None,b'X'+exact[1:],exact+b'\n'):
            art.unlink()
            if changed is not None:art.write_bytes(changed)
            for op in ('verify','run-verified'):observed(op,multi,replaced,100,reject=True)
            if not art.exists():art.write_bytes(exact)
            check(True,'artifact-refusal',str(changed is None))
        art.write_bytes(exact)
        for key in ('dur.lock','project.durir','helper.dur','dur.project'):
            path=multi/key;bak=multi/(key+'.bak');path.rename(bak)
            for op in ('verify','run-verified'):observed(op,multi,replaced,100,reject=True)
            path.symlink_to(bak.name)
            for op in ('verify','run-verified'):observed(op,multi,replaced,100,reject=True)
            path.unlink();bak.rename(path);check(True,'missing-symlink-refusal',key)
        alias=root/'alias';alias.symlink_to(multi,target_is_directory=True)
        for op in ('verify','run-verified'):observed(op,alias,replaced,100,reject=True)
        check(True,'root-alias-refusal','symlink root')
        for badpin in ('','0'*64,'A'*64,'a'*63,'g'*64,replaced+' '):
            for op in ('verify','run-verified'):observed(op,multi,badpin,100,reject=True)
            check(True,'pin-refusal',badpin)
        for budget in ('0','65537','-1','+1','001','1 ','99999999999'):
            for op in ('verify','run-verified'):observed(op,multi,replaced,budget,reject=True)
            check(True,'budget-refusal',budget)
        trap=project('trap-lock','int main(){int[2] a=[1/0,42];return a[1];}')
        trusted=lock_build(trap);verify_then_run(trap,trusted,None,'division_by_zero')
        # Execution and verification refusals must not alter any file bytes.
        for p in (local,multi,trap):
            check(sha(p/'dur.lock')==details[p.name]['pin'] and sha(p/'project.durir')==details[p.name]['ir_sha256'],'final-inventory',p.name)
    return {'binary_sha256':sha(binary),'reference_sha256':sha(reference),'counts':dict(counts),'fixtures':details,'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--reference-supports-pinned',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.reference_supports_pinned);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
