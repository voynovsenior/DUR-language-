#!/usr/bin/env python3
"""Independent DURPKG1 framing/source digest metadata and prior native plan oracle."""
import argparse,hashlib,json,os,stat,struct,subprocess,tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def package_fields(raw):
    assert raw.startswith(b'DURPKG 1\n');pos=9;fields=[]
    while pos<len(raw):
        n=struct.unpack_from('>I',raw,pos)[0];pos+=4;assert pos+n<=len(raw);fields.append(raw[pos:pos+n]);pos+=n
    return fields

def encode_fields(fields):return b'DURPKG 1\n'+b''.join(struct.pack('>I',len(f))+f for f in fields)
def metadata(raw,report):
    fields=package_fields(raw);manifest=fields[0];lines=manifest.decode('ascii').splitlines();fmt=int(lines[0].split()[1]);name=lines[1].split()[1];version=lines[2].split()[1];sources=[row.split()[1] for row in lines[4:] if row.startswith(('entry ','module '))];assert len(fields)==len(sources)+3;lock,ir=fields[-2:]
    assert report['project']==name and report['version']==version and report['manifest_format']==fmt and report['source_count']==len(sources) and report['package_sha256']==H(raw) and report['lock_sha256']==H(lock) and report['ir_sha256']==H(ir) and report['executed']==False
    out=['DURPKGMETA 1',f'package {H(raw)} {len(raw)}',f'name {name}',f'version {version}',f'manifest {fmt} {H(manifest)} {len(manifest)}',f'lock {H(lock)} {len(lock)}',f'ir {H(ir)} {len(ir)}',f'sources {len(sources)}']
    out.extend(f'source {file} {H(data)} {len(data)}' for file,data in zip(sources,fields[1:-2]));out.extend(f'{k.replace("_","-")} {report[k]}' for k in ('max_fuel','max_call_depth','max_frame_stack','max_frame_locals','max_live_scalar_slots'))
    return ('\n'.join(out)+'\n').encode(),name,version,len(sources)

def receipt(expected,raw,name,version,n):return {'profile':'genesis-typed-pinned-package-metadata-v1','project':name,'version':version,'package_sha256':H(raw),'metadata_sha256':H(expected),'package_bytes':len(raw),'source_count':n,'canonical_metadata_verified':True,'package_native_dependencies':False,'linked':False,'signature_verified':False,'executed':False,'wrote_files':False}

def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=30)
    def prior(*a):
        c=run(ref,*a);assert c.returncode==0 and not c.stderr,c;add('prior_native_invocation');return c.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-pkg-metadata-') as td:
        base=Path(td);cases=[]
        def make(folder,name,version,fmt,source,modules=()):
            root=base/folder;root.mkdir();entry='z-main.dur' if fmt==3 else 'main.dur';manifest=f'DURPROJECT {fmt}\nname {name}\nversion {version}\nprofile typed\nentry {entry}\n'+''.join(f'module {file}\n' for file,_ in modules);(root/'dur.project').write_bytes(manifest.encode());(root/entry).write_bytes(source)
            for file,data in modules:(root/file).write_bytes(data)
            prior('project','lock',root);lock=H((root/'dur.lock').read_bytes());prior('project','build',root);prior('project','pack',root,'--lock-sha256',lock,'--budget','500');package=root/'project.durpkg';raw=package.read_bytes();pin=H(raw);report=json.loads(prior('package','verify',package,'--sha256',pin,'--budget','500','--slot-budget','10000'));expected,actual_name,actual_version,n=metadata(raw,report);assert actual_name==name and actual_version==version;assert package_fields(raw)==[(root/'dur.project').read_bytes(),(root/entry).read_bytes(),*((root/file).read_bytes() for file,_ in modules),(root/'dur.lock').read_bytes(),(root/'project.durir').read_bytes()];add('independent_package_wire_fields');cases.append((package,raw,expected,name,version,n))
        make('single','alpha','0.0.0',2,b'int main(){return 42;}')
        make('commented','alpha','0.0.0',2,b'// distinct source comment\nint main(){return 42;}\n')
        make('multi','beta','1.2.10',3,b'int main(){return helper(40);}',(('a.dur',b'int helper(int x){int y=other(x);return y+1;}'),('b.dur',b'int other(int x){return x+1;}')))
        make('branch','gamma','4294967295.4294967295.4294967295',2,b'int f(int x){if(x>0){return x+1;}else{return 0-x;}} int main(){return f(41);}')
        make('multi-max','util','2.1.0',3,b'int main(){return z(40);}',(('a.dur',b'int a(int x){return x+1;}'),('b.dur',b'int z(int x){return a(x)+1;}')))
        assert H(cases[0][1])!=H(cases[1][1]) and cases[0][2]!=cases[1][2]
        sidecar=base/'meta.dpm';package,raw,expected,name,version,n=cases[0];pin=H(raw)
        def meta_cmd(exe,p=package,sha=pin,budget='500',flags=()):return run(exe,'package','metadata',p,'--sha256',sha,'--budget',budget,*flags)
        def verify_cmd(exe,p=package,sha=pin,meta=sidecar,meta_pin=None,budget='500',flags=()):return run(exe,'package','verify-metadata',p,'--sha256',sha,'--metadata',meta,'--metadata-sha256',H(expected) if meta_pin is None else meta_pin,'--budget',budget,*flags)
        def refuse(op,reason=None,**kw):
            before=snapshot(base)
            for exe in exes:
                c=meta_cmd(exe,**kw) if op=='metadata' else verify_cmd(exe,**kw);assert c.returncode!=0 and c.stderr and not c.stdout,c
                if reason:assert reason in c.stderr,(reason,c)
                assert snapshot(base)==before;add('no_write_refusal')
        for p,data,want,nm,release,cnt in cases:
            sidecar.write_bytes(want);before=snapshot(base)
            for exe in exes:
                for budget in ('500','1000'):
                    c=meta_cmd(exe,p,H(data),budget);assert c.returncode==0 and not c.stderr and c.stdout==want,c;assert snapshot(base)==before;add('canonical_budget_independent_metadata')
                    v=verify_cmd(exe,p,H(data),sidecar,H(want),budget);assert v.returncode==0 and not v.stderr and json.loads(v.stdout)==receipt(want,data,nm,release,cnt),v;assert snapshot(base)==before;add('independent_metadata_pin_recheck')
        sidecar.write_bytes(expected)
        for kw in [{'sha':'0'*64},{'sha':pin.upper()},{'budget':'1'},{'budget':'01'},{'budget':'65537'},{'p':base/'missing.durpkg'},{'flags':('--out',base/'forbidden.out')}]:
            refuse('metadata',**kw);refuse('verify',**kw)
        for kw in [{'meta_pin':'0'*64},{'meta_pin':H(expected).upper()},{'meta':base/'missing.meta'},{'flags':('--out',base/'forbidden.out')}]:refuse('verify',**kw)
        # Freshly rehashed stale/forged metadata still fails byte-exact regeneration.
        malformed=[expected+b'X',expected[:-1],expected.replace(b'DURPKGMETA 1',b'DURPKGMETA 2'),expected.replace(b'name alpha',b'name attacker'),expected.replace(b'version 0.0.0',b'version 1.0.0'),expected.replace(b'max-fuel 2',b'max-fuel 999'),expected.replace(b'sources 1',b'sources 2'),expected.replace(H(raw).encode(),b'0'*64,1),expected.replace(b'source main.dur',b'source wrong.dur'),cases[1][2],cases[2][2],b'X'*16385,expected.replace(b'\n',b'\r\n')]
        # Ensure resource mutation is actually distinct even if prior fuel differs.
        malformed[5]=b'\n'.join(b'max-fuel 99999' if row.startswith(b'max-fuel ') else row for row in expected.split(b'\n'))
        for bad in malformed:
            assert bad!=expected;sidecar.write_bytes(bad);refuse('verify',meta_pin=H(bad));sidecar.write_bytes(expected)
        # Canonical metadata from another valid package cannot authorize this package.
        p,data,want,*_=cases[1];refuse('verify',p=p,sha=H(data));refuse('verify',meta=package,meta_pin=pin)
        # Package mutation with current external pin and also new self-hash.
        original=raw;fields=package_fields(raw)
        mutants=[raw+b'X',raw[:-1],b'NOPE'+raw[4:],raw[:9]+struct.pack('>I',2**32-1)+raw[13:],encode_fields([fields[0],fields[1]+b' ',*fields[2:]]),encode_fields([*fields[:-2],fields[-2]+b'X',fields[-1]]),encode_fields([*fields[:-1],fields[-1]+b'X'])]
        for bad in mutants:
            package.write_bytes(bad);refuse('metadata');refuse('metadata',sha=H(bad));refuse('verify',sha=H(bad));package.write_bytes(original)
        other=base/'wrong-extension.bin';other.write_bytes(raw);refuse('metadata',p=other);refuse('verify',p=other)
        sidecar.unlink();refuse('verify');sidecar.mkdir();refuse('verify');sidecar.rmdir();sidecar.write_bytes(expected)
        package.unlink();package.mkdir();refuse('metadata');refuse('verify');package.rmdir();package.write_bytes(raw)
        if os.name!='nt':
            outside=base/'outside';outside.write_bytes(expected);sidecar.unlink();sidecar.symlink_to(outside);refuse('verify');sidecar.unlink();sidecar.write_bytes(expected);assert outside.read_bytes()==expected
            copy=base/'package-copy';copy.write_bytes(raw);package.unlink();package.symlink_to(copy);refuse('metadata');refuse('verify');package.unlink();package.write_bytes(raw);assert copy.read_bytes()==raw
        assert not (base/'forbidden.out').exists() and not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-pinned-package-metadata-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
