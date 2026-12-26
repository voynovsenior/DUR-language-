"""Actual LLVM19 checked affine paths, modular scale and widened BV, native VM."""
import base64
import ctypes
import hashlib
import itertools
import json
import operator
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sentinel_typed_checked_affine as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-checked-affine.dur").read_bytes()
IR=(F/"typed-checked-affine.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-affine.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-checked-affine.elf.b64").read_bytes())}
HASH={s.ARM:"6f8d1738f4902cdfa5aa92d483b5558a0d9d568727dbf230327fe0878aac45bf",
      s.X64:"47c959c1bfcbaa66c00d6f6e671b2fdbfe612565fd19a05d7f100ef064b3ad44"}
OPS={"scale"+str(k)+n:(k,op) for k in (2,3,7,10) for n,op in (("add",operator.add),("sub",operator.sub))}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-2**63,2**63-1
VALUES=(MIN,MIN+1,-2,-1,0,1,2,MAX-1,MAX)
CANARY=0x1122334455667788
def expected(n,a,b):
    k,q=OPS[n];first=a*k
    if not MIN<=first<=MAX:return 1,CANARY,1
    second=q(first,b)
    if not MIN<=second<=MAX:return 1,CANARY,2
    return 0,second,0

def vectors():
    for i,(n,(k,_)) in enumerate(OPS.items()):
        lo=-((-MIN)//k); hi=MAX//k # ceil(MIN/k), floor(MAX/k)
        av=(MIN,MIN+1,lo-1,lo,lo+1,-1,0,1,hi-1,hi,hi+1,MAX-1,MAX)
        for a,b in itertools.product(av,VALUES):yield i,n,a,b

class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r)
        self.assertNotIn("proof_kind",r)
        self.assertNotIn("checked_bytes",r)
    def test_exact_pins_cross_target_and_all_selected_bits(self):
        count=0
        for target,obj in OBJECTS.items():
            self.assertEqual(hashlib.sha256(obj).hexdigest(),HASH[target])
            other=OBJECTS[s.X64 if target==s.ARM else s.ARM]
            for n in OPS:
                r=s.check(IR,obj,n,target);k=OPS[n][0];size=({2:36,3:48,7:52,10:52}[k] if target==s.ARM else (22 if k==2 else 23))
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,3),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,4464)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"const 3\nmul",b"const 4\nmul",1),
                  IR.replace(b"const 3\nmul",b"const 7\nmul",1),
                  IR.replace(b"const 3\nmul",b"const 3\nadd",1),
                  IR.replace(b"const 3\nmul\narg 1\nadd",b"const 3\nmul\narg 1\nsub",1),
                  IR.replace(b"const 3\nmul\narg 1",b"const 3\nmul\narg 0",1),
                  IR.replace(b"fn scale3add",b"fn scale3wrong",1),
                  IR.replace(b"fn main",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"scale3add",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"scale3add",target))
            self.refused(s.check(IR,obj+b"\0","scale3add",target));self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            m=bytearray(obj);m[s.check(IR,obj,"scale3sub",target)["object_offset"]]^=1
            self.assertEqual(s.check(IR,bytes(m),"scale3add",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"scale3sub",target))
    def test_independent_affine_and_path_reject_mutants_even_if_byte_check_faulty(self):
        for target,obj in OBJECTS.items():
            r=s.check(IR,obj,"scale3add",target);off=r["object_offset"]
            for branch in ((16,24) if target==s.ARM else (4,9)):
                m=bytearray(obj);m[off+branch]^=1
                verifier=s.arm if target==s.ARM else s.elf
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    result=s.check(IR,bytes(m),"scale3add",target)
                    self.refused(result);self.assertIn("paths differ",result["reason"])
            m=bytearray(obj)
            if target==s.ARM:
                # ADD X8,X0,X0,LSL #1 -> LSL #2: low becomes 5a,
                # while signed high still corresponds to 3a.
                m[off+8+1]^=0x0c
                with patch.object(s.arm,"verify",return_value=r["checked_bytes"]):
                    result=s.check(IR,bytes(m),"scale3add",target)
                    self.refused(result);self.assertIn("low coefficient differs",result["reason"])
            else:
                m[off+3]^=4 # 3 -> 7 valid IMUL scale, wrong source.
                with patch.object(s.elf,"verify",return_value=r["checked_bytes"]):
                    result=s.check(IR,bytes(m),"scale3add",target)
                    self.refused(result);self.assertIn("paths differ",result["reason"])
    def test_first_and_second_trap_independent_mathematics(self):
        self.assertEqual(expected("scale2sub",MAX,MAX),(1,CANARY,1))
        self.assertEqual(expected("scale3add",MIN,MAX),(1,CANARY,1))
        self.assertEqual(expected("scale2add",MAX//2,2),(1,CANARY,2))
        self.assertEqual(expected("scale2sub",MIN//2,1),(1,CANARY,2))
        counts=[0,0,0]
        for _,n,a,b in vectors():counts[expected(n,a,b)[2]]+=1
        self.assertTrue(all(x>0 for x in counts),counts)

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64","actual pinned local solver required")
class WidenedBV(unittest.TestCase):
    def test_all_ordered_paths_sign_flags_vs_widened_65_bit(self):
        blob=Path(Z3).read_bytes();self.assertEqual(hashlib.sha256(blob).hexdigest(),pin.Z3_SHA256)
        with tempfile.TemporaryDirectory() as td:
            library=Path(td)/"trusted.so";library.write_bytes(blob);lib=ctypes.CDLL(str(library))
            lib.Z3_get_full_version.restype=ctypes.c_char_p
            self.assertEqual(lib.Z3_get_full_version().decode(),pin.Z3_VERSION)
            lib.Z3_mk_config.restype=ctypes.c_void_p
            lib.Z3_mk_context.argtypes=[ctypes.c_void_p];lib.Z3_mk_context.restype=ctypes.c_void_p
            lib.Z3_del_config.argtypes=[ctypes.c_void_p];lib.Z3_del_context.argtypes=[ctypes.c_void_p]
            lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
            lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
            def prove(name, lines):
                cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
                try:r=lib.Z3_eval_smtlib2_string(ctx,("\n".join(lines)+ "\n").encode()).decode().strip()
                finally:lib.Z3_del_context(ctx)
                self.assertEqual(r,"unsat",(name,r))
                print(f"affine_lemma={name} UNSAT",flush=True)

            # Split the existing theorem along the intermediate-word boundary.
            # First prove equality of the actual and reference low words, then
            # prove equality of their first overflow guards by substitution.
            # The final query uses exactly those universal equalities as
            # premises, retains both second-stage arithmetic definitions, and
            # checks the original disjunction of outcome differences.
            common=["(set-logic QF_BV)","(set-option :timeout 5000)",
                    "(define-fun sign ((x (_ BitVec 64))) (_ BitVec 1) ((_ extract 63 63) x))"]
            for k in (2,3,7,10):
                low={2:"(bvadd a a)",3:"(bvadd a (bvshl a (_ bv1 64)))",
                     7:"(bvsub (bvshl a (_ bv3 64)) a)",
                     10:"(bvshl (bvadd a (bvshl a (_ bv2 64))) (_ bv1 64))"}[k]
                a=common+["(declare-const a (_ BitVec 64))"]
                product=[f"(define-fun product () (_ BitVec 128) (bvmul ((_ sign_extend 64) a) (_ bv{k} 128)))",
                         "(define-fun ref_low () (_ BitVec 64) ((_ extract 63 0) product))"]
                prove(f"{k}-modular",a+[f"(assert (distinct {low} (bvmul a (_ bv{k} 64))))","(check-sat)"])
                prove(f"{k}-widened-low",a+product+[f"(assert (distinct (bvmul a (_ bv{k} 64)) ref_low))","(check-sat)"])
                guard="(distinct (sign a) (sign ref_low))" if k==2 else "(distinct high (bvashr ref_low (_ bv63 64)))"
                prove(f"{k}-first-guard",a+product+[
                    "(define-fun ref1 () Bool (distinct product ((_ sign_extend 64) ref_low)))",
                    "(define-fun high () (_ BitVec 64) ((_ extract 127 64) product))",
                    f"(assert (distinct {guard} ref1))","(check-sat)"])
            for q in ("add","sub"):
                prove(f"{q}-ordered-composition",common+[
                    "(declare-const low (_ BitVec 64))","(declare-const ref_low (_ BitVec 64))",
                    "(declare-const b (_ BitVec 64))","(declare-const flag1 Bool)","(declare-const ref1 Bool)",
                    "(assert (= low ref_low))","(assert (= flag1 ref1))",
                    f"(define-fun out () (_ BitVec 64) (bv{q} low b))",
                    f"(define-fun ref_out () (_ BitVec 64) (bv{q} ref_low b))",
                    f"(define-fun wide2 () (_ BitVec 65) (bv{q} ((_ sign_extend 1) ref_low) ((_ sign_extend 1) b)))",
                    "(define-fun ref2 () Bool (distinct wide2 ((_ sign_extend 1) ref_out)))",
                    f"(define-fun flag2 () Bool (and ({'=' if q=='add' else 'distinct'} (sign low) (sign b)) (distinct (sign low) (sign out))))",
                    "(assert (or (distinct low ref_low) (distinct flag1 ref1) (distinct (and (not flag1) flag2) (and (not ref1) ref2)) (and (not flag1) (not flag2) (distinct out ref_out))))",
                    "(check-sat)"])

@unittest.skipUnless(VM and LLC,"explicit actual compiler and LLVM required")
class Native(unittest.TestCase):
    def test_rebuild_actual_objects_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/"a.dur";src.write_bytes(SRC);ll=p/"a.ll";obj=p/"a.o"
            self.assertEqual(subprocess.check_output([VM,"typed","ir",src]),IR)
            for target,fixture in OBJECTS.items():
                ll.write_bytes(subprocess.check_output([VM,"typed","llvm",src,"--target",target]))
                subprocess.run([LLC,"-O2","-filetype=obj",ll,"-o",obj],check=True)
                self.assertEqual(obj.read_bytes(),fixture)
                for n in OPS:
                    r=report.inspect_report(src,compiler=Path(VM),compiler_sha256=hashlib.sha256(Path(VM).read_bytes()).hexdigest(),
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-affine")
                    self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
                    self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
    @unittest.skipUnless(CC and platform.system()=="Linux" and platform.machine()=="x86_64","actual native Linux x64")
    def test_native_x64_vm_and_independent_oracle(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);obj=p/"a.o";obj.write_bytes(OBJECTS[s.X64]);ir=p/"a.durir";ir.write_bytes(IR);driver=p/"driver.c";exe=p/"driver"
            driver.write_text("#include <stdint.h>\n#include <stdio.h>\n#include <inttypes.h>\n"+
                "\n".join(f"extern int dur8_{n}(int64_t,int64_t,int64_t*);" for n in OPS)+
                f"\nint main(void){{int i;int64_t a,b,o;while(scanf(\"%d %\" SCNd64 \" %\" SCNd64,&i,&a,&b)==3){{o=INT64_C({CANARY});int status;switch(i){{"+
                "".join(f"case {i}:status=dur8_{n}(a,b,&o);break;" for i,n in enumerate(OPS))+
                "default:return 1;}printf(\"%d %\" PRId64 \"\\n\",status,o);}return 0;}")
            subprocess.run([CC,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            cases=list(vectors())
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b}\n" for i,n,a,b in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),936)
            counts=[0,0,0]
            for row,(_,n,a,b) in zip(rows,cases):
                status,value,step=expected(n,a,b);counts[step]+=1
                self.assertEqual(row,f"{status} {value}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b)]))
                if status:
                    self.assertEqual(vm["outcome"],"trapped");self.assertEqual(vm["trap"]["kind"],"overflow")
                    self.assertEqual(vm["trap"]["pc"],2 if step==1 else 4)
                    self.assertEqual(vm["trap"]["function"],n)
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(value)}))
            self.assertEqual(counts,[391,432,113])

if __name__=="__main__":unittest.main()
