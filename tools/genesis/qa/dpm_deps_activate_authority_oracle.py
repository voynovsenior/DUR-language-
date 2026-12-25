#!/usr/bin/env python3
"""Independent nested/ancestor-alias output refusal for the activation boundary."""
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
        c=run(ref,*a);assert c.returncode==0 and not c.stderr,c;return c.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-activate-overlap-') as td:
        base=Path(td)
        def make(root,name):
            root.mkdir(exist_ok=True,parents=True);(root/'dur.project').write_bytes(f'DURPROJECT 2\nname {name}\nversion 1.0.0\nprofile typed\nentry main.dur\n'.encode());(root/'main.dur').write_bytes(b'int main(){return 42;}');prior('project','lock',root);return H((root/'dur.lock').read_bytes())
        pkg=base/'package';pin=make(pkg,'pkg');prior('project','build',pkg);prior('project','pack',pkg,'--lock-sha256',pin,'--budget','100');raw=(pkg/'project.durpkg').read_bytes();pv=H(raw)
        def setup(app,registry):
            lock=make(app,'app');registry.mkdir(exist_ok=True,parents=True);old=f'DURDEPS 1\nproject-lock {lock}\n'.encode();new=old+f'package pkg 1.0.0 {pv}\n'.encode();(app/'dur.deps').write_bytes(old);(app/'dur.deps.next').write_bytes(new);(registry/f'{pv}.durpkg').write_bytes(raw);return lock,H(old),H(new)
        def command(exe,app,reg,lock,old,new,out):return run(exe,'project','deps-activate',app,'--lock-sha256',lock,'--deps-sha256',old,'--proposed-sha256',new,'--registry',reg,'--budget','100','--into',out)
        def refuse(app,reg,lock,old,new,out):
            for exe in exes:
                before=snapshot(base);r=command(exe,app,reg,lock,old,new,out);assert r.returncode!=0 and r.stderr and not r.stdout,r;assert snapshot(base)==before;add('overlap_no_write_refusal')
        def allow(app,reg,lock,old,new,prefix):
            for i,exe in enumerate(exes):
                out=base/f'{prefix}-{i}';before=snapshot(app);outside=snapshot(reg);r=command(exe,app,reg,lock,old,new,out);assert r.returncode==0 and not r.stderr,r;assert snapshot(app)==before and snapshot(reg)==outside;assert H((out/'dur.deps').read_bytes())==new and H((out/'dur.lock').read_bytes())==lock;add('outside_output_success')
        app=base/'app';reg=base/'registry';lock,old,new=setup(app,reg);(app/'sub').mkdir();(reg/'sub').mkdir()
        for dest in (app/'out',reg/'out',app/'sub'/'out',reg/'sub'/'out'):refuse(app,reg,lock,old,new,dest)
        if os.name!='nt':
            app_alias=base/'app-alias';app_alias.symlink_to(app,target_is_directory=True);reg_alias=base/'reg-alias';reg_alias.symlink_to(reg,target_is_directory=True)
            # Parent is ordinary directory; only an ancestor is a symlink.
            refuse(app,reg,lock,old,new,app_alias/'sub'/'out');refuse(app,reg,lock,old,new,reg_alias/'sub'/'out')
            # Alias input root via ordinary final directory, not direct symlink.
            alias_parent=base/'parent-alias';alias_parent.symlink_to(base,target_is_directory=True);refuse(alias_parent/'app',reg,lock,old,new,app/'sub'/'out');refuse(app,alias_parent/'registry',lock,old,new,reg/'sub'/'out')
        allow(app,reg,lock,old,new,'ordinary')
        for index in range(3):
            common=base/f'common-{index}'
            if index==0:app=reg=common
            elif index==1:reg=common;app=common/'app'
            else:app=common;reg=common/'registry'
            lock,old,new=setup(app,reg);(app/'child').mkdir();(reg/'rchild').mkdir();refuse(app,reg,lock,old,new,app/'child'/'out');refuse(app,reg,lock,old,new,reg/'rchild'/'out');allow(app,reg,lock,old,new,f'overlapping-input-{index}')
        assert not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-dpm-deps-activate-authority-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
