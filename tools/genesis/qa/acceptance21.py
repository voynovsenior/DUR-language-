#!/usr/bin/env python3
"""Independent typed DPM v2 and legacy isolation qualification.

Self-authored pure scalar sources and temporary directories only. No
dependency resolution or native foreign execution.
"""
import argparse
import collections
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(name):
    return f"DURPROJECT 2\nname {name}\nversion 0.1.0\nprofile typed\nentry main.dur\n".encode()


def qualify(binary,reference=None,alias=None,baseline_only=False):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        def run(*args,exe=binary,code=0,clean=False):
            p=subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=60)
            if p.returncode!=code or (clean and (p.stdout or not p.stderr)):
                raise AssertionError(f"{args}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def typed(*args,exe=binary,code=0,clean=False):
            return run("typed",*args,exe=exe,code=code,clean=clean)
        def snapshot(folder):
            return {p.relative_to(folder):p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        def project(name,source=None,lock=True):
            p=root/name;typed("new",p)
            check(set(x.name for x in p.iterdir())=={"dur.project","main.dur"},"new","exact inventory")
            check((p/"dur.project").read_bytes()==manifest(name),"new","v2 manifest")
            if source is not None:(p/"main.dur").write_text(source)
            if lock:typed("project","lock",p)
            return p
        def refuse(p,action,typed_mode=True,*extra):
            before=snapshot(p)
            if typed_mode:typed("project",action,p,*extra,code=1,clean=True)
            else:run("project",action,p,*extra,code=1,clean=True)
            check(snapshot(p)==before,"refusal",f"{action}/{typed_mode}/{extra}")
        def vm(src,fn="main",values=(),exe=binary):
            flags=["--function",fn]
            for a in values:
                flags.extend(["--arg","true" if a is True else "false" if a is False else str(a)])
            return json.loads(typed("run",src,*flags,exe=exe))
        if baseline_only:
            missing=root/"typed-v2"
            typed("new",missing,code=1,clean=True)
            check(not missing.exists(),"baseline","typed project creation absent")
            return counts
        caps=json.loads(typed("capabilities"))
        check(caps["format"]=="DURIR 8 i64-bool-checked" and caps["source_import"] is True and
              caps["machine_certification"] is False and caps["project_manager"] is True,
              "boundary","typed project capability and explicit limits")
        # Default starter and exact deterministic lock; no automatic lock or
        # artifact, no legacy reinterpretation and no overwrite.
        a=project("alpha",lock=False)
        bparent=root/"second";bparent.mkdir()
        b=bparent/"alpha";typed("new",b)
        check((b/"dur.project").read_bytes()==manifest("alpha"),"new","same manifest independent of location")
        for p in (a,b):
            before=snapshot(p)
            typed("new",p,code=1,clean=True);check(snapshot(p)==before,"new","no overwrite")
            for action in ("check","build","run","test"):refuse(p,action)
            ir=typed("ir",p/"main.dur")
            check(ir.startswith(b"DURIR 8 i64-bool-checked\n"),"wire","typed starter")
            typed("project","lock",p)
            wanted=(f"DURLOCK 2\nprofile typed\nmanifest {sha((p/'dur.project').read_bytes())}\n"
                    f"source {sha((p/'main.dur').read_bytes())}\nir {sha(ir)}\n").encode()
            check((p/"dur.lock").read_bytes()==wanted,"lock","exact typed SHA-256 lock")
            refuse(p,"lock")
            for action in ("lock","check","build","run","test"):refuse(p,action,False)
            before=snapshot(p)
            status=typed("project","check",p)
            check(b"DURIR 8 i64-bool-checked" in status and b"locked" in status,"check","typed profile")
            check(snapshot(p)==before,"check","no writes")
            check(json.loads(typed("project","run",p))==vm(p/"main.dur"),"run","exact typed VM")
            check(snapshot(p)==before,"run","no writes")
            typed("project","build",p)
            check((p/"project.durir").read_bytes()==ir,"build","exact typed wire")
            check(vm(p/"project.durir")==vm(p/"main.dur"),"build","executable typed IR")
            refuse(p,"build")
        check((a/"dur.lock").read_bytes()==(b/"dur.lock").read_bytes(),"lock","different paths same bytes")
        race=project("race",lock=False)
        for action,artifact in [("lock","dur.lock"),("build","project.durir")]:
            jobs=[subprocess.Popen([binary,"typed","project",action,race],cwd=root,
                                   stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(8)]
            results=[(job.communicate(timeout=30),job.returncode) for job in jobs]
            check(sum(rc==0 for _,rc in results)==1,"publication","exactly one "+action+" publisher")
            check(all(rc==0 or (not output[0] and bool(output[1])) for output,rc in results),
                  "publication","losing publishers refuse cleanly")
            check((race/artifact).is_file() and not any(x.name.startswith(".dur-pending-") for x in race.iterdir()),
                  "publication","complete artifact; no temp remains")
        # Non-default admitted entry must actually replace the starter source.
        alternate=project("alternate",lock=False)
        (alternate/"dur.project").write_bytes(manifest("alternate").replace(b"entry main.dur",b"entry entry.dur"))
        entry=alternate/"entry.dur"
        entry.write_text("bool id(bool x){return x;} int main(){if(id(true)){return 84/0;}else{return 0;}}")
        typed("project","lock",alternate)
        report=json.loads(typed("project","run",alternate))
        check(report==vm(entry) and report["trap"]["kind"]=="division_by_zero","run","alternate typed entry trap")
        typed("project","build",alternate)
        check((alternate/"project.durir").read_bytes()==typed("ir",entry),"build","alternate entry exact")
        for slug in ("Bad","space name","bad.name","con","com0","lpt0","a"*65):
            bad=root/slug;typed("new",bad,code=1,clean=True)
            check(not bad.exists(),"new","invalid portable slug")
        invalid_source=project("invalid-source","bool main(){return true;}",lock=False)
        refuse(invalid_source,"lock")
        check(not (invalid_source/"dur.lock").exists(),"refusal","typed invalid main cannot lock")
        # No legacy reading of a typed artifact, no typed reading of legacy
        # wire; project profiles are selected explicitly.
        run("ir",a/"project.durir",code=1,clean=True);run("run",a/"project.durir",code=1,clean=True)
        check(True,"boundary","legacy CLI refuses typed wire")
        old=project("typed-tests","""
bool same(bool flag){return !flag;}
bool compare(int a,int b){return a<b;}
int test_z(){return 0;}
int test_(){if(same(false)){return 0;}else{return 9;}}
int test_a(){bool a=compare(-7,1);if(a&&same(false)){return 0;}else{return 1;}}
int Test_ignore(){return 1/0;}
int main(){return 1/0;}
""")
        def suite(p,expected,code):
            before=snapshot(p)
            raw=typed("project","test",p,code=code)
            report=json.loads(raw)
            check(set(report)=={"profile","project","version","status","total","passed","failed","max_tests",
                                "fuel_per_test","fuel_used","tests"},"suite-schema","exact report keys")
            check(report["profile"]=="genesis-typed-project-test-v1" and report["project"]==p.name and
                  report["version"]=="0.1.0" and report["max_tests"]==32 and report["fuel_per_test"]==65536,
                  "suite-schema","profile and limits")
            check(report["status"]==("passed" if code==0 else "failed") and report["total"]==len(expected) and
                  report["passed"]==sum(v==0 for v in expected.values()) and report["failed"]==sum(v!=0 for v in expected.values()),
                  "suite","summary")
            check([x["name"] for x in report["tests"]]==sorted(expected),"suite","sorted discovery")
            check(report["fuel_used"]==sum(x["fuel_used"] for x in report["tests"])<=32*65536,
                  "fuel","sum of independent budgets")
            for t in report["tests"]:
                want=expected[t["name"]];direct=vm(p/"main.dur",t["name"])
                check(t["fuel_used"]==direct["fuel_used"]<=65536,"fuel","exact per test")
                check(t["status"]==("passed" if want==0 else "failed"),"suite",t["name"]+" status")
                if type(want) is str:
                    check(set(t)=={"name","status","outcome","trap","fuel_used"} and t["outcome"]=="trapped" and
                          direct["trap"]==t["trap"] and t["trap"]["kind"]==want,"suite",(t["name"],want))
                else:
                    check(set(t)=={"name","status","outcome","value","fuel_used"} and t["outcome"]=="returned" and
                          t["value"]==str(want) and direct["value"]=={"int":str(want)},"suite",(t["name"],want))
            check(typed("project","test",p,code=code)==raw,"suite","deterministic bytes")
            check(snapshot(p)==before,"read-only","suite makes no changes")
            if alias:
                check(typed("project","test",p,exe=alias,code=code)==raw,"alias","dur typed project test")
            return report
        suite(old,{"test_":0,"test_a":0,"test_z":0},0)
        check(json.loads(typed("project","run",old))["trap"]["kind"]=="division_by_zero","suite","implicit main not run")
        failing=project("failing","""
bool check(bool flag,int d){if(flag&&1/d>0){return true;}else{return false;}}
int test_a(){if(check(true,0)){return 1;}else{return 0;}}
int test_b(){return 9223372036854775807+1;}
int test_c(){return 1<<64;}
int test_d(){return -7;}
int test_e(){return 4;}
int test_z(){if(check(false,0)){return 1;}else{return 0;}}
int main(){return 0;}
""")
        suite(failing,{"test_a":"division_by_zero","test_b":"overflow","test_c":"invalid_shift",
                       "test_d":-7,"test_e":4,"test_z":0},1)
        for n in (32,33):
            p=project(f"count-{n}","".join(f"int test_{i:02}(){{return 0;}}" for i in reversed(range(n)))+
                      "int main(){return 42;}")
            if n==32:suite(p,{f"test_{i:02}":0 for i in range(n)},0)
            else:refuse(p,"test")
        # Typed explicit return makes f0 cost 2, fN =2*f(N-1)+4.
        heavy="int f0(){return 0;}"+"".join(f"int f{i}(){{return f{i-1}()+f{i-1}();}}" for i in range(1,14))
        heavy+="int test_a(){return f13();} int test_b(){return f13();} int main(){return 0;}"
        p=project("heavy",heavy);report=suite(p,{"test_a":0,"test_b":0},0)
        check(report["fuel_used"]==98300 and all(t["fuel_used"]==49150 for t in report["tests"]),
              "fuel","per-test budget reset, aggregate above single limit")
        for name,source in [
            ("no-tests","int main(){return 0;}"),
            ("bool-test","bool test_a(){return true;} int test_z(){return 0;} int main(){return 0;}"),
            ("arity-test","int test_a(){return 1/0;} int test_z(bool a){if(a){return 0;}else{return 1;}} int main(){return 0;}"),
        ]:
            p=project(name,source);refuse(p,"test")
        # Stale and malicious files, including profile tampering, must fail
        # before creating an artifact or report. No path outside the project.
        p=project("tampered","bool id(bool x){return x;} int test_a(){return 0;} int main(){if(id(true)){return 42;}else{return 0;}}")
        for file,bad in [
            ("main.dur",b"int main(){return 1;}"),
            ("dur.project",(p/"dur.project").read_bytes().replace(b"profile typed",b"profile legacy")),
            ("dur.project",(p/"dur.project").read_bytes().replace(b"0.1.0",b"0.1.1")),
            ("dur.lock",(p/"dur.lock").read_bytes().replace(b"DURLOCK 2",b"DURLOCK 1")),
            ("dur.lock",(p/"dur.lock").read_bytes().replace(b"profile typed",b"profile legacy")),
            ("dur.lock",(p/"dur.lock").read_bytes()+b"\n"),
            ("dur.lock",(p/"dur.lock").read_bytes().replace(sha((p/"main.dur").read_bytes()).encode(),b"0"*64)),
            ("dur.lock",(p/"dur.lock").read_bytes().replace(sha((p/"dur.project").read_bytes()).encode(),b"0"*64)),
            ("dur.lock",(p/"dur.lock").read_bytes().replace(sha(typed("ir",p/"main.dur")).encode(),b"0"*64)),
        ]:
            path=p/file;saved=path.read_bytes();path.write_bytes(bad)
            for action in ("check","run","build","test"):refuse(p,action)
            check(not (p/"project.durir").exists(),"tamper","no publication")
            path.write_bytes(saved)
        for oldfield,newfield in [
            (b"profile typed",b"profile typed\nprofile typed"),
            (b"profile typed",b"profile unknown"),
            (b"profile typed",b"profile typed\ndependency lib 1.0.0"),
            (b"entry main.dur",b"entry ../outside.dur"),
            (b"entry main.dur",b"entry /tmp/outside.dur"),
            (b"entry main.dur",b"entry sub\\outside.dur"),
            (b"entry main.dur",b"entry con.dur"),
            (b"version 0.1.0",b"version 01.1.0"),
            (b"DURPROJECT 2",b"DURPROJECT 1"),
        ]:
            folder=root/("invalid-"+str(counts["bad-manifest"]));folder.mkdir()
            (folder/"dur.project").write_bytes(manifest(folder.name).replace(oldfield,newfield))
            (folder/"main.dur").write_text("int main(){return 0;}")
            refuse(folder,"lock");check(not (folder/"dur.lock").exists(),"bad-manifest",newfield)
        # Replacing valid input with symlinks must not grant access or use
        # the otherwise valid external bytes.
        for file in ("dur.project","main.dur","dur.lock"):
            path=p/file;saved=path.read_bytes()
            target=root/("outside-"+file);target.write_bytes(saved)
            path.unlink();path.symlink_to(target)
            for action in ("check","run","build","test"):refuse(p,action)
            check(path.is_symlink() and target.read_bytes()==saved,"symlink",file)
            path.unlink();path.write_bytes(saved)
        target=root/"outside-artifact";target.write_bytes(b"keep")
        (p/"project.durir").symlink_to(target);refuse(p,"build")
        check(target.read_bytes()==b"keep","symlink","artifact unchanged")
        (p/"project.durir").unlink()
        link=root/"alias";link.symlink_to(p,target_is_directory=True)
        for action in ("check","run","build","test"):refuse(link,action)
        for extra in [("--out",root/"report.json"),("--fuel","1"),("--function","test_a"),("--trace","1")]:
            refuse(p,"test",True,*extra)
            check(not (root/"report.json").exists(),"refusal","no report file")
        # Actual typed CLI check/run/typed args unchanged, and existing v1
        # project lock still valid after adding v2.
        if reference:
            for body in ["int main(){return 42;}","bool id(bool a){return !a;} int main(){if(id(false)){return 42;}else{return 0;}}"]:
                src=root/"old-typed.dur";src.write_text(body)
                for args in [("ir",src),("run",src),("check",src),*[( "convert",src,"--to",lang) for lang in ("c","rust","python","go")]]:
                    check(typed(*args)==typed(*args,exe=reference),"legacy-typed",args[0])
            src=root/"old-scalar.dur"
            for body in ("return 6*7;","return 84/2;","return ~0;","return -3>>1;"):
                src.write_text("int main(){"+body+"}")
                for args in [("ir",src),("run",src),*[( "convert",src,"--to",lang) for lang in ("c","rust","python","go")]]:
                    check(run(*args)==run(*args,exe=reference),"legacy-scalar",args[0])
            prior=root/"previous";run("new",prior,exe=reference)
            (prior/"main.dur").write_text("int test_a(){return 0;} int main(){return 42;}")
            run("project","lock",prior,exe=reference)
            before=snapshot(prior)
            for action in ("check","run","test"):
                args=("project",action,prior)
                check(run(*args)==run(*args,exe=reference),"legacy-project",action)
            check(snapshot(prior)==before,"legacy-project","no mutation")
            for action in ("lock","check","run","build","test"):refuse(prior,action)
            if alias:
                # The typed project alias cannot use a renderer-like extra argument.
                check(typed("project","run",p,exe=alias)==typed("project","run",p),"alias","run")
                check(typed("project","check",p,exe=alias)==typed("project","check",p),"alias","check")
                aliased=root/"alias-new"
                typed("new",aliased,exe=alias)
                check((aliased/"dur.project").read_bytes()==manifest("alias-new"),"alias","new manifest")
                typed("project","lock",aliased,exe=alias);typed("project","build",aliased,exe=alias)
                check((aliased/"project.durir").read_bytes()==typed("ir",aliased/"main.dur"),"alias","lock/build")

        return counts

def qualify_boolean_checker(binary,checker):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok:raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        samples={
            "before":"bool proof(bool a,bool b){return !(a!=b);} int main(){return 0;}",
            "after":"bool proof(bool a,bool b){return a==b;} int main(){return 0;}",
            "mutant":"bool proof(bool a,bool b){return !a==b;} int main(){return 0;}",
            "branch":"bool proof(bool a,bool b){if(a){return b;}else{return 1/0>0;}} int main(){return 0;}",
        }
        def wire(n):return root/(n+".durir")
        for n,text in samples.items():
            src=root/(n+".dur");src.write_text(text)
            subprocess.run([binary,"typed","ir",src,"--out",wire(n)],check=True,capture_output=True,timeout=60)
        def compare(n,code):
            p=subprocess.run([sys.executable,checker,wire("before"),wire(n),"proof"],
                             capture_output=True,timeout=60)
            check(p.returncode==code,"l4-status",n)
            return json.loads(p.stdout)
        def vm(n,args):
            flags=["--function","proof"]
            for a in args:flags+=["--arg","true" if a else "false"]
            result=json.loads(subprocess.check_output([binary,"typed","run",wire(n),*flags],timeout=30))
            return result["value"]["bool"]
        r=compare("after",0)
        check(r["status"]=="VERIFIED" and r["checked_inputs"]==4,"l4-proof","all four inputs")
        values=[]
        for pair in itertools.product((False,True),repeat=2):
            a=vm("before",pair);b=vm("after",pair)
            check(a==b,"l4-vm","actual compiled truth table")
            values.append(int(a))
        check(r["truth_table_sha256"]==sha(bytes(values)),"l4-proof","independent actual VM table digest")
        r=compare("mutant",2)
        check(r["status"]=="FAILED","l4-proof","counterexample")
        pair=r["counterexample"]["args"]
        check(vm("before",pair)==r["counterexample"]["before"] and vm("mutant",pair)==r["counterexample"]["after"],
              "l4-vm","counterexample reproduces actual VM")
        r=compare("branch",2)
        check(r["status"]=="UNSUPPORTED","l4-scope","actual compiled arithmetic branch outside Bool proof profile")
        # A successfully compiled input is removed to exercise unreadable
        # input UNKNOWN rather than confuse it with proof counterexample.
        wire("after").rename(root/"moved.durir")
        r=compare("after",2)
        check(r["status"]=="UNKNOWN","l4-scope","compiled input now absent")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path);p.add_argument("--reference",type=Path)
    p.add_argument("--dur",type=Path);p.add_argument("--baseline-only",action="store_true")
    p.add_argument("--boolean-checker",type=Path)
    a=p.parse_args()
    if not a.baseline_only and not a.reference:p.error("--reference required")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,
                   a.dur.resolve(strict=True) if a.dur else None,a.baseline_only)
    if a.boolean_checker and not a.baseline_only:
        counts.update(qualify_boolean_checker(a.genesis.resolve(strict=True),a.boolean_checker.resolve(strict=True)))
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"typed DPM v2 locked local projects only"},sort_keys=True))
