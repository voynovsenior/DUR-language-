#!/usr/bin/env python3
"""Independent numeric direct-range resolver over the exact local catalog."""
import argparse,hashlib,json,os,stat,subprocess,tempfile
from pathlib import Path

def H(data):return hashlib.sha256(data).hexdigest()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root));data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None;out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def ver(v):return tuple(int(x) for x in v.split('.'))
def catalog(rows):return ('DURREGISTRY 1\n'+''.join(f'package {n} {v} {p}\n' for n,v,p in sorted(rows,key=lambda x:(x[0],ver(x[1]),x[2])))).encode()
def canonical(lock,rows):return (f'DURDEPS 1\nproject-lock {lock}\n'+''.join(f'package {n} {v} {p}\n' for n,v,p in sorted(rows))).encode()
def select(rows,requirements):
    out=[]
    for name,spec in requirements:
        if spec.startswith('>='):
            lo,hi=spec[2:].split(',<');allowed=lambda v:ver(lo)<=ver(v)<ver(hi)
        else:allowed=lambda v:ver(v)==ver(spec[1:])
        matches=[row for row in rows if row[0]==name and allowed(row[1])]
        if not matches:return None
        out.append(max(matches,key=lambda row:ver(row[1])))
    return out

def qualify(exes,ref):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,*a):return subprocess.run([exe,'typed',*map(str,a)],capture_output=True,timeout=30)
    def prior(*a):
        c=run(ref,*a);assert c.returncode==0 and not c.stderr,c;add('prior_native_invocation');return c.stdout
    with tempfile.TemporaryDirectory(prefix='dur-dpm-resolve-') as td:
        base=Path(td);registry=base/'registry';registry.mkdir();rows=[];bodies={}
        def make(folder,name,version,body=b'int main(){return 42;}'):
            root=base/folder;root.mkdir();(root/'dur.project').write_bytes(f'DURPROJECT 2\nname {name}\nversion {version}\nprofile typed\nentry main.dur\n'.encode());(root/'main.dur').write_bytes(body);prior('project','lock',root);return root,H((root/'dur.lock').read_bytes())
        def package(folder,name,version,body=b'int main(){return 42;}'):
            root,lock=make(folder,name,version,body);prior('project','build',root);prior('project','pack',root,'--lock-sha256',lock,'--budget','100');raw=(root/'project.durpkg').read_bytes();pin=H(raw);bodies[pin]=raw;return name,version,pin
        for i,v in enumerate(['1.2.10','1.10.0','0.0.0','1.2.9','2.0.0','4294967295.4294967295.4294967295','1.2.0','0.9.9']):rows.append(package(f'alpha-{i}','alpha',v))
        for i,v in enumerate(['0.0.1','0.0.10','0.1.0','1.0.0']):rows.append(package(f'beta-{i}','beta',v))
        for i in range(7):rows.append(package(f'pkg-{i}',f'pkg-{i}','1.0.0'))
        conflict=package('alpha-conflict','alpha','1.2.10',b'int main(){return 99;}');other_conflict=package('beta-conflict','beta','0.0.1',b'int main(){return 99;}');extra=package('extra','extra','1.0.0')
        for _,_,pin in reversed(rows):(registry/f'{pin}.durpkg').write_bytes(bodies[pin])
        app,lock=make('app','app','1.0.0');expected_catalog=catalog(rows);trusted=H(expected_catalog);empty_reg=base/'empty';empty_reg.mkdir()
        def catalog_command(exe,reg=registry,budget='100',extra=()):return run(exe,'registry','catalog',reg,'--budget',budget,*extra)
        def resolver(exe,reqs,*,reg=registry,catpin=trusted,lockarg=lock,budget='100',flags=()):
            args=[v for n,s in reqs for v in ('--require',n,s)];return run(exe,'project','deps-resolve',app,'--lock-sha256',lockarg,'--registry',reg,'--catalog-sha256',catpin,'--budget',budget,*args,*flags)
        def get_catalog(expected=expected_catalog,reg=registry):
            before=snapshot(base)
            for exe in exes:
                c=catalog_command(exe,reg);assert c.returncode==0 and not c.stderr and c.stdout==expected,c;assert snapshot(base)==before;add('canonical_catalog_read_only')
        def positive(reqs,source=rows,reg=registry,pin=trusted):
            selected=select(source,reqs);assert selected is not None,reqs;expected=canonical(lock,selected);before=snapshot(base)
            for exe in exes:
                for order in (reqs,list(reversed(reqs))):
                    c=resolver(exe,order,reg=reg,catpin=pin);assert c.returncode==0 and not c.stderr and c.stdout==expected,c;assert snapshot(base)==before;add('deterministic_numeric_range_selection')
            explicit=[v for row in selected for v in ('--package',*row)];actual=prior('project','deps-plan',app,'--lock-sha256',lock,'--registry',reg,'--budget','100',*explicit);assert actual==expected and snapshot(base)==before;add('prior_exact_plan_equivalence');return selected
        def refuse(reqs,**kw):
            before=snapshot(base)
            for exe in exes:
                c=resolver(exe,reqs,**kw);assert c.returncode!=0 and c.stderr and not c.stdout,c;assert snapshot(base)==before;add('resolve_no_write_refusal')
        def bad_catalog(reg=registry,**kw):
            before=snapshot(base)
            for exe in exes:
                c=catalog_command(exe,reg,**kw);assert c.returncode!=0 and c.stderr and not c.stdout,c;assert snapshot(base)==before;add('catalog_no_write_refusal')
        get_catalog();get_catalog(b'DURREGISTRY 1\n',empty_reg)
        for reqs in [[],[('alpha','=1.2.10')],[('alpha','>=1.2.0,<1.3.0')],[('alpha','>=1.0.0,<2.0.0')],[('alpha','>=0.0.0,<1.0.0')],[('alpha','=0.0.0')],[('alpha','=4294967295.4294967295.4294967295')],[('alpha','>=2.0.0,<4294967295.4294967295.4294967295')],[('beta','>=0.0.0,<0.1.0')],[('beta','>=0.0.1,<1.0.0'),('alpha','>=1.0.0,<2.0.0')],[('alpha','=1.2.9')]+[(f'pkg-{i}','=1.0.0') for i in range(7)]]:positive(reqs)
        assert select(rows,[('alpha','>=1.2.0,<1.3.0')])[0][1]=='1.2.10';assert select(rows,[('alpha','>=1.0.0,<2.0.0')])[0][1]=='1.10.0';assert select(rows,[('beta','>=0.0.0,<0.1.0')])[0][1]=='0.0.10'
        positive([],[],empty_reg,H(b'DURREGISTRY 1\n'));refuse([('alpha','=1.2.0')],reg=empty_reg,catpin=H(b'DURREGISTRY 1\n'))
        ok=[('alpha','=1.2.0')]
        for reqs in [[('alpha','1.2.0')],[('alpha','=01.2.0')],[('alpha','=1.2')],[('alpha','=1.2.0-beta')],[('alpha','=1.2.0+build')],[('alpha','=4294967296.0.0')],[('alpha','=0.0.-1')],[('alpha','>=1.2.0,<1.2.0')],[('alpha','>=2.0.0,<1.0.0')],[('alpha','>=1.2.0,<=2.0.0')],[('alpha','>=1.2.0, <2.0.0')],[('alpha','>=1.2.0')],[('alpha','^1.2.0')],[('alpha','*')],[('alpha','=9.9.9')],[('alpha','>=3.0.0,<4.0.0')],[('missing','=1.0.0')],[('Bad','=1.0.0')],[('alpha','=1.2.0'),('alpha','=1.2.0')],[('alpha','=1.2.0'),('alpha','=1.2.10')],[('alpha','=1.2.0'),('beta','=1.0.0')]+[(f'pkg-{i}','=1.0.0') for i in range(7)]]:refuse(reqs)
        for kw in [{'catpin':'0'*64},{'catpin':trusted.upper()},{'lockarg':'0'*64},{'budget':'1'},{'budget':'01'},{'reg':base/'missing'},{'flags':('--require','incomplete')},{'flags':('--out',base/'forbidden.out')}]:refuse(ok,**kw)
        for budget in ('1','01','65537'):bad_catalog(budget=budget)
        bad_catalog(extra=('--out',base/'forbidden.out'))
        # Any catalog change invalidates a prior authority pin, even unrelated additions.
        ep=registry/f'{extra[2]}.durpkg';ep.write_bytes(bodies[extra[2]]);get_catalog(catalog(rows+[extra]));refuse(ok);positive(ok,rows+[extra],registry,H(catalog(rows+[extra])));ep.unlink()
        for chosen in (conflict,other_conflict):
            path=registry/f'{chosen[2]}.durpkg';path.write_bytes(bodies[chosen[2]]);bad_catalog();refuse(ok,catpin=H(catalog(rows+[chosen])));path.unlink()
        # Remove or tamper trusted package files, and reject noncanonical registry members.
        path=registry/f'{rows[0][2]}.durpkg';saved=path.read_bytes();path.write_bytes(saved+b'X');bad_catalog();refuse(ok);path.write_bytes(saved);path.unlink();get_catalog(catalog(rows[1:]));refuse(ok);path.write_bytes(saved)
        garbage=registry/'readme.txt';garbage.write_bytes(b'x');bad_catalog();refuse(ok);garbage.unlink()
        path.unlink();path.mkdir();bad_catalog();refuse(ok);path.rmdir();path.write_bytes(saved)
        if os.name!='nt':
            copy=base/'copy';copy.write_bytes(saved);path.unlink();path.symlink_to(copy);bad_catalog();refuse(ok);path.unlink();path.write_bytes(saved);assert copy.read_bytes()==saved
            linked=base/'linked-registry';linked.symlink_to(registry,target_is_directory=True);bad_catalog(linked);refuse(ok,reg=linked)
        filler=[]
        for i in range(33-len(rows)):
            f=registry/f'{i:064x}.durpkg';assert not f.exists();f.write_bytes(b'');filler.append(f)
        bad_catalog();refuse(ok)
        for f in filler:f.unlink()
        src=app/'main.dur';original=src.read_bytes();src.write_bytes(original+b' ');refuse(ok);src.write_bytes(original)
        # End-to-end compatibility: previous DPM publication and audit accept the exact resolution.
        chosen=positive([('alpha','>=1.2.0,<1.3.0'),('beta','>=0.0.0,<0.1.0')]);flags=[v for row in chosen for v in ('--package',*row)];before=snapshot(registry);report=json.loads(prior('project','deps-lock',app,'--lock-sha256',lock,'--registry',registry,'--budget','100',*flags));assert (app/'dur.deps').read_bytes()==canonical(lock,chosen) and report['deps_sha256']==H(canonical(lock,chosen));args=('project','audit',app,'--lock-sha256',lock,'--deps-sha256',report['deps_sha256'],'--registry',registry,'--budget','100');audit=prior(*args);assert snapshot(registry)==before
        for exe in exes:
            before_all=snapshot(base);r=run(exe,*args);assert r.returncode==0 and not r.stderr and r.stdout==audit and snapshot(base)==before_all;add('prior_lock_audit_exact')
        assert not (base/'forbidden.out').exists() and not any(p.name.startswith('.dur-pending-') for p in base.rglob('*'))
    return counts
if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];ref=a.reference.resolve(strict=True);result=qualify(exes,ref);print(json.dumps({'profile':'genesis-typed-direct-dependency-resolver-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_sha256':H(ref.read_bytes()),'counts':result,'cases':sum(result.values()),'passed':True},indent=2,sort_keys=True))
