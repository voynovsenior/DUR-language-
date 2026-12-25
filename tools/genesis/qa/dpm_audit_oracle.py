#!/usr/bin/env python3
"""Black-box audit of explicit pinned package inputs against previous DPM verifier."""
import argparse, hashlib, json, os, stat, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def deptext(lock,rows):return (f'DURDEPS 1\nproject-lock {lock}\n'+''.join(f'package {name} {version} {pin}\n' for name,version,pin in rows)).encode()
def qualify(exes,reference):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def invoke(exe,*args):return subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    def ref(*args):
        r=invoke(reference,*args);assert r.returncode==0 and not r.stderr,r;add('prior_native_invocation');return r.stdout
    def run(exe,root,lock,deps,registry,budget='100',*more):return invoke(exe,'project','audit',root,'--lock-sha256',lock,'--deps-sha256',deps,'--registry',registry,'--budget',budget,*more)
    with tempfile.TemporaryDirectory(prefix='dur-dpm-audit-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();packages={}
        def make(name,version,fmt):
            root=base/name;root.mkdir();manifest=(f'DURPROJECT {fmt}\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n'+('module util.dur\n' if fmt==3 else '')).encode();(root/'dur.project').write_bytes(manifest);(root/'main.dur').write_bytes(b'int main(){return helper(40);}' if fmt==3 else b'int main(){return 42;}')
            if fmt==3:(root/'util.dur').write_bytes(b'int helper(int x){return x+2;}')
            ref('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        for i in range(9):
            name=f'pkg-{i}';version=f'1.2.{i}';root,lock=make(name,version,2 if i%2==0 else 3);ref('project','build',root);ref('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);path=registry/f'{pin}.durpkg';path.write_bytes(raw)
            baseline=json.loads(ref('package','verify',path,'--sha256',pin,'--budget','100','--slot-budget','10000'));packages[name]=(version,pin,raw,baseline)
        project,lock=make('app','1.0.0',3);deps=project/'dur.deps';rows=[(n,v,p) for n,(v,p,_,_) in packages.items()]
        def audit_success(selected):
            deps.write_bytes(deptext(lock,selected));pin=H(deps.read_bytes());before=snapshot(base);reports=[]
            for name,version,sha in selected:
                _,_,raw,prior=packages[name];reports.append({'name':name,'version':version,'package_sha256':sha,'lock_sha256':prior['lock_sha256'],'ir_sha256':prior['ir_sha256'],'package_bytes':len(raw),'max_fuel':prior['max_fuel'],'max_live_scalar_slots':prior['max_live_scalar_slots'],'verified':True})
            expected={'profile':'genesis-typed-local-dependency-audit-v1','project':'app','version':'1.0.0','project_lock_sha256':lock,'deps_sha256':pin,'dependency_count':len(selected),'total_package_bytes':sum(r['package_bytes'] for r in reports),'budget_per_package':100,'dependencies':reports,'scope':'explicit pinned local package inputs only','linked':False,'resolved_transitively':False,'signature_verified':False,'vulnerability_audit':False,'executed':False,'wrote_files':False}
            prev=None
            for exe in exes:
                r=run(exe,project,lock,pin,registry);assert r.returncode==0 and not r.stderr and json.loads(r.stdout)==expected,(r,expected);assert snapshot(base)==before
                if prev is not None:assert prev==r.stdout
                prev=r.stdout;add('audit_success')
                for _ in reports:add('independent_package_rows')
        def refuse(lockarg=lock,dep_pin=None,reg=registry,budget='100',extra=()):
            dep_pin=dep_pin if dep_pin is not None else (H(deps.read_bytes()) if deps.exists() else '0'*64);before=snapshot(base)
            for exe in exes:
                r=run(exe,project,lockarg,dep_pin,reg,budget,*extra);assert r.returncode!=0 and not r.stdout and r.stderr,r;assert snapshot(base)==before;add('no_write_refusal')
        for selected in [[],rows[:1],rows[:3],rows[:8],rows[2:5]]:audit_success(selected)
        deps.write_bytes(deptext(lock,rows[:2]));refuse(dep_pin='0'*64);refuse(lockarg='0'*64);refuse(lockarg=lock.upper());refuse(reg=base/'missing');refuse(budget='1');refuse(budget='01');refuse(extra=('--out',base/'forbidden.json'));assert not (base/'forbidden.json').exists()
        for raw in [deptext(lock,rows),deptext(lock,rows[1::-1]),deptext(lock,[rows[0],rows[0]]),deptext(lock,[rows[0],('zz',rows[0][1],rows[0][2])]),deptext('0'*64,rows[:1]),deptext(lock,[('wrong-name',rows[0][1],rows[0][2])]),deptext(lock,[(rows[0][0],'1.0.0',rows[0][2])]),deptext(lock,[('Bad',rows[0][1],rows[0][2])]),deptext(lock,[(rows[0][0],'01.2.3',rows[0][2])]),deptext(lock,[(rows[0][0],rows[0][1],'0'*64)]),deptext(lock,[(rows[0][0],rows[0][1],rows[0][2].upper())]),deptext(lock,rows[:1])[:-1],deptext(lock,rows[:1])+b'\n',b'\xff',bytes(4097)]:
            deps.write_bytes(raw);refuse()
        deps.write_bytes(deptext(lock,rows[:1]));name,version,pin=rows[0];file=registry/f'{pin}.durpkg';raw=file.read_bytes();file.write_bytes(raw+b'x');refuse();file.write_bytes(raw)
        bad=raw+b'x';bad_pin=H(bad);(registry/f'{bad_pin}.durpkg').write_bytes(bad);deps.write_bytes(deptext(lock,[(name,version,bad_pin)]));refuse();(registry/f'{bad_pin}.durpkg').unlink()
        deps.write_bytes(deptext(lock,rows[:1]));source=project/'main.dur';original=source.read_bytes();source.write_bytes(original+b' ');refuse();source.write_bytes(original)
        file.unlink();refuse();file.mkdir();refuse();file.rmdir();file.write_bytes(raw)
        if os.name!='nt':
            file.unlink();file.symlink_to(base/name/'project.durpkg');refuse();file.unlink();file.write_bytes(raw)
            linked=base/'linked-registry';linked.symlink_to(registry,target_is_directory=True);refuse(reg=linked)
            original=deps.read_bytes();deps.unlink();outside=base/'outside-deps';outside.write_bytes(original);deps.symlink_to(outside);refuse();deps.unlink();deps.write_bytes(original)
        deps.unlink();refuse()
    return counts
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-local-dependency-audit-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'passed':True},indent=2,sort_keys=True))
