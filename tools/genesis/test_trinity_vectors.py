#!/usr/bin/env python3
"""Real pinned tool qualification, deliberate mutation, bounds and no-write controls."""
import argparse,collections,hashlib,json,sys,tempfile,time,subprocess
from pathlib import Path
import trinity_vectors as t

SOURCE="""int foo_bar(int a,int b){return a^b;}
int add(int a,int b){return a+b;}
int divi(int a,int b){return a/b;}
int left(int a,int b){return a<<b;}
bool lazy(bool flag,int d){return flag || 1/d>0;}
int main(){return 42;}
"""
def snap(root):
    return {str(p.relative_to(root)):(p.stat().st_mode,p.stat().st_mtime_ns,t.sha(p.read_bytes()) if p.is_file() else None) for p in (root,*root.rglob("*"))}

def qualify(compiler,node):
    cp=t.sha(compiler.read_bytes());np=t.sha(node.read_bytes());counts=collections.Counter()
    rows=[{"function":"foo_bar","args":["1","1"]},{"function":"foo_bar","args":["2","1"]},
      {"function":"add","args":["9007199254740993","2"]},{"function":"add","args":["9223372036854775807","1"]},
      {"function":"divi","args":["1","0"]},{"function":"left","args":["1","64"]},
      {"function":"lazy","args":[True,"0"]},{"function":"lazy","args":[False,"0"]},{"function":"main","args":[]}]
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);src=root/"source.dur";src.write_text(SOURCE)
        vectors=root/"vectors.json";vectors.write_text(json.dumps({"format":"dur-trinity-vectors-v1","vectors":rows}))
        def api(s=src,v=vectors,c=compiler,p=cp,n=node,q=np,**kw):
            before=snap(root);r=t.qualify(s,v,c,p,n,q,**kw);assert snap(root)==before;return r
        def cli(s=src):
            before=snap(root)
            r=subprocess.run([sys.executable,str(Path(t.__file__).resolve()),"--input",s,"--vectors",vectors,"--compiler",compiler,"--compiler-sha256",cp,"--node",node,"--node-sha256",np],capture_output=True,timeout=100)
            assert not r.stderr and snap(root)==before;return r.returncode,json.loads(r.stdout)
        rc,good=cli();assert rc==0 and good["status"]=="MATCHED_TESTS" and good["matched"]==len(rows) and not good["proof"];counts["source_cli_matches"]+=len(rows)
        expected=[["i64","0"],["i64","3"],["i64","9007199254740995"],["trap","overflow"],["trap","division_by_zero"],["trap","invalid_shift"],["bool",True],["trap","division_by_zero"],["i64","42"]]
        assert [x["vm"] for x in good["observations"]]==expected and [x["node"] for x in good["observations"]]==expected
        ir=root/"source.durir";ir.write_bytes(subprocess.check_output([compiler,"typed","ir",src]))
        rc,wire=cli(ir);assert rc==0 and wire["status"]=="MATCHED_TESTS" and wire["matched"]==len(rows) and wire["ir_sha256"]==good["ir_sha256"] and wire["javascript_sha256"]==good["javascript_sha256"];counts["wire_cli_matches"]+=len(rows)
        def mutant(data):
            old=b"const t2 = (dur_arg_a) ^ (dur_arg_b);";new=b"const t2 = (dur_arg_a) | (dur_arg_b);"
            assert data.count(old)==1
            return data.replace(old,new)
        m=api(_test_transform=mutant);assert m["status"]=="FAILED" and m["matched"]==len(rows)-1 and m["mismatches"]==[{"index":0,"function":"foo_bar","vm":["i64","0"],"node":["i64","1"]}];counts["mutant_expected_changes"]+=1
        counts["mutant_matched"]+=m["matched"]
        for bad in (b'{"format":"dur-trinity-vectors-v1","vectors":[]}', b'{"format":"dur-trinity-vectors-v1","vectors":[{"function":"x","args":[1]}]}',
                    b'{"format":"dur-trinity-vectors-v1","vectors":[{"function":"x","args":["-0"]}]}',
                    b'{"format":"dur-trinity-vectors-v1","vectors":[{"function":"x","args":["9223372036854775808"]}]}',
                    b'{"format":"dur-trinity-vectors-v1","format":"dur-trinity-vectors-v1","vectors":[]}',
                    json.dumps({"format":"dur-trinity-vectors-v1","vectors":[rows[-1]]*65}).encode()):
            bv=root/"bad.json";bv.write_bytes(bad);r=api(v=bv);assert r["status"]=="UNSUPPORTED" and not r["matched"];counts["invalid_vectors_refused"]+=1
        bad=root/"bad-source.dur";bad.write_text("invalid DUR")
        assert api(s=bad)["status"]=="UNSUPPORTED";counts["invalid_source"]+=1
        fake=root/"fake";marker=root/"marker";fake.write_text("#!/bin/sh\n: > '"+str(marker)+"'\n");fake.chmod(0o700)
        assert api(c=fake,p="0"*64)["status"]=="UNSUPPORTED" and not marker.exists();counts["wrong_compiler_pin_not_executed"]+=1
        assert api(n=fake,q="0"*64)["status"]=="UNSUPPORTED" and not marker.exists();counts["wrong_node_pin_not_executed"]+=1
        absent=root/"unknown.json";absent.write_text(json.dumps({"format":"dur-trinity-vectors-v1","vectors":[{"function":"unknown","args":[]}]}))
        assert api(v=absent)["status"]=="UNSUPPORTED";counts["unknown_function_refused"]+=1
        linked=root/"link.dur";linked.symlink_to(src)
        # api() snapshot follows symlink in this fixture and verifies it remains.
        assert api(s=linked)["status"]=="UNSUPPORTED";counts["symlink_input_refused"]+=1
        for code,deadline,limit,reason in (("import time; time.sleep(3)",.2,1024,"deadline"),("print('x'*20000)",3,1024,"output limit")):
            try:t.run_bounded([sys.executable,"-c",code],root,time.monotonic()+deadline,limit)
            except t.Refusal as ex:assert reason in str(ex);counts["child_bound_refused"]+=1
            else:raise AssertionError("child bound did not refuse")
        return {"compiler_sha256":cp,"node_sha256":np,"counts":dict(counts),"proof":False,"match_receipt":good,"mutant_receipt":m}
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for flag in ("compiler","node","report"):p.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.compiler.resolve(),a.node.resolve()),indent=2)+"\n")
