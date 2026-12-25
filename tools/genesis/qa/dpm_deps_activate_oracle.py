#!/usr/bin/env python3
"""Independent new-directory activation and prior audit/IR/source reproduction oracle."""
import argparse, hashlib, json, os, stat, subprocess, tempfile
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
    def prior(*args):
        r=invoke(ref,*args);assert r.returncode==0 and not r.stderr,r;add('prior_native_invocation');return r.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-deps-activate-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();sizes={};rows=[]
        def make(folder,name,version,fmt=2,body=None):
            root=base/folder;root.mkdir();manifest=f'DURPROJECT {fmt}\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n'+('module a.dur\nmodule b.dur\n' if fmt==3 else '');(root/'dur.project').write_bytes(manifest.encode());(root/'main.dur').write_bytes(body or (b'int main(){return helper(40);}' if fmt==3 else b'int main(){return 42;}'))
            if fmt==3:(root/'a.dur').write_bytes(b'int helper(int x){return other(x)+1;}');(root/'b.dur').write_bytes(b'int other(int x){return x+1;}')
            prior('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        def package(folder,name,version,body=None):
            root,lock=make(folder,name,version,body=body);prior('project','build',root);prior('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);(registry/f'{pin}.durpkg').write_bytes(raw);sizes[pin]=len(raw);return name,version,pin
        for i in range(9):rows.append(package(f'pkg-{i}',f'pkg-{i}',f'1.2.{i}'))
        updated=package('updated','pkg-0','2.0.0',b'int main(){return 43;}');same_version=package('same-version','pkg-0','1.2.0',b'int main(){return 44;}')
        project=None;lock='';old_pin='';proposed_pin='';deps=None;candidate=None;expected=None;original_ir=None;source_files=None;max_fuel=None;number=0
        def setup(fmt,old,after,flags,artifact):
            nonlocal project,lock,old_pin,proposed_pin,deps,candidate,expected,original_ir,source_files,max_fuel,number
            number+=1;project,lock=make(f'app-{number}',f'app-{number}','1.0.0',fmt);prior('project','build',project);irfile=project/'project.durir';original_ir=irfile.read_bytes();max_fuel=json.loads(prior('project','verify',project,'--lock-sha256',lock,'--budget','100'))['max_fuel'];source_files=['main.dur']+(['a.dur','b.dur'] if fmt==3 else [])
            deps=project/'dur.deps';candidate=project/'dur.deps.next';deps.write_bytes(canonical(lock,old));old_pin=H(deps.read_bytes());expected=canonical(lock,after);proposed_pin=H(expected)
            result=json.loads(prior('project','deps-edit-lock',project,'--lock-sha256',lock,'--deps-sha256',old_pin,'--registry',registry,'--budget','100',*flags));assert result['proposed_deps_sha256']==proposed_pin and candidate.read_bytes()==expected
            (project/'unlisted.bin').write_bytes(b'unlisted synthetic contents');(project/'scratch').mkdir();(project/'scratch'/'note').write_bytes(b'not part of locked snapshot')
            if artifact=='missing':irfile.unlink()
            if artifact=='stale':irfile.write_bytes(b'not the canonical IR')
        def run(exe,out,*,lockarg=None,oldarg=None,newarg=None,reg=None,budget='100',root=None,extra=()):
            return invoke(exe,'project','deps-activate',project if root is None else root,'--lock-sha256',lock if lockarg is None else lockarg,'--deps-sha256',old_pin if oldarg is None else oldarg,'--proposed-sha256',proposed_pin if newarg is None else newarg,'--registry',registry if reg is None else reg,'--budget',budget,'--into',out,*extra)
        def refuse(out,**kw):
            before=snapshot(base)
            for exe in exes:
                r=run(exe,out,**kw);assert r.returncode!=0 and r.stderr and not r.stdout,r;assert snapshot(base)==before;add('no_write_refusal')
        def publish(after,action):
            nonlocal number
            for i,exe in enumerate(exes):
                out=base/f'activated-{number}-{i}';before=snapshot(project);outside=snapshot(registry);r=run(exe,out);assert r.returncode==0 and not r.stderr,r;decoded=json.loads(r.stdout)
                assert decoded=={'profile':'genesis-typed-dependency-activation-v1','project':project.name,'version':'1.0.0','action':action,'manifest_format':2 if len(source_files)==1 else 3,'source_count':len(source_files),'project_lock_sha256':lock,'previous_deps_sha256':old_pin,'active_deps_sha256':proposed_pin,'ir_sha256':H(original_ir),'dependency_count':len(after),'total_package_bytes':sum(sizes[p] for _,_,p in after),'budget':100,'project_max_fuel':max_fuel,'new_project':True,'original_project_changed':False,'artifact_regenerated':True,'linked':False,'resolved_transitively':False,'signature_verified':False,'executed':False,'wrote_files':True},decoded
                assert snapshot(project)==before and snapshot(registry)==outside;assert {p.name for p in out.iterdir()}=={'dur.project','dur.lock','project.durir','dur.deps',*source_files};assert (out/'dur.deps').read_bytes()==expected and (out/'project.durir').read_bytes()==original_ir;assert all((out/n).read_bytes()==(project/n).read_bytes() for n in ('dur.project','dur.lock',*source_files));add('exact_new_project_activation')
                prior_before=snapshot(out);args=('project','audit',out,'--lock-sha256',lock,'--deps-sha256',proposed_pin,'--registry',registry,'--budget','100');audit=prior(*args);verify_args=('project','verify',out,'--lock-sha256',lock,'--budget','100');verified=prior(*verify_args);assert snapshot(out)==prior_before
                for candidate_exe in exes:
                    a=invoke(candidate_exe,*args);v=invoke(candidate_exe,*verify_args);assert a.returncode==0 and v.returncode==0 and not a.stderr and not v.stderr and a.stdout==audit and v.stdout==verified and snapshot(out)==prior_before;add('prior_audit_and_ir_exact')
                refuse(out)
        add0=('--add',*rows[0]);remove0=('--remove',*rows[0]);update0=('--update',*rows[0],updated[1],updated[2]);
        cases=[(2,[],[rows[0]],add0,'missing','add'),(2,[rows[0]],[],remove0,'stale','remove'),(2,[rows[0]],[updated],update0,'valid','update'),(3,rows[:2],rows[:3],('--add',*rows[2]),'stale','add'),(3,rows[:8],rows[1:8],remove0,'missing','remove'),(3,rows[:8],[updated,*rows[1:8]],update0,'valid','update')]
        for fmt,old,after,flags,artifact,action in cases:
            setup(fmt,old,after,flags,artifact);publish(after,action)
        setup(3,rows[:2],rows[:3],('--add',*rows[2]),'stale');out=base/'refused';
        for kw in [{'lockarg':'0'*64},{'oldarg':'0'*64},{'newarg':'0'*64},{'newarg':proposed_pin.upper()},{'reg':base/'missing'},{'budget':'1'},{'budget':'01'},{'extra':('--out',base/'forbidden.out')}]:refuse(out,**kw)
        for target in [project/'inside',project/'scratch'/'inside',registry/'inside',base/'missing-parent'/'new',project,registry]:refuse(target)
        out.write_bytes(b'preexisting');refuse(out);out.unlink();out.mkdir();refuse(out);out.rmdir()
        original=deps.read_bytes();deps.write_bytes(original+b'X');refuse(out);refuse(out,oldarg=H(deps.read_bytes()));deps.write_bytes(original);deps.unlink();refuse(out);deps.write_bytes(original)
        proposed=candidate.read_bytes();candidate.write_bytes(proposed+b'X');refuse(out);refuse(out,newarg=H(candidate.read_bytes()));candidate.write_bytes(proposed);candidate.unlink();refuse(out);candidate.write_bytes(proposed)
        for proposed_rows in [rows[:2],rows[:4],rows[2:4],[(same_version[0],same_version[1],same_version[2]),rows[1]],[(rows[0][0],updated[1],rows[0][2]),rows[1]],[(rows[0][0],rows[0][1],'0'*64),rows[1]],[(rows[0][0],rows[0][1],rows[1][2]),rows[1]]]:
            mutated=canonical(lock,proposed_rows);candidate.write_bytes(mutated);refuse(out,newarg=H(mutated));candidate.write_bytes(proposed)
        for member in ('main.dur','a.dur','dur.project','dur.lock'):
            f=project/member;raw=f.read_bytes();f.write_bytes(raw+b' ');refuse(out);f.write_bytes(raw)
        for chosen in (rows[0],rows[2]):
            package_file=registry/f'{chosen[2]}.durpkg';saved=package_file.read_bytes();package_file.write_bytes(saved+b'X');refuse(out);package_file.unlink();refuse(out);package_file.mkdir();refuse(out);package_file.rmdir();package_file.write_bytes(saved)
        if os.name!='nt':
            outside=base/'outside';outside.write_bytes(b'synthetic outside fixture');out.symlink_to(outside);refuse(out);out.unlink();assert outside.read_bytes()==b'synthetic outside fixture'
            copy=base/'candidate-copy';copy.write_bytes(proposed);candidate.unlink();candidate.symlink_to(copy);refuse(out);candidate.unlink();candidate.write_bytes(proposed);assert copy.read_bytes()==proposed
            linked=base/'linked-parent';linked.symlink_to(project,target_is_directory=True);refuse(linked/'inside')
            linked_reg=base/'linked-registry';linked_reg.symlink_to(registry,target_is_directory=True);refuse(out,reg=linked_reg)
        assert not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'));assert not (base/'forbidden.out').exists()
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-dependency-activation-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
