#!/usr/bin/env python3
"""Read-only local registry metadata compared with prior actual package admission."""
import argparse, hashlib, json, pathlib, subprocess, tempfile
from dpm_package_metadata_oracle import snapshot
H = lambda b: hashlib.sha256(b).hexdigest()
def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,*args):return subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
    def prior(*args):
        r=run(ref,*args);assert r.returncode==0 and not r.stderr,r;add('prior_native_invocation');return r.stdout
    with tempfile.TemporaryDirectory(prefix='dur-registry-meta-') as td:
        root=pathlib.Path(td); reg=root/'registry';reg.mkdir();meta=root/'info.txt';empty=root/'empty';empty.mkdir()
        packages=[]
        for i,source in enumerate((b'int main(){return 42;}',b'// another revision\nint main(){return 41;}',b'int helper(int x){return x+1;} int main(){return helper(40);}')):
            p=root/f'p{i}';p.mkdir();(p/'dur.project').write_text('DURPROJECT 2\nname alpha\nversion 1.0.0\nprofile typed\nentry main.dur\n');(p/'main.dur').write_bytes(source)
            prior('project','lock',p);prior('project','build',p);prior('project','pack',p,'--lock-sha256',H((p/'dur.lock').read_bytes()),'--budget','500')
            f=p/'project.durpkg';pin=H(f.read_bytes());prior('registry','publish',reg,f,'--sha256',pin,'--budget','500')
            expected=prior('package','metadata',f,'--sha256',pin,'--budget','500');meta.write_bytes(expected)
            receipt=prior('package','verify-metadata',f,'--sha256',pin,'--metadata',meta,'--metadata-sha256',H(expected),'--budget','500')
            packages.append((pin,expected,receipt))
        assert len({p[0] for p in packages})==3
        def call(exe,mode,pin,metadata_pin=None,path=reg,budget='500'):
            args=['registry',mode,path,'--sha256',pin]
            if mode=='verify-metadata':args+=['--metadata',meta,'--metadata-sha256',metadata_pin]
            return run(exe,*args,'--budget',budget)
        def reject(exe,mode,pin,pin2=None,path=reg,budget='500'):
            before=snapshot(root);r=call(exe,mode,pin,pin2,path,budget);assert r.returncode!=0 and r.stderr and not r.stdout,r; assert snapshot(root)==before; add('no_write_refusal')
        for pin,expected,receipt in packages:
            meta.write_bytes(expected)
            for exe in exes:
                for budget in ('500','1000'):
                    before=snapshot(root);r=call(exe,'metadata',pin,budget=budget);assert r.returncode==0 and not r.stderr and r.stdout==expected,r;assert snapshot(root)==before;add('prior_exact_registry_metadata')
                    r=call(exe,'verify-metadata',pin,H(expected),budget=budget);assert r.returncode==0 and not r.stderr and r.stdout==receipt,r;assert snapshot(root)==before;add('prior_exact_registry_verification')
                reject(exe,'metadata','0'*64);reject(exe,'verify-metadata',pin,'0'*64);reject(exe,'metadata',pin,path=empty);reject(exe,'verify-metadata',pin,H(expected),path=empty)
                reject(exe,'metadata',pin,budget='1');reject(exe,'verify-metadata',pin,H(expected),budget='1')
                other=next(p for p in packages if p[0]!=pin);meta.write_bytes(other[1]);reject(exe,'verify-metadata',pin,H(other[1]));meta.write_bytes(expected)
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference'):p.add_argument('--'+flag,type=pathlib.Path,required=True)
    a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);r=qualify(exes,ref)
    print(json.dumps({'profile':'genesis-typed-pinned-registry-metadata-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':r,'cases':sum(r.values()),'passed':True},indent=2,sort_keys=True))
