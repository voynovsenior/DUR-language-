#!/usr/bin/env python3
"""Independent overlap regression: plans are read-only, writes must avoid registry."""
import argparse,hashlib,json,os,stat,subprocess,tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=30)
    def prior(*a):
        r=run(ref,*a);assert r.returncode==0 and not r.stderr,r;return r.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-overlap-') as td:
        base=Path(td)
        def make(root,name):
            root.mkdir(exist_ok=True,parents=True);(root/'dur.project').write_bytes(f'DURPROJECT 2\nname {name}\nversion 1.0.0\nprofile typed\nentry main.dur\n'.encode());(root/'main.dur').write_bytes(b'int main(){return 42;}');prior('project','lock',root);return H((root/'dur.lock').read_bytes())
        pkg=base/'package';pin=make(pkg,'pkg');prior('project','build',pkg);prior('project','pack',pkg,'--lock-sha256',pin,'--budget','100');raw=(pkg/'project.durpkg').read_bytes();pv=H(raw)
        def setup(app,registry):
            lock=make(app,'app');registry.mkdir(exist_ok=True,parents=True);old=f'DURDEPS 1\nproject-lock {lock}\n'.encode();(app/'dur.deps').write_bytes(old);(registry/f'{pv}.durpkg').write_bytes(raw);return lock,H(old),old+f'package pkg 1.0.0 {pv}\n'.encode()
        def command(exe,op,app,reg,lock,old):return run(exe,'project',op,app,'--lock-sha256',lock,'--deps-sha256',old,'--registry',reg,'--budget','100','--add','pkg','1.0.0',pv)
        def assert_plan(app,reg,lock,old,expected):
            for exe in exes:
                before=snapshot(base);r=command(exe,'deps-edit-plan',app,reg,lock,old);assert r.returncode==0 and not r.stderr and r.stdout==expected,r;assert snapshot(base)==before;add('overlap_read_only_plan')
        def assert_refuse(app,reg,lock,old):
            for exe in exes:
                before=snapshot(base);r=command(exe,'deps-edit-lock',app,reg,lock,old);assert r.returncode!=0 and r.stderr and b'inside registry root' in r.stderr and not r.stdout,r;assert snapshot(base)==before;add('overlap_no_write_refusal')
        for i in range(2):
            reg=base/f'overlap-{i}';app=reg if i==0 else reg/'nested'/'app';lock,old,expected=setup(app,reg);assert_plan(app,reg,lock,old,expected);assert_refuse(app,reg,lock,old)
            if i==1 and os.name!='nt':
                alias=base/'alias-project-ancestor';alias.symlink_to(reg/'nested',target_is_directory=True);assert_plan(alias/'app',reg,lock,old,expected);assert_refuse(alias/'app',reg,lock,old)
                parent_alias=base/'alias-parent';parent_alias.symlink_to(base,target_is_directory=True);assert_plan(app,parent_alias/reg.name,lock,old,expected);assert_refuse(app,parent_alias/reg.name,lock,old)
        for app,reg in [(base/'disjoint-app',base/'disjoint-reg'),(base/'registry-within-app',base/'registry-within-app'/'registry')]:
            lock,old,expected=setup(app,reg);assert_plan(app,reg,lock,old,expected)
            for exe in exes:
                before=snapshot(reg);active=(app/'dur.deps').read_bytes();r=command(exe,'deps-edit-lock',app,reg,lock,old);assert r.returncode==0 and not r.stderr,r;assert snapshot(reg)==before and (app/'dur.deps').read_bytes()==active and (app/'dur.deps.next').read_bytes()==expected;add('safe_nonoverlap_publication');(app/'dur.deps.next').unlink()
        assert not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-dpm-deps-edit-authority-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
