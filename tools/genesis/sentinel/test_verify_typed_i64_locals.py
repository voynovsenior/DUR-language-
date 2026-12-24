"""Independent ordered immutable local L4 proof, actual IR8 VM and native fixture."""
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify_ir_equivalence as scalar
import verify_source
import verify_typed_i64_locals as s

FIX=Path(__file__).parent/"fixtures"
BEFORE=(FIX/"typed-locals-before.durir").read_bytes()
AFTER=(FIX/"typed-locals-after.durir").read_bytes()
MIN=-(1<<63);MAX=(1<<63)-1


def leaf(rows, arity=2, name="f"):
    header=f"fn {name} 0 1 i64"+"".join(f" a{i}:i64" for i in range(arity))
    return ("DURIR 8 i64-bool-checked\n"+header+"\n"+"\n".join(rows)+"\nend\n"+
            ("fn main 2 3 i64\nconst 0\nret\nend\n" if name!="main" else "")).encode("ascii")


class TypedI64Locals(unittest.TestCase):
    def proof(self,l,r,expected="VERIFIED_EQUIVALENT",name="f"):
        result=s.compare(l,r,name);self.assertEqual(result["status"],expected,result)
        if expected=="VERIFIED_EQUIVALENT":
            self.assertEqual((result["profile"],result["proof_kind"]),(s.PROFILE,"ordered-i64-local-bindings-and-return"))
        else:
            self.assertNotIn("proof_kind",result)
        return result

    def test_pinned_source_ir_and_exact_normalization(self):
        result=self.proof(BEFORE,AFTER)
        self.assertEqual((result["bindings"],result["before_operations"],result["after_operations"],result["normal_form_operations"]),(4,26,16,16))
        self.assertEqual(result["before_rewrites"],{"add-right-zero":3,"fold-mul":1,"mul-right-one":1})
        self.assertEqual(result["normal_form_sha256"],"6aa6aec54ccb7fda7d873da9dce488e08128521a93a880c5735ac2fe55a90ead")
        self.assertEqual(scalar.compare(BEFORE,AFTER,"f",checked_constants=True)["status"],"UNKNOWN")

    def test_local_namespace_and_closed_constants_no_inlining(self):
        self.proof(leaf(["arg 1","bind 0","local 0","const 0","add","ret"]),leaf(["arg 1","bind 0","local 0","ret"]))
        self.proof(leaf(["arg 1","bind 0","local 0","ret"]),leaf(["arg 1","bind 0","arg 0","ret"]),"UNKNOWN")
        self.proof(leaf(["arg 1","bind 0","local 0","ret"]),leaf(["arg 1","bind 0","arg 1","ret"]),"UNKNOWN")
        self.proof(leaf(["const 20","const 22","add","bind 0","local 0","ret"]),leaf(["const 42","bind 0","local 0","ret"]))
        self.proof(leaf(["const 42","bind 0","local 0","const 2","mul","ret"]),leaf(["const 42","bind 0","const 84","ret"]),"UNKNOWN")
        self.proof(leaf(["arg 0","bind 0","local 0","const 0","mul","ret"]),leaf(["arg 0","bind 0","const 0","ret"]),"UNKNOWN")
        self.proof(leaf(["const 42","bind 0","local 0","ret"],0,"main"),leaf(["const 42","bind 0","local 0","ret"],0,"main"),name="main")

    def test_ordered_dead_bindings_unsafe_rewrites_and_faults(self):
        first=["arg 0","arg 1","div"];second=["arg 0","const 1","add"]
        def program(a,b):return leaf(a+["bind 0"]+b+["bind 1","const 0","ret"])
        before=program(first,second)
        self.proof(before,program(second,first),"UNKNOWN")
        self.proof(before,leaf(second+["bind 0","const 0","ret"]),"UNKNOWN")
        self.proof(before,program(["const 0"],second),"UNKNOWN")
        self.proof(before,program(first+["const 1","mul"],second+["const 0","add"]))
        self.proof(before,leaf(first+["bind 0"]+second+["bind 1","const 5","bind 2","const 0","ret"]),"UNKNOWN")
        faults=[(["const 1","const 0","div"],"division"),([f"const {MAX}","const 1","add"],"overflow"),
                ([f"const {MIN}","const -1","rem"],"overflow"),(["const 1","const 64","shl"],"shift")]
        for expr,_ in faults:
            bad=leaf(expr+["bind 0","const 0","ret"])
            self.proof(bad,bad)
            self.proof(bad,leaf(["const 0","bind 0","const 0","ret"]),"UNKNOWN")
            self.proof(bad,leaf(expr+["const 0","mul","bind 0","const 0","ret"]),"UNKNOWN")
        self.proof(leaf(["const 1","bind 0","const 2","bind 1","local 1","ret"]),
                   leaf(["const 2","bind 0","const 1","bind 1","local 0","ret"]),"UNKNOWN")

    def test_malformed_binding_refusals_and_resource_limits(self):
        good=leaf(["arg 0","bind 0","local 0","ret"])
        bad=[leaf(rows) for rows in [
            ["local 0","bind 0","arg 0","ret"], ["arg 0","bind 1","arg 0","ret"],
            ["arg 0","bind 0","arg 1","bind 0","local 0","ret"],
            ["arg 0","arg 1","bind 0","ret"], ["bind 0","arg 0","ret"],
            ["arg 0","bind 0","local 1","ret"], ["arg 0","bind 00","local 0","ret"],
            ["arg 0","bind 0","local 00","ret"], ["arg 0","bind 0","local 0"],
            ["arg 0","bind 0","local 0","ret","ret"], ["arg 0","bind 0","local 0","call 0","ret"],
            ["arg 0","bind 0","local 0","brfalse 4","ret"], ["bool true","bind 0","local 0","ret"],
            ["arg 2","bind 0","local 0","ret"], ["const 9223372036854775808","bind 0","local 0","ret"],
            ["arg 0","ret"], ["arg 0","bind 0","arg 1","arg 0","ret"],
        ]]
        bad+= [good.replace(b"DURIR 8",b"DURIR 7",1),good.replace(b"a0:i64",b"a0:bool"),good.replace(b"fn f 0",b"fn f 00"),good[:-1],good+b"\n"]
        for ir in bad:self.proof(ir,good,"UNKNOWN")
        rows=[]
        for k in range(s.MAX_LOCALS):rows.extend(["const 0",f"bind {k}"])
        self.proof(leaf(rows+["local 127","ret"]),leaf(rows+["local 127","ret"]))
        self.proof(leaf(rows+["const 0","bind 128","local 128","ret"]),good,"UNKNOWN")
        deep=leaf(["arg 0"]+["neg"]*4089+["bind 0","local 0","ret"])
        self.proof(deep,deep)
        self.proof(leaf(["arg 0"]+["neg"]*4096+["bind 0","local 0","ret"]),good,"UNKNOWN")

    def test_source_replay_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);a,b,sa,sb=(root/n for n in ("a.ir","b.ir","a.dur","b.dur"));a.write_bytes(BEFORE);b.write_bytes(AFTER);sa.write_bytes(b"a");sb.write_bytes(b"b")
            self.assertEqual(s.compare_files(a,b,"f",before_source=sa)["status"],"UNKNOWN")
            compiler=root/"trusted-mock";compiler.write_bytes(b"unused");compiler.chmod(0o700)
            with patch.object(verify_source,"lower_snapshot",side_effect=[BEFORE,AFTER]):
                result=s.compare_files(a,b,"f",compiler,sa,sb);self.assertEqual((result["status"],result["source_replay_match"]),("VERIFIED_EQUIVALENT",True))
            with patch.object(verify_source,"lower_snapshot",side_effect=[AFTER,AFTER]):
                result=s.compare_files(a,b,"f",compiler,sa,sb);self.assertEqual((result["status"],result["source_replay_match"]),("UNKNOWN",False))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"set GENESIS_SENTINEL_DUR for actual compiler/VM")
    def test_actual_compiler_replay_vm_and_ordered_dead_traps(self):
        cli=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        a=FIX/"typed-locals-before.dur";b=FIX/"typed-locals-after.dur";ai=a.with_suffix(".durir");bi=b.with_suffix(".durir")
        self.assertEqual(subprocess.check_output([cli,"typed","ir",a]),BEFORE)
        self.assertEqual(subprocess.check_output([cli,"typed","ir",b]),AFTER)
        r=s.compare_files(ai,bi,"f",cli,a,b);self.assertEqual((r["status"],r["source_replay_match"]),("VERIFIED_EQUIVALENT",True),r)
        cp=subprocess.run([sys.executable,s.__file__,ai,bi,"f","--dur",cli,"--before-source",a,"--after-source",b],capture_output=True,timeout=30)
        self.assertEqual(cp.returncode,0,cp.stderr)
        def outcome(path,x,y):
            r=json.loads(subprocess.run([cli,"typed","run",path,"--function","f","--arg",str(x),"--arg",str(y)],capture_output=True,timeout=10).stdout)
            return (r["outcome"],r.get("value"),(r.get("trap") or {}).get("kind"))
        values=[MIN,MIN+1,-7,-1,0,1,7,MAX];count=0
        for x in values:
            for y in values:
                self.assertEqual(outcome(ai,x,y),outcome(bi,x,y));count+=1
        self.assertEqual(count,64)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);paths=[]
            for n,body in [("before","int a=x/y; int b=x+1; return 0;"),("reorder","int b=x+1; int a=x/y; return 0;"),("delete","int b=x+1; return 0;")]:
                source=root/(n+".dur");source.write_text("int f(int x,int y){"+body+"} int main(){return 0;}");ir=source.with_suffix(".durir");ir.write_bytes(subprocess.check_output([cli,"typed","ir",source]));paths.append(ir)
            self.proof(paths[0].read_bytes(),paths[1].read_bytes(),"UNKNOWN")
            self.proof(paths[0].read_bytes(),paths[2].read_bytes(),"UNKNOWN")
            self.assertEqual(outcome(paths[0],MAX,0)[2],"division_by_zero")
            self.assertEqual(outcome(paths[1],MAX,0)[2],"overflow")
            self.assertEqual(outcome(paths[0],1,0)[0],"trapped")
            self.assertEqual(outcome(paths[2],1,0)[0],"returned")

    @unittest.skipUnless(platform.system()=="Linux" and platform.machine() in ("x86_64","AMD64") and os.environ.get("GENESIS_SENTINEL_DUR") and os.environ.get("GENESIS_SENTINEL_LLC") and os.environ.get("GENESIS_SENTINEL_CC"),"native Linux x86-64 LLVM+CC gate")
    def test_actual_native_llvm_fixtures_match_vm_status_and_output(self):
        cli=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True);llc=Path(os.environ["GENESIS_SENTINEL_LLC"]).resolve(strict=True);cc=Path(os.environ["GENESIS_SENTINEL_CC"]).resolve(strict=True)
        driver=r'''
#include <assert.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
extern int32_t dur8_f(int64_t,int64_t,int64_t*);
int main(void){
 int64_t v[]={INT64_MIN,INT64_MIN+1,-7,-1,0,1,7,INT64_MAX};
 for(unsigned i=0;i<sizeof v/sizeof v[0];++i)for(unsigned j=0;j<sizeof v/sizeof v[0];++j){
    struct {uint64_t before;int64_t out;uint64_t after;} p={42,1234567,99};
    int status=dur8_f(v[i],v[j],&p.out);assert(p.before==42&&p.after==99);
    if(status==0)printf("0 %" PRId64 "\n",p.out);else{assert(status==1&&p.out==1234567);puts("1");}
 }
 return 0;
}
'''
        values=[MIN,MIN+1,-7,-1,0,1,7,MAX];expected=[]
        for x in values:
            for y in values:
                r=json.loads(subprocess.run([cli,"typed","run",FIX/"typed-locals-before.durir","--function","f","--arg",str(x),"--arg",str(y)],capture_output=True,timeout=10).stdout)
                expected.append("0 "+r["value"]["int"] if r["outcome"]=="returned" else "1")
        expected_bytes=("\n".join(expected)+"\n").encode("ascii")
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);c=root/"driver.c";c.write_text(driver)
            for name in ("before","after"):
                source=FIX/(f"typed-locals-{name}.dur");llvm=root/(name+".ll");obj=root/(name+".o");exe=root/name
                llvm.write_bytes(subprocess.check_output([cli,"typed","llvm",source,"--target","x86_64-linux"]))
                subprocess.run([llc,"-filetype=obj","-O2",llvm,"-o",obj],check=True)
                subprocess.run([cc,"-std=c11","-O2","-Wall","-Wextra","-Werror",c,obj,"-o",exe],check=True)
                self.assertEqual(subprocess.check_output([exe],timeout=10),expected_bytes)
        self.assertEqual(len(expected),64)


if __name__=="__main__":
    unittest.main()
