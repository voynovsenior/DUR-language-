"""Actual aggregate-size registry cap test using distinct valid packages (no malformed padding)."""
import argparse,collections,hashlib,json,subprocess,tempfile
from pathlib import Path
from acceptance46_registry import snap, sha
CAP=4*1024*1024
def qualify(exe,other,ref):
    counts=collections.Counter()
    def invoke(b,*args,ok=True):
        p=subprocess.run([str(b),'typed',*map(str,args)],capture_output=True,timeout=60)
        assert (p.returncode==0)==ok,(args,p.returncode,p.stderr[:1000])
        if not ok:assert not p.stdout and p.stderr
        return p.stdout if ok else p.stderr
    with tempfile.TemporaryDirectory() as d:
        wd=Path(d);reg=wd/'registry';reg.mkdir();src=wd/'first';src.mkdir()
        # 96 independent functions with bounded assignment sequence; root main is cheap.
        # Pad source with a valid comment to exercise real admitted package bytes.
        def source():
            body=''.join(f'int f{i:03d}(int seed){{mut int x=seed;'+''.join(f'x^={9223372036854775700+j};' for j in range(15))+'return x;}\n' for i in range(96))+'int main(){return 42;}\n'
            return body+'/*'+'x'*(65000-len(body)-5)+'*/\n'
        src_text=source()
        assert len(src_text.encode())==65000
        def prepare(root,index):
            (root/'dur.project').write_text(f'DURPROJECT 2\nname large-{index}\nversion 0.1.0\nprofile typed\nentry main.dur\n')
            (root/'main.dur').write_text(src_text)
            for op in ('lock','build'):invoke(ref,'project',op,root)
            pin=sha(root/'dur.lock');invoke(ref,'project','pack',root,'--lock-sha256',pin,'--budget','100')
            pkg=root/'project.durpkg';p=sha(pkg)
            # Every package must pass independent candidate/admitted pinned verify before use.
            for b in (exe,other,ref):
                result=json.loads(invoke(b,'package','verify',pkg,'--sha256',p,'--budget','100'))
                assert result['executed'] is False
            counts['valid_packages']+=1
            return pkg,p
        first,first_pin=prepare(src,0)
        size=first.stat().st_size
        assert size>CAP//32,(size,'insufficient genuine package size')
        n=CAP//size+1;assert n<=32
        packages=[(first,first_pin)]
        for i in range(1,n):
            root=wd/f'project{i}';root.mkdir();packages.append(prepare(root,i))
        assert len({p for _,p in packages})==n
        for pkg,p in packages[:-1]:invoke(ref,'registry','publish',reg,pkg,'--sha256',p,'--budget','100')
        below=sum(f.stat().st_size for f in reg.iterdir());assert below<=CAP
        before=snap(reg)
        for b in (exe,other):
            report=json.loads(invoke(b,'registry','inventory',reg,'--budget','100'))
            assert report['total_bytes']==below and report['entry_count']==n-1 and not report['executed'] and not report['signature_verified']
            counts['below_bound_admitted']+=1
        assert snap(reg)==before
        pkg,p=packages[-1];invoke(ref,'registry','publish',reg,pkg,'--sha256',p,'--budget','100')
        above=sum(f.stat().st_size for f in reg.iterdir());assert above>CAP and len(list(reg.iterdir()))<=32
        before=snap(reg)
        for b in (exe,other):
            error=invoke(b,'registry','inventory',reg,'--budget','100',ok=False)
            assert b'inventory aggregate byte limit' in error,error
            counts['above_bound_refused_no_write']+=1
        assert snap(reg)==before
        return {'candidate_sha256':sha(exe),'dur_sha256':sha(other),'reference_sha256':sha(ref),'counts':dict(counts),'package_count':n,'first_package_bytes':size,'source_bytes':len(src_text.encode()),'below_bytes':below,'above_bytes':above,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.genesis.resolve(),a.dur.resolve(),a.reference.resolve()),indent=2)+'\n')
