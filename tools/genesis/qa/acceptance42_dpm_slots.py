"""Independent Phase45 DPM black-box receipt, refusal and no-write checks."""
import argparse, collections, hashlib, json, os, subprocess, tempfile
from pathlib import Path

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def snap(root):
    return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,sha(p) if p.is_file() else None)
            for p in (root,*root.rglob('*'))}

def qualify(dur, genesis, ref, prior_slots=False):
    stats=collections.Counter()
    def invoke(exe,*args,ok=True):
        p=subprocess.run([exe,'typed',*map(str,args)],capture_output=True,timeout=30)
        assert (p.returncode==0)==ok,(args,p.returncode,p.stderr)
        if not ok: assert p.stdout==b'' and p.stderr,(args,p.stdout,p.stderr)
        return p.stdout
    with tempfile.TemporaryDirectory() as td:
        for version in (2,3):
            root=Path(td)/str(version);root.mkdir()
            (root/'dur.project').write_text(f'DURPROJECT {version}\nname slots\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module util.dur\n' if version==3 else ''))
            funcs='int leaf(int a,int b){int x=a+b;return x*2;} int helper(int a){int saved=a+1;return saved+leaf(saved,2);}'
            entry='int main(){return helper(12);}'
            (root/'main.dur').write_text(entry if version==3 else funcs+entry)
            if version==3:(root/'util.dur').write_text(funcs)
            # All artifacts produced by prior compiler, reconsumed unchanged by candidate.
            for op in ('lock','build'):invoke(ref,'project',op,root)
            lock=sha(root/'dur.lock');invoke(ref,'project','pack',root,'--lock-sha256',lock,'--budget','100')
            pkg=root/'project.durpkg';pin=sha(pkg)
            for kind,path,key,hashval in [('project',root,'--lock-sha256',lock),('package',pkg,'--sha256',pin)]:
                for op in ('verify','run-verified'):
                    pre=snap(root);run=op=='run-verified'
                    args=[kind,op,path,key,hashval,'--budget','100']
                    baseline=invoke(ref,*args)
                    for exe in (dur,genesis):
                        assert invoke(exe,*args)==baseline;stats['legacy_byte_exact']+=1
                        for cap in (8,9,100):
                            now=invoke(exe,*args,'--slot-budget',cap)
                            extra=f',"slot_budget":{cap},"max_live_scalar_slots":8'+(',"peak_live_scalar_slots":8' if run else '')
                            assert now==baseline[:-2]+extra.encode()+b'}\n'
                            if prior_slots:
                                assert invoke(ref,*args,'--slot-budget',cap)==now;stats['legacy_bounded_byte_exact']+=1
                            v=json.loads(now);assert v['executed'] is run and v['slot_budget']==cap
                            if run:assert v['value']=={'int':'43'} and v['peak_live_scalar_slots']==8
                            else:assert 'peak_live_scalar_slots' not in v and 'value' not in v
                            stats['bounded_'+op]+=1
                        for cap in ('0','7','','+8','-1','1.5','184467440737095516160'):
                            invoke(exe,*args,'--slot-budget',cap,ok=False);stats['invalid_or_low_cap']+=1
                        for bad,label in (([*args[:4],'0'*64,*args[5:]],'wrong_pin'),([*args[:-1],'1'],'low_fuel'),([*args,'--slot-budget','8'],'duplicate_option')):
                            invoke(exe,*bad,'--slot-budget','8',ok=False);stats[label]+=1
                    assert pre==snap(root);stats['original_snapshot_unchanged']+=1
            malformed=root/'bad.durpkg';malformed.write_bytes(pkg.read_bytes()+b'x');pre=snap(root)
            for exe in (dur,genesis):
                for op in ('run-verified','verify'):
                    invoke(exe,'package',op,malformed,'--sha256',sha(malformed),'--budget','100','--slot-budget','8',ok=False);stats['malformed_repinned']+=1
            assert snap(root)==pre;stats['malformed_snapshot_unchanged']+=1
    return {'candidate_sha256':sha(genesis),'dur_sha256':sha(dur),'reference_sha256':sha(ref),'counts':dict(stats),'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    p.add_argument('--reference-supports-slots',action='store_true');a=p.parse_args();a.report.write_text(json.dumps(qualify(a.dur.resolve(),a.genesis.resolve(),a.reference.resolve(),a.reference_supports_slots),indent=2)+'\n')
