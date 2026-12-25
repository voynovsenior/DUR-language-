#!/usr/bin/env python3
"""Black-box DPM project formatting against the previous individual formatter."""
import argparse, hashlib, json, os, stat, subprocess, tempfile
from pathlib import Path

def H(b):return hashlib.sha256(b).hexdigest()
def manifest(version,files):return (f'DURPROJECT {version}\nname fmt-demo\nversion 1.2.3\nprofile typed\nentry {files[0]}\n'+''.join(f'module {x}\n' for x in files[1:])).encode()
def snapshot(root):
    out={}
    for p in (root,*root.rglob('*')):
        m=p.lstat();key=str(p.relative_to(root))
        data=os.readlink(p) if stat.S_ISLNK(m.st_mode) else H(p.read_bytes()) if stat.S_ISREG(m.st_mode) else None
        out[key]=(m.st_mode,m.st_mtime_ns,data)
    return out

def qualify(exes,formatter):
    counts={}
    def add(k):counts[k]=counts.get(k,0)+1
    def run(exe,root,*extra):return subprocess.run([exe,'typed','project','fmt-check',root,*extra],capture_output=True,timeout=20)
    def check(root,files,version):
        before=snapshot(root);rows=[];clean=True
        for file in files:
            raw=(root/file).read_bytes();ref=subprocess.run([formatter,'fmt','--stdin'],input=raw,capture_output=True,timeout=10);assert ref.returncode==0 and not ref.stderr,ref
            same=raw==ref.stdout;clean=clean and same;rows.append({'file':file,'status':'clean' if same else 'format_needed','source_sha256':H(raw),'formatted_sha256':H(ref.stdout)});add('independent_file_formatter')
        expected={'profile':'genesis-typed-project-fmt-check-v1','project':'fmt-demo','version':'1.2.3','manifest_format':version,'manifest_sha256':H((root/'dur.project').read_bytes()),'clean':clean,'sources':rows,'scope':'layout-only','lock_checked':False,'type_checked':False,'wrote_files':False}
        prior=None
        for exe in exes:
            r=run(exe,root);assert (r.returncode==0)==clean,(r,expected);assert json.loads(r.stdout)==expected,(r,expected);assert bool(r.stderr)==(not clean);assert snapshot(root)==before
            if prior is not None:assert r.stdout==prior
            prior=r.stdout;add('clean' if clean else 'dirty')
    def refuse(root,*extra):
        before=snapshot(root)
        for exe in exes:
            r=run(exe,root,*extra);assert r.returncode!=0 and not r.stdout and r.stderr,r;assert snapshot(root)==before;add('refusal')
    with tempfile.TemporaryDirectory(prefix='dur-dpm-fmt-') as td:
        td=Path(td)
        for version in [2,3]:
            root=td/f'v{version}';root.mkdir();files=['main.dur'] if version==2 else ['main.dur','alpha.dur','zeta.dur'];(root/'dur.project').write_bytes(manifest(version,files));(root/'ignored.dur').write_bytes(b'\xff');(root/'dur.lock').write_bytes(b'stale lock ignored');(root/'project.durir').write_bytes(b'untouched artifact')
            clean=b'int main() {\n    return 42;\n}\n';dirty=b'  int main() {\n\treturn 42;   \n    }\n';comment=b'// keep trailing comment   \nint auxiliary() {\r\n\t/* protected\r\n   text */  \r\n  return 3;\r\n}\r\n';
            for i,f in enumerate(files):(root/f).write_bytes(clean if i==0 else b'int auxiliary() { return 3; }\n')
            check(root,files,version);(root/'main.dur').write_bytes(dirty);check(root,files,version)
            if version==3:(root/'alpha.dur').write_bytes(comment);check(root,files,version)
            # Repair using the explicitly separate formatter; project command itself never writes.
            for f in files:
                x=root/f;x.write_bytes(subprocess.check_output([formatter,'fmt','--stdin'],input=x.read_bytes()))
            check(root,files,version)
            (root/'main.dur').write_bytes(b'int main() {\n    return undefined_name;\n}\n');check(root,files,version)
            # Report checks lexical layout only; unresolved identifier is intentionally not type-checked.
            refuse(root,'--out',str(root/'forbidden.json'));assert not (root/'forbidden.json').exists()
            (root/'main.dur').write_bytes(b'\xff');refuse(root);(root/'main.dur').write_bytes(b'/* unterminated');refuse(root)
            (root/'main.dur').write_bytes(b' '*65537);refuse(root);(root/'main.dur').write_bytes(clean)
            if version==3:
                (root/'alpha.dur').write_bytes(b' '*40000);(root/'zeta.dur').write_bytes(b' '*30000);refuse(root)
                (root/'alpha.dur').write_bytes(comment);(root/'zeta.dur').write_bytes(clean)
                (root/'dur.project').write_bytes(manifest(3,['main.dur','zeta.dur','alpha.dur']));refuse(root)
                (root/'dur.project').write_bytes(manifest(3,['main.dur','alpha.dur','alpha.dur']));refuse(root)
            (root/'dur.project').write_bytes(manifest(version,files));(root/'main.dur').unlink();refuse(root);(root/'main.dur').mkdir();refuse(root);(root/'main.dur').rmdir();(root/'main.dur').write_bytes(clean)
            if os.name!='nt':
                outside=td/'outside.dur';outside.write_bytes(clean);(root/'main.dur').unlink();(root/'main.dur').symlink_to(outside);refuse(root);(root/'main.dur').unlink();(root/'main.dur').write_bytes(clean)
                link=td/f'linked-{version}';link.symlink_to(root,target_is_directory=True)
                for exe in exes:r=run(exe,link);assert r.returncode and not r.stdout and r.stderr;add('refusal')
            for bad in [b'DURPROJECT 1\nname fmt-demo\nversion 1.2.3\nentry main.dur\n',manifest(version,['../outside.dur',*files[1:]]),manifest(version,files).replace(b'1.2.3',b'01.2.3'),b'\xff',b'x'*1025]:
                (root/'dur.project').write_bytes(bad);refuse(root)
    return counts
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dur',type=Path,required=True);p.add_argument('--genesis',type=Path,required=True);p.add_argument('--formatter',type=Path,required=True);a=p.parse_args();exes=[a.dur.resolve(strict=True),a.genesis.resolve(strict=True)];fmt=a.formatter.resolve(strict=True);result=qualify(exes,fmt);print(json.dumps({'profile':'genesis-typed-project-fmt-check-v1','dur_sha256':H(exes[0].read_bytes()),'genesis_sha256':H(exes[1].read_bytes()),'reference_formatter_sha256':H(fmt.read_bytes()),'counts':result,'passed':True},indent=2,sort_keys=True))
