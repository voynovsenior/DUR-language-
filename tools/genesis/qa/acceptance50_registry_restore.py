"""Independent registry restore qualification from old-produced exact V2/V3 packages."""
import argparse,collections,json,subprocess,tempfile
from pathlib import Path
from acceptance46_registry import snap, sha

def qualify(exe,other,ref):
    counts=collections.Counter()
    def invoke(b,*args,ok=True):
        p=subprocess.run([str(b),'typed',*map(str,args)],capture_output=True,timeout=30)
        assert (p.returncode==0)==ok,(args,p.returncode,p.stderr)
        if not ok:assert not p.stdout and p.stderr
        return p.stdout
    def refuse(wd,b,*args):
        before=snap(wd);invoke(b,*args,ok=False);assert before==snap(wd)
    with tempfile.TemporaryDirectory() as d:
        for version in (2,3):
            wd=Path(d)/str(version);wd.mkdir()
            src=wd/'source';src.mkdir();registry=wd/'registry';registry.mkdir()
            (src/'dur.project').write_text(f'DURPROJECT {version}\nname slots\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module util.dur\n' if version==3 else ''))
            funcs='int leaf(int a,int b){int x=a+b;return x*2;} int helper(int a){int saved=a+1;return saved+leaf(saved,2);}'
            entry='int main(){return helper(12);}'
            (src/'main.dur').write_text(entry if version==3 else funcs+entry)
            if version==3:(src/'util.dur').write_text(funcs)
            for op in ('lock','build'):invoke(ref,'project',op,src)
            lock=sha(src/'dur.lock');invoke(ref,'project','pack',src,'--lock-sha256',lock,'--budget','100')
            pkg=src/'project.durpkg';pin=sha(pkg);data=pkg.read_bytes()
            invoke(ref,'registry','publish',registry,pkg,'--sha256',pin,'--budget','100','--slot-budget','8')
            regstored=registry/(pin+'.durpkg')
            source_snap=snap(src);registry_snap=snap(registry)
            expected={p.name:p.read_bytes() for p in src.iterdir() if p!=pkg}
            for n,b in enumerate((exe,other)):
                base=['registry','restore',registry,'--sha256',pin,'--budget','100']
                target=wd/f'bad{n}'
                for args in ([*base[:4],'0'*64,*base[5:]], [*base[:4],'../escape',*base[5:]], [*base[:-1],'1'], [*base,'--slot-budget','7'], [*base,'--slot-budget','+8']):
                    refuse(wd,b,*args,'--into',target);assert not target.exists();counts['refused_no_write']+=1
                for m,cap in enumerate((None,8,9,100)):
                    opts=[] if cap is None else ['--slot-budget',cap]
                    dest=wd/f'restored-{n}-{m}'
                    receipt=invoke(b,*base,*opts,'--into',dest)
                    verified=invoke(ref,'registry','verify',registry,'--sha256',pin,'--budget','100',*opts)
                    assert receipt==verified.replace(b'"action":"verified"',b'"action":"registry-restored"') and json.loads(receipt)['executed'] is False
                    assert {p.name:p.read_bytes() for p in dest.iterdir()}==expected;counts['exact_restored_tree']+=1
                    for op in ('verify','run-verified'):
                        before=snap(wd)
                        direct=invoke(ref,'project',op,src,'--lock-sha256',lock,'--budget','100',*opts)
                        assert invoke(b,'project',op,dest,'--lock-sha256',lock,'--budget','100',*opts)==direct and before==snap(wd)
                        counts['prior_project_receipt_exact']+=1
                    refuse(wd,b,*base,*opts,'--into',dest);counts['no_clobber']+=1
                empty=wd/f'empty{n}';empty.mkdir();refuse(wd,b,*base,'--into',empty);counts['empty_dest_refused']+=1
                sdest=wd/f'link{n}';sdest.symlink_to(empty,target_is_directory=True);refuse(wd,b,*base,'--into',sdest);counts['symlink_refused']+=1
                rlink=wd/f'reg-link{n}';rlink.symlink_to(registry,target_is_directory=True);refuse(wd,b,'registry','restore',rlink,'--sha256',pin,'--budget','100','--into',target);counts['symlink_refused']+=1
                fake=wd/f'fake-reg{n}';fake.mkdir();(fake/(pin+'.durpkg')).symlink_to(regstored);refuse(wd,b,'registry','restore',fake,'--sha256',pin,'--budget','100','--into',target);counts['symlink_refused']+=1
                bad=fake/('0'*64+'.durpkg');bad.write_bytes(data+b'\x00');bpin=sha(bad);bad.rename(fake/(bpin+'.durpkg'))
                refuse(wd,b,'registry','restore',fake,'--sha256',bpin,'--budget','100','--into',target);counts['malformed_repinned_refused']+=1
                stale=wd/f'stale{n}';stale.mkdir();(stale/(pin+'.durpkg')).write_bytes(data+b'\x00')
                refuse(wd,b,'registry','restore',stale,'--sha256',pin,'--budget','100','--into',target);counts['tamper_refused']+=1
            assert snap(src)==source_snap and snap(registry)==registry_snap;counts['source_registry_unchanged']+=1
    return {'candidate_sha256':sha(exe),'dur_sha256':sha(other),'reference_sha256':sha(ref),'counts':dict(counts),'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.genesis.resolve(),a.dur.resolve(),a.reference.resolve()),indent=2)+'\n')
