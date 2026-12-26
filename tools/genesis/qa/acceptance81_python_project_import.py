#!/usr/bin/env python3
"""Actual CPython-owned sample project versus source-only DUR imported project."""
import argparse, hashlib, json, os, pathlib, subprocess, tempfile
P=pathlib.Path
def digest(x):
    return hashlib.sha256(x if isinstance(x,bytes) else x.read_bytes()).hexdigest()
def call(exe,*args,ok=True,**kw):
    p=subprocess.run([exe,*map(str,args)],capture_output=True,timeout=30,**kw)
    assert (p.returncode==0)==ok,(p.returncode,p.stdout,p.stderr)
    return p.stdout if ok else p.stderr
def main():
    a=argparse.ArgumentParser()
    for flag in ('candidate','baseline','dur-cli','python'):
        a.add_argument('--'+flag,type=P,required=True)
    opt=a.parse_args(); c,b,d,py=(x.resolve() for x in (opt.candidate,opt.baseline,opt.dur_cli,opt.python))
    counts={'matched':0,'imports':0,'prior_route_refused':0,'negative_syntax':0}
    with tempfile.TemporaryDirectory() as td:
        root=P(td)/'source'; root.mkdir()
        sources={
            'durmain.py': 'from durunitmath import answer, pick\nfrom durunitlogic import same\n',
            'durunitlogic.py':'def same(a: int, b: int) -> bool:\n    return a == b\n',
            'durunitmath.py':'def answer() -> int:\n    return 40 + 2\n\ndef pick(flag: bool) -> int:\n    if flag:\n        return 2\n    else:\n        return 41\n',
        }
        # Exact alphabetical helper file/import order.
        sources['durmain.py']='from durunitlogic import same\nfrom durunitmath import answer, pick\n\ndef result(a: int, b: int) -> int:\n    if same(a, b):\n        return answer()\n    else:\n        return pick(False)\n\ndef main() -> int:\n    return result(21, 21)\n'
        def write_manifest():
            for n,s in sources.items():(root/n).write_text(s)
            manifest='PYTHONSOURCEPROJECT 1\nname pyproject\nversion 1.0.0\nmodules independent\n'
            for n in ('durmain.py','durunitlogic.py','durunitmath.py'):
                manifest+=f'{"entry" if n=="durmain.py" else "module"} {n} {digest(root/n)}\n'
            (root/'python.import').write_text(manifest)
            return digest(root/'python.import')
        pin=write_manifest(); snapshot={p.name:digest(p) for p in root.iterdir()}
        args=('typed','project','import-source',root,'--from','python','--manifest-sha256',pin,'--into')
        call(b,*args,P(td)/'old',ok=False);counts['prior_route_refused']+=1
        for cli,folder in ((c,'new'),(d,'new-cli')):
            target=P(td)/folder;j=json.loads(call(cli,*args,target))
            assert j['profile']=='genesis-typed-python-project-source-import-v1' and j['source_manifest_sha256']==pin and j['source_only'] and not j['executed'] and not j['proof']
            counts['imports']+=1
            assert len(j['source_units'])==3 and digest(target/'project.durir')==j['dur_ir_sha256']
            for row in j['source_units']:
                assert digest(root/row['source'])==row['source_sha256'] and digest(target/row['output'])==row['output_sha256']
            for x in range(-4,5):
                for y in range(-4,5):
                    native=int(call(py,'-B','-c',f'import durmain; print(durmain.result({x},{y}))',cwd=root))
                    vm=json.loads(call(cli,'typed','run',target/'project.durir','--function','result','--arg',x,'--arg',y))
                    assert vm['outcome']=='returned' and vm['value']=={'int':str(native)}
                    counts['matched']+=1
            assert {p.name:digest(p) for p in root.iterdir()}==snapshot
        old=sources['durmain.py']
        # Unsupported ordinary syntax: arbitrary imports and missing declared import.
        for n,s in enumerate((old.replace('from durunitlogic import same\n',''), 'import math\n'+old)):
            sources['durmain.py']=s;pin=write_manifest();out=P(td)/f'unsupported{n}'
            call(c,'typed','project','import-source',root,'--from','python','--manifest-sha256',pin,'--into',out,ok=False)
            assert not out.exists();counts['negative_syntax']+=1
    print(json.dumps({'candidate_sha256':digest(c),'baseline_sha256':digest(b),'dur_cli_sha256':digest(d),'python_sha256':digest(py),'counts':counts,'proof':False,'unexpected':0},indent=2))
if __name__=='__main__':main()
