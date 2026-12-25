"""Independent actual two-CLI local registry acceptance; no package trust assumptions."""
import argparse, collections, hashlib, json, os, stat, subprocess, tempfile
from pathlib import Path

def h(b):return hashlib.sha256(b).hexdigest()
def sha(p):return h(p.read_bytes())
def snap(root,directory_times=True):
    out={}
    for p in (root,*root.rglob('*')):
        s=p.lstat()
        payload=os.readlink(p) if stat.S_ISLNK(s.st_mode) else sha(p) if stat.S_ISREG(s.st_mode) else None
        out[str(p.relative_to(root))]=(s.st_mode,s.st_mtime_ns if directory_times or not stat.S_ISDIR(s.st_mode) else None,payload)
    return out

def qualify(exe,other,ref):
    counts=collections.Counter()
    def args_for(b,*args):return [str(b),'typed',*map(str,args)]
    def invoke(b,*args,ok=True):
        p=subprocess.run(args_for(b,*args),capture_output=True,timeout=30)
        assert (p.returncode==0)==ok,(args,p.returncode,p.stderr)
        if not ok:assert not p.stdout and p.stderr,(args,p.stdout,p.stderr)
        return p.stdout
    def must_refuse(root,b,*args,staging=False):
        before=snap(root,not staging);invoke(b,*args,ok=False);assert snap(root,not staging)==before
    with tempfile.TemporaryDirectory() as td:
        for version in (2,3):
            wd=Path(td)/str(version);wd.mkdir();project=wd/'project';project.mkdir()
            (project/'dur.project').write_text(f'DURPROJECT {version}\nname slots\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module util.dur\n' if version==3 else ''))
            funcs='int leaf(int a,int b){int x=a+b;return x*2;} int helper(int a){int saved=a+1;return saved+leaf(saved,2);}'
            entry='int main(){return helper(12);}'
            (project/'main.dur').write_text(entry if version==3 else funcs+entry)
            if version==3:(project/'util.dur').write_text(funcs)
            for op in ('lock','build'):invoke(ref,'project',op,project)
            lock=sha(project/'dur.lock');invoke(ref,'project','pack',project,'--lock-sha256',lock,'--budget','100')
            pkg=project/'project.durpkg';pin=sha(pkg);data=pkg.read_bytes();project_snap=snap(project)
            malformed=wd/'bad.durpkg';malformed.write_bytes(data+b'\x00');badpin=sha(malformed)
            reg=wd/'registry';reg.mkdir();loc=reg/(pin+'.durpkg')
            for n,b in enumerate((exe,other)):
                publish=['registry','publish',reg,pkg,'--sha256',pin,'--budget','100']
                if n:reg2=wd/'registry2';reg2.mkdir();reg=reg2;loc=reg/(pin+'.durpkg');publish[2]=reg
                for bad,label in [
                    ([*publish[:5],'0'*64,*publish[6:]],'wrong_pin'),([*publish[:5],pin.upper(),*publish[6:]],'uppercase_pin'),
                    ([*publish[:5],'../escape',*publish[6:]],'traversal_pin'),([*publish[:-1],'1'],'fuel_cap'),
                    ([*publish,'--slot-budget','7'],'slot_cap'),([*publish,'--slot-budget','-1'],'invalid_cap'),
                    ([*publish[:3],malformed,'--sha256',badpin,'--budget','100'],'repinned_malformed'),
                ]:
                    must_refuse(wd,b,*bad);counts[label]+=1
                assert not list(reg.iterdir())
                pub=invoke(b,*publish,'--slot-budget','8')
                verify=invoke(ref,'package','verify',pkg,'--sha256',pin,'--budget','100','--slot-budget','8')
                assert pub==verify.replace(b'"action":"verified"',b'"action":"registry-published"')
                assert json.loads(pub)['executed'] is False
                assert loc.read_bytes()==data and list(reg.iterdir())==[loc];counts['published_exact_bytes']+=1
                must_refuse(wd,b,*publish);counts['no_clobber']+=1
                for op in ('verify','run-verified'):
                    for cap in (None,8,9,100):
                        opts=[] if cap is None else ['--slot-budget',cap]
                        direct=['package',op,pkg,'--sha256',pin,'--budget','100',*opts]
                        expected=invoke(ref,*direct);counts['historical_package_receipt']+=1
                        assert invoke(b,*direct)==expected
                        before=snap(wd);assert invoke(b,'registry',op,reg,'--sha256',pin,'--budget','100',*opts)==expected;assert snap(wd)==before
                        counts['same_registry_receipt_no_write']+=1
                        if op=='run-verified':assert json.loads(expected)['value']=={'int':'43'}
                    for p,budget,cap in [('0'*64,100,8),(pin,1,8),(pin,100,7),(pin,100,'+8'),('../escape',100,8)]:
                        must_refuse(wd,b,'registry',op,reg,'--sha256',p,'--budget',budget,'--slot-budget',cap);counts['access_refusals']+=1
                loc.write_bytes(data+b'\x01')
                for op in ('verify','run-verified'):
                    must_refuse(wd,b,'registry',op,reg,'--sha256',pin,'--budget','100');counts['tamper_refusal']+=1
                must_refuse(wd,b,*publish);counts['tamper_no_clobber']+=1
                corrupt=reg/(badpin+'.durpkg');corrupt.write_bytes(malformed.read_bytes())
                for op in ('verify','run-verified'):
                    must_refuse(wd,b,'registry',op,reg,'--sha256',badpin,'--budget','100');counts['repinned_malformed_access']+=1
                syreg=wd/f'syreg{n}';syreg.mkdir();syroot=wd/f'syroot{n}';syroot.symlink_to(syreg,target_is_directory=True)
                syinput=wd/f'link{n}.durpkg';syinput.symlink_to(pkg)
                for sr,sp in ((syroot,pkg),(syreg,syinput)):
                    must_refuse(wd,b,'registry','publish',sr,sp,'--sha256',pin,'--budget','100');counts['symlink_refusals']+=1
                syloc=syreg/(pin+'.durpkg');syloc.symlink_to(pkg)
                must_refuse(wd,b,'registry','publish',syreg,pkg,'--sha256',pin,'--budget','100');counts['symlink_refusals']+=1
                for op in ('verify','run-verified'):
                    must_refuse(wd,b,'registry',op,syreg,'--sha256',pin,'--budget','100');counts['symlink_refusals']+=1
            for n in range(6):
                race=wd/f'race{n}';race.mkdir()
                cmd=['registry','publish',race,pkg,'--sha256',pin,'--budget','100','--slot-budget','8']
                children=[subprocess.Popen(args_for(b,*cmd),stdout=subprocess.PIPE,stderr=subprocess.PIPE) for b in (exe,other)]
                results=[(p.communicate(timeout=30),p.returncode) for p in children]
                assert sorted(r[1]==0 for r in results)==[False,True],results
                for (out,err),status in results:
                    if status:assert not out and err
                    else:assert json.loads(out)['action']=='registry-published'
                assert [p.name for p in race.iterdir()]==[pin+'.durpkg'] and (race/(pin+'.durpkg')).read_bytes()==data
                counts['concurrent_single_winner_exact']+=1
            assert snap(project)==project_snap;counts['prior_project_all_bytes_unchanged']+=1
    return {'candidate_sha256':sha(exe),'dur_sha256':sha(other),'reference_sha256':sha(ref),'counts':dict(counts),'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.genesis.resolve(),a.dur.resolve(),a.reference.resolve()),indent=2)+'\n')
