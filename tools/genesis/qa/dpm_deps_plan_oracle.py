#!/usr/bin/env python3
"""Independent canonical dependency-list planner/publication and prior audit checks."""
import argparse, hashlib, json, os, stat, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def canonical(lock,rows):return (f'DURDEPS 1\nproject-lock {lock}\n'+''.join(f'package {name} {version} {pin}\n' for name,version,pin in sorted(rows))).encode()
def qualify(exes,reference):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def invoke(exe,*args):return subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    def ref(*args):
        r=invoke(reference,*args);assert r.returncode==0 and not r.stderr,r;add('prior_native_invocation');return r.stdout
    def run(exe,op,root,lock,registry,budget,rows,*extra):
        flags=[v for row in rows for v in ('--package',*row)];return invoke(exe,'project',op,root,'--lock-sha256',lock,'--registry',registry,'--budget',budget,*flags,*extra)
    with tempfile.TemporaryDirectory(prefix='dur-dpm-deps-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();packages={}
        def make(name,version,fmt):
            root=base/name;root.mkdir();manifest=(f'DURPROJECT {fmt}\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n'+('module util.dur\n' if fmt==3 else '')).encode();(root/'dur.project').write_bytes(manifest);(root/'main.dur').write_bytes(b'int main(){return helper(40);}' if fmt==3 else b'int main(){return 42;}')
            if fmt==3:(root/'util.dur').write_bytes(b'int helper(int x){return x+2;}')
            ref('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        for i in range(9):
            name=f'pkg-{i}';version=f'1.2.{i}';root,lock=make(name,version,2 if i%2==0 else 3);ref('project','build',root);ref('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);(registry/f'{pin}.durpkg').write_bytes(raw);packages[name]=(version,pin,raw)
        project,lock=make('app','1.0.0',3);deps=project/'dur.deps';rows=[(n,v,p) for n,(v,p,_) in packages.items()]
        def check_plan(selected):
            before=snapshot(base);expected=canonical(lock,selected)
            for exe in exes:
                for order in [selected,list(reversed(selected))]:
                    r=run(exe,'deps-plan',project,lock,registry,'100',order);assert r.returncode==0 and not r.stderr and r.stdout==expected,r;assert snapshot(base)==before;add('canonical_read_only_plan')
            return expected
        def refuse(op,selected,lockarg=lock,reg=registry,budget='100',extra=()):
            before=snapshot(base)
            for exe in exes:
                r=run(exe,op,project,lockarg,reg,budget,selected,*extra);assert r.returncode!=0 and r.stderr and not r.stdout,r;assert snapshot(base)==before;add('no_write_refusal')
        def publish(selected,which):
            expected=check_plan(selected);before=snapshot(project);outside=snapshot(registry);r=run(exes[which],'deps-lock',project,lock,registry,'100',list(reversed(selected)));assert r.returncode==0 and not r.stderr,r
            data=json.loads(r.stdout);assert data=={'profile':'genesis-typed-dependency-lock-v1','project':'app','version':'1.0.0','project_lock_sha256':lock,'deps_sha256':H(expected),'dependency_count':len(selected),'total_package_bytes':sum(len(packages[n][2]) for n,_,_ in selected),'budget_per_package':100,'file':'dur.deps','linked':False,'resolved_transitively':False,'signature_verified':False,'executed':False,'wrote_files':True},data
            assert deps.read_bytes()==expected and snapshot(registry)==outside;after=snapshot(project);assert set(after)-set(before)=={'dur.deps'};assert all(before[k]==after[k] for k in before if k!='.');add('atomic_publication')
            # Exact previous audit must consume produced bytes; candidate audit must match.
            args=('project','audit',project,'--lock-sha256',lock,'--deps-sha256',H(expected),'--registry',registry,'--budget','100');before=snapshot(base);prior=ref(*args);assert snapshot(base)==before
            for exe in exes:
                x=invoke(exe,*args);assert not x.stderr and x.stdout==prior and x.returncode==0,x;assert snapshot(base)==before;add('prior_audit_byte_exact')
            refuse('deps-lock',selected);check_plan(selected);deps.unlink()
        for i,selected in enumerate([[],rows[:1],rows[:3],rows[:8]]):publish(selected,i%2)
        # Existing malformed sidecar does not block a read-only plan; write refuses it.
        deps.write_bytes(b'old malformed list');check_plan(rows[:2]);refuse('deps-lock',rows[:2]);deps.unlink()
        for selected in [rows, [rows[0],rows[0]], [rows[0],('zz',rows[0][1],rows[0][2])], [('Bad',rows[0][1],rows[0][2])], [(rows[0][0],'01.2.3',rows[0][2])], [(rows[0][0],'1.0.0',rows[0][2])], [('wrong-name',rows[0][1],rows[0][2])], [(rows[0][0],rows[0][1],'0'*64)], [(rows[0][0],rows[0][1],rows[0][2].upper())]]:
            refuse('deps-plan',selected);refuse('deps-lock',selected)
        for op in ['deps-plan','deps-lock']:
            refuse(op,rows[:1],lockarg='0'*64);refuse(op,rows[:1],reg=base/'missing');refuse(op,rows[:1],budget='1');refuse(op,rows[:1],budget='01');refuse(op,rows[:1],extra=('--package','incomplete'));refuse(op,rows[:1],extra=('--out',base/'forbidden.json'));assert not (base/'forbidden.json').exists()
        name,version,pin=rows[0];file=registry/f'{pin}.durpkg';raw=file.read_bytes();file.write_bytes(raw+b'x');refuse('deps-plan',rows[:1]);refuse('deps-lock',rows[:1]);file.write_bytes(raw)
        bad=raw+b'x';bad_pin=H(bad);(registry/f'{bad_pin}.durpkg').write_bytes(bad);refuse('deps-lock',[(name,version,bad_pin)]);(registry/f'{bad_pin}.durpkg').unlink()
        source=project/'main.dur';original=source.read_bytes();source.write_bytes(original+b' ');refuse('deps-plan',rows[:1]);refuse('deps-lock',rows[:1]);source.write_bytes(original)
        file.unlink();refuse('deps-lock',rows[:1]);file.mkdir();refuse('deps-lock',rows[:1]);file.rmdir();file.write_bytes(raw)
        if os.name!='nt':
            file.unlink();file.symlink_to(base/name/'project.durpkg');refuse('deps-lock',rows[:1]);file.unlink();file.write_bytes(raw)
            linked=base/'linked-registry';linked.symlink_to(registry,target_is_directory=True);refuse('deps-plan',rows[:1],reg=linked)
            outside=base/'outside';outside.write_bytes(b'data');deps.symlink_to(outside);refuse('deps-lock',rows[:1]);deps.unlink();assert outside.read_bytes()==b'data'
        assert not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-dependency-lock-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'passed':True},indent=2,sort_keys=True))
