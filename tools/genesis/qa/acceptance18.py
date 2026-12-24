#!/usr/bin/env python3
"""Independent locked Genesis DPM test-runner acceptance.

Only trusted pure arithmetic DUR fixtures are constructed. No external
dependency, file mutation beyond the temporary test project, or native code.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import tempfile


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
        def snapshot(folder):
            return {p.relative_to(folder):p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        def project(name,source,lock=True,exe=binary):
            p=root/name; run("new",p,exe=exe)
            (p/"main.dur").write_text(source)
            if lock: run("project","lock",p,exe=exe)
            return p
        def refusal(p,*args):
            before=snapshot(p)
            run("project","test",p,*args,code=1,clean=True)
            check(snapshot(p)==before,"refusal",str(args))
            if alias:
                run("project","test",p,*args,exe=alias,code=1,clean=True)
                run("test",p,*args,exe=alias,code=1,clean=True)
                check(snapshot(p)==before,"alias","refusal no mutation")
        if baseline_only:
            p=project("baseline","int test_a(){return 0;} int main(){return 0;}")
            before=snapshot(p)
            run("project","test",p,code=1,clean=True)
            check(snapshot(p)==before,"baseline","test command absent")
            return counts
        def validate(p,names,expected,code):
            before=snapshot(p)
            raw=run("project","test",p,code=code)
            report=json.loads(raw)
            check(set(report)=={"profile","project","version","status","total","passed","failed","max_tests",
                                "fuel_per_test","fuel_used","tests"},"schema","exact suite fields")
            check(report["profile"]=="genesis-project-test-v1" and report["project"]==p.name and
                  report["version"]=="0.1.0" and report["max_tests"]==32 and report["fuel_per_test"]==65536,
                  "schema","version and bounds")
            check(report["total"]==len(names) and report["passed"]==sum(x==0 for x in expected.values()) and
                  report["failed"]==sum(x!=0 for x in expected.values()) and
                  report["status"]==("passed" if code==0 else "failed"),"summary","exact aggregate")
            check([x["name"] for x in report["tests"]]==sorted(names),"discovery","canonical order")
            check(report["fuel_used"]==sum(x["fuel_used"] for x in report["tests"])<=32*65536,
                  "fuel","sum of actual independent test budgets")
            for item in report["tests"]:
                name=item["name"]; want=expected[name]
                direct=json.loads(run("run",p/"main.dur","--function",name))
                check(item["fuel_used"]==direct["fuel_used"]<=65536,"fuel",name+" exact VM fuel")
                check(item["status"]==("passed" if want==0 else "failed"),"outcome",name)
                if type(want) is str:
                    check(set(item)=={"name","status","outcome","trap","fuel_used"} and
                          item["outcome"]=="trapped" and item["trap"]==direct["trap"] and
                          item["trap"]["kind"]==want,"outcome",(name,want))
                else:
                    check(set(item)=={"name","status","outcome","value","fuel_used"} and
                          item["outcome"]=="returned" and item["value"]==direct["value"]==str(want),
                          "outcome",(name,want))
            check(run("project","test",p,code=code)==raw,"determinism","byte identical test report")
            check(snapshot(p)==before,"read_only","no lock/artifact/source mutation")
            if alias:
                check(run("project","test",p,exe=alias,code=code)==raw,"alias","dur project test exact")
                check(run("test",p,exe=alias,code=code)==raw,"alias","dur test exact")
            return report
        # The trap in ordinary main is deliberate; no implicit main execution.
        passed=project("passing","""
int test_z(){return helper(7,7);}
int test_a(){if(1==1||1/0==0){return 0;}else{return 9;}}
int test_(){return 0;}
int helper(int a,int b){return a-b;}
int Test_ignored(){return 1/0;}
int test(){return 1/0;}
int prefix_test_x(){return 1/0;}
int main(){return 1/0;}
""")
        validate(passed,["test_z","test_a","test_"],{"test_z":0,"test_a":0,"test_":0},0)
        direct=json.loads(run("project","run",passed))
        check(direct["outcome"]=="trapped" and direct["trap"]["kind"]=="division_by_zero",
              "discovery","main trap not executed by test runner")
        failed=project("failing","""
int test_z_success(){return 0;}
int test_a_divzero(){return 12/0;}
int test_b_overflow(){return 9223372036854775807+1;}
int test_c_shift(){return 1<<64;}
int test_d_negative(){return -7;}
int test_e_positive(){return 4;}
int test_f_child(){return helper(0);}
int helper(int n){return 1/n;}
int main(){return 0;}
""")
        expected={"test_z_success":0,"test_a_divzero":"division_by_zero","test_b_overflow":"overflow",
                  "test_c_shift":"invalid_shift","test_d_negative":-7,"test_e_positive":4,
                  "test_f_child":"division_by_zero"}
        validate(failed,list(expected),expected,1)
        # Exact boundary of discovery count. 32 is accepted; 33 is refused.
        for n in (32,33):
            source="".join(f"int test_{i:02}(){{return 0;}}" for i in reversed(range(n)))+"int main(){return 42;}"
            p=project(f"count-{n}",source)
            if n==32:
                expected={f"test_{i:02}":0 for i in range(n)}
                validate(p,list(expected),expected,0)
            else: refusal(p)
        # Two high-fuel independent tests: each nearly reaches its budget.
        # f0 costs one op; fN costs 2*f(N-1)+3, hence f14=65533.
        heavy="int f0(){return 0;}"+"".join(
            f"int f{i}(){{return f{i-1}()+f{i-1}();}}" for i in range(1,15))
        heavy+="int test_a(){return f14();} int test_b(){return f14();} int main(){return 0;}"
        p=project("heavy",heavy)
        report=validate(p,["test_a","test_b"],{"test_a":0,"test_b":0},0)
        check(report["fuel_used"]==131068 and all(t["fuel_used"]==65534 for t in report["tests"]),
              "fuel","test budget reset, total exceeds one test budget")
        over=project("over-budget","int f0(){return 0;}"+"".join(
            f"int f{i}(){{return f{i-1}()+f{i-1}();}}" for i in range(1,16))+
            "int test_over(){return f15();} int main(){return 0;}",lock=False)
        before=snapshot(over)
        run("project","lock",over,code=1,clean=True)
        check(snapshot(over)==before and not (over/"dur.lock").exists(),"fuel","overbudget module cannot lock")
        refusal(over)
        # No tests, parameterized tests, missing lock and tampered snapshot.
        p=project("none","int helper(){return 0;} int main(){return 0;}")
        refusal(p)
        p=project("arity","int test_a(){return 1/0;} int test_z(int value){return value;} int main(){return 0;}")
        refusal(p)
        p=project("unlocked","int test_a(){return 0;} int main(){return 0;}",lock=False)
        refusal(p)
        p=project("tampered","int test_a(){return 0;} int main(){return 0;}")
        for f,bad in [("main.dur",b"int test_a(){return 1;} int main(){return 0;}"),
                      ("dur.project",(p/"dur.project").read_bytes().replace(b"0.1.0",b"0.1.1")),
                      ("dur.lock",(p/"dur.lock").read_bytes()+b"\n")]:
            path=p/f; saved=path.read_bytes(); path.write_bytes(bad)
            refusal(p); path.write_bytes(saved)
        # A symlink pointing at otherwise valid bytes must still be rejected.
        for filename in ("main.dur","dur.lock"):
            path=p/filename; original=path.read_bytes()
            target=root/("external-"+filename); target.write_bytes(original)
            path.unlink(); path.symlink_to(target)
            refusal(p)
            check(path.is_symlink() and target.read_bytes()==original,"refusal","valid symlink "+filename)
            path.unlink(); path.write_bytes(original)
        link=root/"alias-root"; link.symlink_to(p,target_is_directory=True)
        refusal(link)
        # Reject unknown control flags, never create requested output.
        for args in [("--out",root/"report.json"),("--fuel","1"),("--trace","1"),("--function","test_a")]:
            refusal(p,*args)
            check(not (root/"report.json").exists(),"refusal","no output")
        if reference:
            prior=project("previous","int test_a(){return 0;} int main(){return 42;}",exe=reference)
            locked=(prior/"dur.lock").read_bytes()
            # Existing DPM behavior and lock remain unchanged after new test.
            for command in ("check","run"):
                args=("project",command,prior)
                check(run(*args)==run(*args,exe=reference),"legacy",command)
            run("project","build",prior,exe=reference)
            data=(prior/"project.durir").read_bytes()
            report=validate(prior,["test_a"],{"test_a":0},0)
            check((prior/"dur.lock").read_bytes()==locked and (prior/"project.durir").read_bytes()==data,
                  "legacy","prior lock and artifact exact")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path);p.add_argument("--reference",type=Path)
    p.add_argument("--dur",type=Path,help="legacy dur executable carrying DPM aliases")
    p.add_argument("--baseline-only",action="store_true")
    a=p.parse_args()
    if not a.baseline_only and (not a.reference or not a.dur):p.error("--reference and --dur required")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,
                   a.dur.resolve(strict=True) if a.dur else None,a.baseline_only)
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"locked local pure test runner, no external dependency"},sort_keys=True))
