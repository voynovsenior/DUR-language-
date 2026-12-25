#!/usr/bin/env python3
"""Independent exact local dependency intent plan/publication, no mutation of active list."""
import argparse, hashlib, json, os, shutil, stat, subprocess, tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def canonical(lock,rows):return (f'DURDEPS 1\nproject-lock {lock}\n'+''.join(f'package {n} {v} {p}\n' for n,v,p in sorted(rows))).encode()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def invoke(exe,*args):return subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    def reference(*args):
        r=invoke(ref,*args);assert r.returncode==0 and not r.stderr,r;add('prior_native_invocation');return r.stdout
    with tempfile.TemporaryDirectory(prefix='dur-deps-edit-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();sizes={};rows=[]
        def make(folder,name,version,body=b'int main(){return 42;}'):
            root=base/folder;root.mkdir();(root/'dur.project').write_text(f'DURPROJECT 2\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n',encoding='ascii',newline='\n');(root/'main.dur').write_bytes(body);reference('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        def package(folder,name,version,body=b'int main(){return 42;}'):
            root,lock=make(folder,name,version,body);reference('project','build',root);reference('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);(registry/f'{pin}.durpkg').write_bytes(raw);sizes[pin]=len(raw);return name,version,pin
        for i in range(9):rows.append(package(f'pkg-{i}',f'pkg-{i}',f'1.2.{i}'))
        replacement=package('p0-new','pkg-0','2.0.0',b'int main(){return 43;}')
        same_version=package('p0-equiv-version','pkg-0','1.2.0',b'int main(){return 44;}')
        project,lock=make('app','app','1.0.0');deps=project/'dur.deps';dest=project/'dur.deps.next';active=[];old_pin=''
        def activate(selected):
            nonlocal active,old_pin
            active=list(selected);raw=canonical(lock,active);deps.write_bytes(raw);old_pin=H(raw)
            # Prior audit validates the independently constructed active fixture.
            reference('project','audit',project,'--lock-sha256',lock,'--deps-sha256',old_pin,'--registry',registry,'--budget','100')
        def run(exe,op,flags,*,lockarg=None,depsarg=None,reg=None,budget='100'):
            return invoke(exe,'project',op,project,'--lock-sha256',lock if lockarg is None else lockarg,'--deps-sha256',old_pin if depsarg is None else depsarg,'--registry',registry if reg is None else reg,'--budget',budget,*flags)
        def refuse(flags,*,only=None,**kw):
            for op in (only,) if only else ('deps-edit-plan','deps-edit-lock'):
                before=snapshot(base)
                for exe in exes:
                    r=run(exe,op,flags,**kw);assert r.returncode!=0 and r.stderr and not r.stdout,r;assert snapshot(base)==before;add('no_write_refusal')
        def plan(flags,after):
            expected=canonical(lock,after);before=snapshot(base)
            for exe in exes:
                r=run(exe,'deps-edit-plan',flags);assert r.returncode==0 and not r.stderr and r.stdout==expected,r;assert snapshot(base)==before;add('canonical_read_only_plan')
            return expected
        def publish(flags,after,which,action):
            expected=plan(flags,after);before=snapshot(project);outside=snapshot(registry);r=run(exes[which],'deps-edit-lock',flags);assert r.returncode==0 and not r.stderr,r
            decoded=json.loads(r.stdout);assert decoded=={'profile':'genesis-typed-dependency-edit-v1','project':'app','version':'1.0.0','action':action,'project_lock_sha256':lock,'previous_deps_sha256':old_pin,'proposed_deps_sha256':H(expected),'dependency_count':len(after),'total_package_bytes':sum(sizes[p] for _,_,p in after),'budget_per_package':100,'file':'dur.deps.next','active_dependencies_changed':False,'linked':False,'resolved_transitively':False,'signature_verified':False,'executed':False,'wrote_files':True},decoded
            assert dest.read_bytes()==expected and snapshot(registry)==outside;current=snapshot(project);assert set(current)-set(before)=={'dur.deps.next'} and all(current[k]==before[k] for k in before if k!='.');add('atomic_no_clobber_publication')
            # Prior audit consumes staged canonical bytes in explicitly separate scratch project.
            reviewed=base/'reviewed';shutil.copytree(project,reviewed);(reviewed/'dur.deps').write_bytes(expected);(reviewed/'dur.deps.next').unlink()
            args=('project','audit',reviewed,'--lock-sha256',lock,'--deps-sha256',H(expected),'--registry',registry,'--budget','100');check_before=snapshot(reviewed);prior=reference(*args);assert snapshot(reviewed)==check_before
            for exe in exes:
                x=invoke(exe,*args);assert x.returncode==0 and not x.stderr and x.stdout==prior,x;assert snapshot(reviewed)==check_before;add('proposed_prior_audit_exact')
            shutil.rmtree(reviewed);refuse(flags,only='deps-edit-lock');plan(flags,after);dest.unlink();assert deps.read_bytes()==canonical(lock,active)
        add0=('--add',*rows[0]);remove0=('--remove',*rows[0]);update0=('--update',*rows[0],replacement[1],replacement[2]);
        activate([]);publish(add0,[rows[0]],0,'add');refuse(remove0);refuse(update0)
        activate([rows[0]]);publish(remove0,[],1,'remove');publish(update0,[replacement],0,'update');refuse(add0)
        activate(rows[:3]);publish(('--add',*rows[8]),rows[:3]+[rows[8]],1,'add');publish(remove0,rows[1:3],0,'remove');publish(update0,[replacement,*rows[1:3]],1,'update')
        activate(rows[:8]);refuse(('--add',*rows[8]));publish(remove0,rows[1:8],0,'remove');publish(update0,[replacement,*rows[1:8]],1,'update')
        activate(rows[:2]);valid=('--add',*rows[2]);
        for flags in [('unknown',),(),('--add','Bad','1.2.0',rows[0][2]),('--add','other','01.2.0',rows[0][2]),('--add','other','1.2.0',rows[0][2]),('--add',rows[2][0],rows[2][1],rows[2][2].upper()),('--add',rows[2][0],rows[2][1],'0'*64),('--remove',rows[0][0],'9.9.9',rows[0][2]),('--remove',rows[0][0],rows[0][1],rows[1][2]),('--update',*rows[0],same_version[1],same_version[2]),('--update',*rows[0],replacement[1],rows[0][2]),('--update',*rows[0],replacement[1],rows[1][2]),('--update',*rows[0],replacement[1],'0'*64),('--update',rows[0][0],'8.0.0',rows[0][2],replacement[1],replacement[2]),(*valid,'--remove',*rows[0]),(*valid,'--out',base/'forbidden.out')]:refuse(flags)
        for kw in [{'lockarg':'0'*64},{'depsarg':'0'*64},{'depsarg':old_pin.upper()},{'reg':base/'missing'},{'budget':'1'},{'budget':'01'}]:refuse(valid,**kw)
        dest.write_bytes(b'old staged file');plan(valid,rows[:3]);refuse(valid,only='deps-edit-lock');dest.unlink();dest.mkdir();refuse(valid,only='deps-edit-lock');dest.rmdir()
        original=deps.read_bytes();deps.write_bytes(original+b' ');refuse(valid);refuse(valid,depsarg=H(deps.read_bytes()));deps.write_bytes(original)
        deps.unlink();refuse(valid);deps.write_bytes(original)
        source=project/'main.dur';source.write_bytes(source.read_bytes()+b' ');refuse(valid);source.write_bytes(b'int main(){return 42;}')
        # Removed package must still match its independently pinned old package bytes.
        for chosen,flags in [(rows[0],remove0),(rows[2],valid)]:
            package_file=registry/f'{chosen[2]}.durpkg';saved=package_file.read_bytes();package_file.write_bytes(saved+b'X');refuse(flags);package_file.unlink();refuse(flags);package_file.mkdir();refuse(flags);package_file.rmdir();package_file.write_bytes(saved)
        if os.name!='nt':
            outside=base/'outside';outside.write_bytes(b'synthetic outside fixture');dest.symlink_to(outside);refuse(valid,only='deps-edit-lock');dest.unlink();assert outside.read_bytes()==b'synthetic outside fixture'
            active_copy=base/'active-copy';active_copy.write_bytes(original);deps.unlink();deps.symlink_to(active_copy);refuse(valid);deps.unlink();deps.write_bytes(original);assert active_copy.read_bytes()==original
            linked=base/'linked-registry';linked.symlink_to(registry,target_is_directory=True);refuse(valid,reg=linked)
        assert not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'));assert not (base/'forbidden.out').exists()
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-dependency-edit-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
