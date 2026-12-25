"""Independent registry discovery including exact historical package reports and trust scope."""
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
        wd=Path(d);reg=wd/'registry';reg.mkdir();pins={}
        for version in (2,3):
            src=wd/f'project{version}';src.mkdir()
            (src/'dur.project').write_text(f'DURPROJECT {version}\nname slots\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module util.dur\n' if version==3 else ''))
            funcs='int leaf(int a,int b){int x=a+b;return x*2;} int helper(int a){int saved=a+1;return saved+leaf(saved,2);}'
            entry='int main(){return helper(12);}'
            (src/'main.dur').write_text(entry if version==3 else funcs+entry)
            if version==3:(src/'util.dur').write_text(funcs)
            for op in ('lock','build'):invoke(ref,'project',op,src)
            lock=sha(src/'dur.lock');invoke(ref,'project','pack',src,'--lock-sha256',lock,'--budget','100')
            pkg=src/'project.durpkg';pin=sha(pkg);pins[pin]=pkg
        for pin in sorted(pins,reverse=True):
            invoke(ref,'registry','publish',reg,pins[pin],'--sha256',pin,'--budget','100','--slot-budget','8')
        empty=wd/'empty';empty.mkdir()
        for b in (exe,other):
            before=snap(wd)
            for cap in (None,8,9,100):
                opts=[] if cap is None else ['--slot-budget',cap]
                expected=[]
                for pin in sorted(pins):
                    verified=invoke(ref,'registry','verify',reg,'--sha256',pin,'--budget','100',*opts)
                    expected.append(verified.rstrip().replace(b'"action":"verified"',b'"action":"self-consistent-local-object"'))
                prefix=b'{"profile":"genesis-typed-registry-inventory-v1","scope":"local self-consistency only; no trusted external pins","signature_verified":false,"executed":false,"entry_count":2,"total_bytes":'+str(sum(p.stat().st_size for p in pins.values())).encode()+b',"entries":['
                actual=invoke(b,'registry','inventory',reg,'--budget','100',*opts)
                assert actual==prefix+b','.join(expected)+b']}\n'
                j=json.loads(actual);assert not j['signature_verified'] and not j['executed'] and len(j['entries'])==2
                assert all(not x.get('signature_verified',False) and not x['executed'] and 'peak_live_scalar_slots' not in x for x in j['entries'])
                assert snap(wd)==before;counts['sorted_exact_old_receipts']+=1
                counts['individual_entries']+=2
            j=json.loads(invoke(b,'registry','inventory',empty,'--budget','100'));assert j['entry_count']==0 and j['entries']==[] and j['total_bytes']==0;counts['empty_inventory']+=1
            for extra in (['--budget','1'],['--budget','100','--slot-budget','7'],['--budget','100','--slot-budget','+8'],['--budget','100','--slot-budget','-1'],['--budget','100','--slot-budget','8','--slot-budget','8']):
                refuse(wd,b,'registry','inventory',reg,*extra);counts['budget_refusals']+=1
        # Both CLIs must fail closed on every offending registry entry; no hiding.
        pin,pkg=next(iter(pins.items()));data=pkg.read_bytes()
        from hashlib import sha256
        malformed=data+b'\x00';badpin=sha256(malformed).hexdigest()
        bad_cases=[('noncanonical','README',data),('uppercase',pin.upper()+'.durpkg',data),('wrong_digest','0'*64+'.durpkg',data),('malformed_repinned',badpin+'.durpkg',malformed),('oversize','1'*64+'.durpkg',b'x'*400000)]
        for label,name,raw in bad_cases:
            bad=wd/label;bad.mkdir();(bad/name).write_bytes(raw)
            for b in (exe,other):
                refuse(wd,b,'registry','inventory',bad,'--budget','100','--slot-budget','100');counts[label+'_refused']+=1
        too_many=wd/'many';too_many.mkdir()
        for i in range(33):(too_many/f'{i:064x}.durpkg').write_bytes(b'')
        sy=wd/'sy';sy.mkdir();(sy/(pin+'.durpkg')).symlink_to(pkg)
        directory=wd/'dir';directory.mkdir();(directory/(pin+'.durpkg')).mkdir()
        linked=wd/'reg-link';linked.symlink_to(reg,target_is_directory=True)
        for b in (exe,other):
            for bad,key in ((too_many,'count_limit'),(sy,'symlink_entry'),(directory,'directory_entry'),(linked,'symlink_root')):
                refuse(wd,b,'registry','inventory',bad,'--budget','100');counts[key+'_refused']+=1
    return {'candidate_sha256':sha(exe),'dur_sha256':sha(other),'reference_sha256':sha(ref),'counts':dict(counts),'proof':False}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('dur','genesis','reference','report'):p.add_argument('--'+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.genesis.resolve(),a.dur.resolve(),a.reference.resolve()),indent=2)+'\n')
