#!/usr/bin/env python3
"""Black-box exact IR cache/no-clobber checks against prior DPM builds."""
import argparse, hashlib, json, os, stat, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def qualify(exes,reference):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def invoke(exe,*args):return subprocess.run([exe,'typed','project',*map(str,args)],capture_output=True,timeout=30)
    def reference_call(*args):
        r=invoke(reference,*args);assert r.returncode==0 and not r.stderr,r;add('prior_native_lock_build');return r.stdout
    def run(exe,op,root,pin,cache,*more):return invoke(exe,op,root,'--lock-sha256',pin,'--cache',cache,*more)
    with tempfile.TemporaryDirectory(prefix='dur-dpm-cache-') as td:
        base=Path(td)
        for version in (2,3):
            v=base/str(version);v.mkdir();root=v/'project';root.mkdir();ref=v/'reference';ref.mkdir();cache=v/'cache';cache.mkdir()
            manifest=(f'DURPROJECT {version}\nname cache-demo\nversion 1.0.0\nprofile typed\nentry main.dur\n'+('module util.dur\n' if version==3 else '')).encode()
            for dir in (root,ref):
                (dir/'dur.project').write_bytes(manifest)
                (dir/'main.dur').write_bytes(b'int main(){return helper(40);}' if version==3 else b'int main(){return 42;}')
                if version==3:(dir/'util.dur').write_bytes(b'int helper(int x){return x+2;}')
                reference_call('lock',dir)
            reference_call('build',ref)
            pin=H((root/'dur.lock').read_bytes());artifact=(ref/'project.durir').read_bytes();name=f'durir8-{pin}.durir';expected_sha=H(artifact);target=cache/name
            def receipt(result,status):
                assert not result.stderr and result.returncode==0,result
                expect={'profile':'genesis-typed-ir-cache-v1','project':'cache-demo','version':'1.0.0','manifest_format':version,'lock_sha256':pin,'ir_sha256':expected_sha,'cache_file':name,'status':status,'cache_written':status=='miss','project_artifact_written':status=='restored','source_readmitted':True,'cache_verified':True,'executed':False,'scope':'canonical IR artifact reuse; not incremental compilation'}
                assert json.loads(result.stdout)==expect,result;add(status);return result.stdout
            def refuse(op,expected_pin=pin,directory=cache,*extra):
                before=snapshot(v)
                for exe in exes:
                    r=run(exe,op,root,expected_pin,directory,*extra);assert r.returncode!=0 and not r.stdout and r.stderr,r;assert snapshot(v)==before;add('no_clobber_refusal')
            # Missing cache entry cannot be used to restore; invalid pin cannot publish.
            refuse('cache-restore');refuse('cache-build','0'*64);refuse('cache-build',pin.upper());refuse('cache-build','bad');refuse('cache-build',pin,v/'missing')
            before=snapshot(root);r=run(exes[0],'cache-build',root,pin,cache);receipt(r,'miss');assert snapshot(root)==before and list(cache.iterdir())==[target] and target.read_bytes()==artifact;add('exact_cache_publication')
            before=snapshot(v);last=None
            for exe in exes:
                x=receipt(run(exe,'cache-build',root,pin,cache),'hit');assert snapshot(v)==before
                if last is not None:assert x==last
                last=x
            # Cache-build never writes root artifact, even if an unrelated one exists.
            (root/'project.durir').write_bytes(b'unrelated existing artifact');before=snapshot(v);receipt(run(exes[1],'cache-build',root,pin,cache),'hit');assert snapshot(v)==before;refuse('cache-restore')
            (root/'project.durir').unlink();before_cache=snapshot(cache);before_root=snapshot(root);receipt(run(exes[1],'cache-restore',root,pin,cache),'restored');assert snapshot(cache)==before_cache and (root/'project.durir').read_bytes()==artifact;after=snapshot(root);assert set(after)-set(before_root)=={'project.durir'};assert all(before_root[k]==after[k] for k in before_root if k!='.');add('exact_restored_artifact')
            refuse('cache-restore')  # existing identical bytes still not overwritten
            (root/'project.durir').unlink();target.write_bytes(bytes([artifact[0]^1])+artifact[1:]);refuse('cache-build');refuse('cache-restore');target.write_bytes(artifact+b'x');refuse('cache-build');target.write_bytes(artifact)
            # Even valid cache payload cannot authorize stale project or wrong pin.
            source=root/'main.dur';original=source.read_bytes();source.write_bytes(original+b' ');refuse('cache-build');refuse('cache-restore');source.write_bytes(original)
            lock=root/'dur.lock';original_lock=lock.read_bytes();lock.write_bytes(original_lock+b'x');refuse('cache-build');lock.write_bytes(original_lock)
            refuse('cache-build',pin,cache,'--out',v/'forbidden.json');assert not (v/'forbidden.json').exists()
            if os.name!='nt':
                target.unlink();target.symlink_to(ref/'project.durir');refuse('cache-build');refuse('cache-restore');target.unlink();target.write_bytes(artifact)
                linked=v/'linked-cache';linked.symlink_to(cache,target_is_directory=True);refuse('cache-build',pin,linked)
            target.unlink();target.mkdir();refuse('cache-build');refuse('cache-restore');target.rmdir()
            # Independent formerly cached bytes can be republished only when absent.
            receipt(run(exes[1],'cache-build',root,pin,cache),'miss');assert target.read_bytes()==artifact;add('exact_cache_publication')
            assert not any(p.name.startswith('.dur-pending-') for p in v.rglob('*'))
    return counts
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-ir-cache-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'passed':True},indent=2,sort_keys=True))
