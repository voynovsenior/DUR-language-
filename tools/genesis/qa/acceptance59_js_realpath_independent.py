"""Independent actual Node regression for standalone JS under symlink paths."""
import argparse,collections,hashlib,json,subprocess,tempfile
from pathlib import Path
from expected_js_wrapper_delta import expected_export

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def qualify(current,prior,node):
    counts=collections.Counter()
    with tempfile.TemporaryDirectory() as d:
        wd=Path(d);real=wd/'real';real.mkdir();alias=wd/'dir-alias';alias.symlink_to(real,target_is_directory=True)
        for label,source,expected in [('ok','int main(){return 42;}',(0,b'42\n',b'')),('trap','int main(){return 1/0;}',(1,b'',b'DUR: arithmetic trap\n'))]:
            p=real/f'{label}.dur';p.write_text(source)
            old=subprocess.check_output([prior,'typed','convert',p,'--to','javascript'])
            new=subprocess.check_output([current,'typed','convert',p,'--to','javascript'])
            assert new==expected_export(old,'javascript',True) and new!=old;counts['exact_known_wrapper_delta']+=1
            prev=real/f'old-{label}.mjs';prev.write_bytes(old)
            entry=real/f'{label}.mjs';entry.write_bytes(new)
            filelink=wd/f'link-{label}.mjs';filelink.symlink_to(entry)
            def run(args,input=None):
                r=subprocess.run([node,*map(str,args)],input=input,capture_output=True,timeout=10)
                return (r.returncode,r.stdout,r.stderr)
            # Old bug must reproduce both normal and trap standalone under a dir symlink.
            assert run([prev])==expected
            assert run([alias/prev.name])==(0,b'',b'');counts['old_symlink_bug_reproduced']+=1
            for f in (entry,alias/entry.name,filelink):
                for flags in ([],['--preserve-symlinks-main']):
                    assert run([*flags,f])==expected;counts['direct_and_linked_entry_checks']+=1
            # Import-only, even when caller deliberately spoofs argv[1] as module path.
            for f in (entry,alias/entry.name,filelink):
                uri=f.as_uri()
                assert run(['--input-type=module','-e',f'import {json.dumps(uri)};',f])==(0,b'',b'')
                counts['eval_import_no_side_effect']+=1
                assert run(['--input-type=module','-'],f'import {json.dumps(uri)};'.encode())==(0,b'',b'')
                counts['stdin_import_no_side_effect']+=1
            driver=real/f'import-{label}.mjs';driver.write_text(f'import "./{entry.name}";\n')
            assert run([driver])==(0,b'',b'');counts['regular_import_no_side_effect']+=1
    return {'candidate_sha256':sha(current),'reference_sha256':sha(prior),'node_version':subprocess.check_output([node,'--version']).decode().strip(),'counts':dict(counts),'proof':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for flag in ('candidate','reference','node','report'):p.add_argument('--'+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.candidate.resolve(),a.reference.resolve(),a.node.resolve()),indent=2)+'\n')
