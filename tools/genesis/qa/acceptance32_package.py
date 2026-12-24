#!/usr/bin/env python3
"""Independent pinned DURPKG single-container framing and import authority QA."""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
from pathlib import Path
import tempfile
import acceptance31 as a

def sha(data):return hashlib.sha256(data).hexdigest()
def snapshot(root):
    return tuple((str(p.relative_to(root)),('link',str(p.readlink())) if p.is_symlink() else ('file',p.read_bytes()) if p.is_file() else ('dir',None)) for p in sorted(root.iterdir()))
def fields(raw):
    if not raw.startswith(b'DURPKG 1\n'):raise ValueError('bad header')
    i=9;out=[]
    while i<len(raw):
        if i+4>len(raw):raise ValueError('unterminated length')
        n=int.from_bytes(raw[i:i+4],'big');i+=4
        if n<1 or i+n>len(raw):raise ValueError('invalid length')
        out.append(raw[i:i+n]);i+=n
    return out
def frame(parts):return b'DURPKG 1\n'+b''.join(len(p).to_bytes(4,'big')+p for p in parts)
def qualify(binary,reference,reference_supports_package=False):
    binary=binary.resolve(strict=True);reference=reference.resolve(strict=True)
    counts=collections.Counter();details={}
    def check(ok,k,d):
        if not ok:raise AssertionError((k,d))
        counts[k]+=1
    with tempfile.TemporaryDirectory(prefix='dur-package-authority-') as td:
        root=Path(td)
        def run(*args,exe=binary,reject=False):return a.invoke([exe,'typed',*args],root,reject=reject)
        def fixture(path,multi=False,changed=False):
            path.mkdir()
            (path/'dur.project').write_text(f'DURPROJECT {3 if multi else 2}\nname package-test\nversion 0.1.0\nprofile typed\nentry main.dur\n'+('module helper.dur\n' if multi else ''),encoding='ascii')
            (path/'main.dur').write_text('int main(){return helper(21);}' if multi else 'int main(){return 42;}',encoding='ascii')
            if multi:(path/'helper.dur').write_text('int helper(int x){return x+x+1;}' if changed else 'int helper(int x){return x+x;}',encoding='ascii')
            run('project','lock',path);run('project','build',path)
            return sha((path/'dur.lock').read_bytes())
        def pack(path,lock,budget=100,reject=False,exe=binary):
            before=snapshot(path)
            raw=run('project','pack',path,'--lock-sha256',lock,'--budget',str(budget),reject=reject,exe=exe)
            expected=before if reject else tuple(x for x in snapshot(path) if x[0]!='project.durpkg')
            check(before==expected,'pack-no-other-writes',path.name)
            return raw if reject else json.loads(raw)
        def verify(path,pin,budget=100,reject=False,exe=binary):
            before=snapshot(path.parent)
            raw=run('package','verify',path,'--sha256',pin,'--budget',str(budget),reject=reject,exe=exe)
            check(before==snapshot(path.parent),'verify-readonly',path.name)
            return raw if reject else json.loads(raw)
        def imported(path,pin,dest,budget=100,reject=False):
            before_source=snapshot(path.parent);before=snapshot(dest) if dest.is_dir() and not dest.is_symlink() else None
            raw=run('package','import',path,'--sha256',pin,'--budget',str(budget),'--into',dest,reject=reject)
            check(before_source==snapshot(path.parent),'import-source-readonly',path.name)
            if reject and before is not None:check(before==snapshot(dest),'import-no-clobber',dest.name)
            return raw if reject else json.loads(raw)
        def metadata(r,action,package,lock,ir,count):
            check(r['profile']=='genesis-typed-package-v1' and r['action']==action and r['package_sha256']==package and r['lock_sha256']==lock and r['ir_sha256']==ir and r['source_count']==count and r['manifest_format']==(3 if count==2 else 2) and r['executed'] is False and 'outcome' not in r and 'value' not in r and 1<=r['max_fuel']<=r['budget'],'metadata',action)
        packed={}
        for multi in (False,True):
            label='v3' if multi else 'v2';p=root/label;lock=fixture(p,multi)
            pack(p,lock,1,reject=True);check(not (p/'project.durpkg').exists(),'budget-publish-refusal',label)
            pack(p,'0'*64,reject=True);check(not (p/'project.durpkg').exists(),'authority-publish-refusal',label)
            if reference_supports_package:
                prior=root/(label+'-prior');priorlock=fixture(prior,multi)
                check(priorlock==lock,'prior-lock-bytes',label)
                pack(prior,priorlock,exe=reference)
            else:pack(p,lock,reject=True,exe=reference);check(not (p/'project.durpkg').exists(),'old-cli-refusal',label)
            r=pack(p,lock);pkg=p/'project.durpkg';data=pkg.read_bytes();pin=sha(data);ir=(p/'project.durir').read_bytes();parts=fields(data)
            # Independent canonical layout: manifest, entry, sorted aux, lock, IR.
            expected=[(p/'dur.project').read_bytes(),(p/'main.dur').read_bytes()]+([(p/'helper.dur').read_bytes()] if multi else [])+[(p/'dur.lock').read_bytes(),ir]
            check(parts==expected and frame(parts)==data,'canonical-framing',label)
            metadata(r,'packed',pin,lock,sha(ir),2 if multi else 1)
            clone=root/(label+'-clone');other=fixture(clone,multi);check(other==lock,'lock-reproducible',label);pack(clone,other);check((clone/'project.durpkg').read_bytes()==data,'package-reproducible',label)
            pack(p,lock,reject=True)
            v=verify(pkg,pin);metadata(v,'verified',pin,lock,sha(ir),2 if multi else 1)
            if reference_supports_package:
                check((prior/'project.durpkg').read_bytes()==data,'prior-package-bytes',label)
                check(verify(pkg,pin,exe=reference)==v,'prior-package-verify',label)
            else:verify(pkg,pin,reject=True,exe=reference)
            dest=root/(label+'-import');dest.mkdir()
            imp=imported(pkg,pin,dest,budget=v['max_fuel']);metadata(imp,'imported-ir',pin,lock,sha(ir),2 if multi else 1)
            check(snapshot(dest)==(('project.durir',('file',ir)),),'only-ir-published',label)
            result=json.loads(run('run',dest/'project.durir'))
            check(a.value(result)==42,'native-vm-run-after-import',label)
            imported(pkg,pin,dest,reject=True)
            details[label]={'package_sha256':pin,'lock_sha256':lock,'ir_sha256':sha(ir),'fields':len(parts),'max_fuel':v['max_fuel']}
            packed[label]=(p,pkg,parts,data,pin,lock,ir)
        p,pkg,parts,data,pin,lock,ir=packed['v3']
        # A recomputed package hash is insufficient to validate inconsistent
        # inner manifest/source/lock/IR. Mutate each independently.
        dest=root/'reject-dest';dest.mkdir()
        for i,part in enumerate(parts):
            changed=list(parts);changed[i]=b'X'+part[1:];bad=frame(changed);pkg.write_bytes(bad)
            for trusted in (pin,sha(bad)):
                verify(pkg,trusted,reject=True);imported(pkg,trusted,dest,reject=True)
            check(not list(dest.iterdir()),'inner-field-refusal',i)
        # Valid altered source with stale embedded lock.
        changed=list(parts);changed[2]=changed[2].replace(b'x+x',b'x+x+1');check(changed[2]!=parts[2],'mutation-present','source')
        bad=frame(changed);pkg.write_bytes(bad);verify(pkg,sha(bad),reject=True);imported(pkg,sha(bad),dest,reject=True);check(not list(dest.iterdir()),'stale-lock-refusal','valid changed helper')
        for bad in (b'',data[:8],data[:12],data[:-1],data+b'\0',data[:9]+(2**32-1).to_bytes(4,'big')+data[13:],frame(parts+[b'junk']),b'X'*400000):
            pkg.write_bytes(bad);verify(pkg,sha(bad),reject=True);imported(pkg,sha(bad),dest,reject=True);check(not list(dest.iterdir()),'framing-refusal',len(bad))
        pkg.write_bytes(data)
        for badpin in ('','0'*64,'A'*64,'a'*63,'g'*64,pin+' '):
            verify(pkg,badpin,reject=True);imported(pkg,badpin,dest,reject=True);check(not list(dest.iterdir()),'pin-refusal',badpin)
        for budget in ('0','1','65537','-1','+1','001','1 '):
            verify(pkg,pin,budget,reject=True);imported(pkg,pin,dest,budget,reject=True);check(not list(dest.iterdir()),'budget-refusal',budget)
        # Full internally valid changed package needs independently approved
        # new external SHA; no silent authority update.
        replaced=root/'changed';newlock=fixture(replaced,True,True);pack(replaced,newlock);newpkg=replaced/'project.durpkg';newpin=sha(newpkg.read_bytes());check(newpin!=pin,'new-package-pin','changes')
        verify(newpkg,pin,reject=True);imported(newpkg,pin,dest,reject=True);check(not list(dest.iterdir()),'old-package-authority-refusal','changed valid package')
        verify(newpkg,newpin);imported(newpkg,newpin,dest)
        check(a.value(json.loads(run('run',dest/'project.durir')))==43,'explicit-new-authority','new package')
        # Existing destination bytes and symlink targets cannot be clobbered.
        protected=root/'protected';protected.write_bytes(b'keep')
        alias=root/'dest-alias';alias.symlink_to(dest,target_is_directory=True)
        imported(pkg,pin,alias,reject=True)
        (dest/'project.durir').unlink();(dest/'project.durir').symlink_to(protected)
        imported(pkg,pin,dest,reject=True);check(protected.read_bytes()==b'keep','symlink-protected','destination')
        real=p/'real.durpkg';pkg.rename(real);pkg.symlink_to(real.name)
        verify(pkg,pin,reject=True);imported(pkg,pin,dest,reject=True);pkg.unlink();real.rename(pkg);check(pkg.read_bytes()==data,'symlink-input-refusal','package')
    return {'binary_sha256':sha(binary.read_bytes()),'reference_sha256':sha(reference.read_bytes()),'counts':dict(counts),'fixtures':details,'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dur',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--reference-supports-package',action='store_true');p.add_argument('--report',type=Path)
    args=p.parse_args();result=qualify(args.dur,args.reference,args.reference_supports_package);text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report:
        with args.report.open('x') as file:file.write(text)
    print(text,end='')
