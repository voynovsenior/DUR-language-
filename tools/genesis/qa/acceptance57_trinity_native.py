"""Actual Rust native Trinity CLI acceptance on both frontends."""
import argparse,collections,hashlib,json,subprocess,tempfile
from pathlib import Path
SOURCE="""int foo_bar(int a,int b){return a^b;}
int add(int a,int b){return a+b;}
int divi(int a,int b){return a/b;}
int left(int a,int b){return a<<b;}
bool lazy(bool flag,int d){return flag || 1/d>0;}
int main(){return 42;}
"""
VECTORS="""DURVECTORS 1
foo_bar 1 1
foo_bar 2 1
add 9007199254740993 2
add 9223372036854775807 1
divi 1 0
left 1 64
lazy true 0
lazy false 0
main
"""
EXPECTED=[["i64","0"],["i64","3"],["i64","9007199254740995"],["trap","overflow"],["trap","division_by_zero"],["trap","invalid_shift"],["bool",True],["trap","division_by_zero"],["i64","42"]]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def snap(root):
    return {str(p.relative_to(root)):(p.lstat().st_mode,p.lstat().st_mtime_ns,sha(p) if p.is_file() else None) for p in (root,*root.rglob("*"))}
def qualify(genesis,dur,node):
    pin=sha(node);counts=collections.Counter();receipts=[]
    with tempfile.TemporaryDirectory() as d:
        wd=Path(d);source=wd/"source.dur";source.write_text(SOURCE)
        vectors=wd/"cases.durvectors";vectors.write_text(VECTORS)
        wire=wd/"source.durir";wire.write_bytes(subprocess.check_output([genesis,"typed","ir",source]))
        def call(b,s,v,n=node,pin=pin,extra=(),rc=0):
            before=snap(wd);r=subprocess.run([b,"typed","trinity",s,"--to","javascript","--vectors",v,"--node",n,"--node-sha256",pin,*extra],capture_output=True,timeout=30)
            assert r.returncode==rc and snap(wd)==before,(r.returncode,r.stdout,r.stderr)
            if extra:return r
            assert not r.stderr
            return json.loads(r.stdout)
        for b in (genesis,dur):
            for src in (source,wire):
                r=call(b,src,vectors);assert r["status"]=="MATCHED_TESTS" and not r["proof"] and r["matched"]==9 and r["vector_count"]==9 and not r["mismatches"]
                assert [x["vm"] for x in r["observations"]]==EXPECTED and [x["node"] for x in r["observations"]]==EXPECTED
                assert r["source_sha256"]==sha(src) and r["vectors_sha256"]==sha(vectors) and r["ir_sha256"]==sha(wire) and r["node_sha256"]==pin
                receipts.append(r);counts["actual_observations"]+=9
            assert receipts[-1]["javascript_sha256"]==receipts[-2]["javascript_sha256"]
            for raw in ("DURVECTORS 1\nmain -0\n","DURVECTORS 1\nmain +1\n","DURVECTORS 1\nmain  1\n","DURVECTORS 1\nmain 9223372036854775808\n","DURVECTORS 1\nmain","DURVECTORS 1\n\n","DURVECTORS 1\n"+"main\n"*65,"DURVECTORS 1\nunknown\n","DURVECTORS 1\nfoo_bar true 1\n"):
                bad=wd/"bad-vector";bad.write_text(raw);r=call(b,source,bad,rc=2);assert r["status"]=="UNSUPPORTED" and not r["proof"];counts["invalid_no_write"]+=1
            fake=wd/"fake";marker=wd/"marker";fake.write_text("#!/bin/sh\n: > '"+str(marker)+"'\n");fake.chmod(0o700)
            r=call(b,source,vectors,n=fake,pin="0"*64,rc=2);assert r["status"]=="UNSUPPORTED" and not marker.exists();counts["wrong_pin_not_executed"]+=1
            badsrc=wd/"bad-source.dur";badsrc.write_text("invalid DUR")
            r=call(b,badsrc,vectors,rc=2);assert r["status"]=="UNSUPPORTED";counts["invalid_no_write"]+=1
            link=wd/f"link-{b.name}.dur";link.symlink_to(source)
            r=call(b,link,vectors,rc=2);assert r["status"]=="UNSUPPORTED";counts["symlink_input_refused"]+=1
            target=wd/"forbidden-report.json";call(b,source,vectors,extra=("--out",target),rc=1);assert not target.exists();counts["out_refused"]+=1
            maxrows=wd/"maxrows";maxrows.write_text("DURVECTORS 1\n"+"main\n"*64)
            assert call(b,source,maxrows)["matched"]==64;counts["maximum_vector_admitted"]+=64
        assert receipts[0]["javascript_sha256"]==receipts[3]["javascript_sha256"]
    return {"genesis_sha256":sha(genesis),"dur_sha256":sha(dur),"node_sha256":pin,"counts":dict(counts),"proof":False,"receipts":receipts}
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for flag in ("genesis","dur","node","report"):p.add_argument("--"+flag,type=Path,required=True)
    a=p.parse_args();a.report.write_text(json.dumps(qualify(a.genesis.resolve(),a.dur.resolve(),a.node.resolve()),indent=2)+"\n")
