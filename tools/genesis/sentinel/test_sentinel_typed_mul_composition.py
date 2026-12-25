"""Actual LLVM19 ordered checked multiply paths, widened BV, native VM."""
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

import sentinel_typed_mul_composition as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-mul-composition.dur").read_bytes()
IR=(F/"typed-mul-composition.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-mul-composition.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-mul-composition.elf.b64").read_bytes())}
HASH={s.ARM:"66cf9509a57e74e7d0fafa255cbb79c500aea7a12eab22b53749ae3cd263e251",
      s.X64:"04879e70467042a4c3bdc9064e6dd28d99475e0b51f249e1d8e385a61ddedba7"}
OPS={"addmul":(operator.add,operator.mul),"muladd":(operator.mul,operator.add),
     "mulmul":(operator.mul,operator.mul),"mulsub":(operator.mul,operator.sub),
     "submul":(operator.sub,operator.mul)}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-2**63,2**63-1
VALUES=(MIN,-3037000500,-3037000499,-2,-1,0,1,2,3037000499,3037000500,MAX)
CANARY=0x1122334455667788
def expected(n,a,b,c):
    p,q=OPS[n];first=p(a,b)
    if not MIN<=first<=MAX:return 1,CANARY,1
    second=q(first,c)
    if not MIN<=second<=MAX:return 1,CANARY,2
    return 0,second,0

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
                r=s.check(IR,obj,n,target);size=(52 if n=="mulmul" else 44) if target==s.ARM else (24 if n=="mulmul" else 23)
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,3),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,2752)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"add\narg 2\nmul",b"add\narg 2\nadd",1),
                  IR.replace(b"add\narg 2\nmul",b"sub\narg 2\nmul",1),
                  IR.replace(b"add\narg 2\nmul",b"add\narg 1\nmul",1),
                  IR.replace(b"arg 0\narg 1",b"arg 1\narg 0",1),
                  IR.replace(b"i64 a:i64 b:i64 c:i64",b"i64 a:i64 b:i64 a:i64",1),
                  IR.replace(b"i64 a:i64 b:i64 c:i64",b"i64 a:i64 b:i64 c:bool",1),
                  IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"addmul",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"addmul",target))
            self.refused(s.check(IR,obj+b"\0","addmul",target));self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            m=bytearray(obj);m[s.check(IR,obj,"mulsub",target)["object_offset"]]^=1
            self.assertEqual(s.check(IR,bytes(m),"muladd",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"mulsub",target))
    def test_independent_path_rejects_wrong_polarity_and_high_product_even_if_byte_check_faulty(self):
        for target,obj in OBJECTS.items():
            r=s.check(IR,obj,"muladd",target);off=r["object_offset"]
            # NE->EQ / JO->JNO on first multiply, VS/VC or JO/JNO on
            # second arithmetic. Same size and valid branch targets.
            for branch in ((12,20) if target==s.ARM else (4,9)):
                m=bytearray(obj);m[off+branch]^=1
                verifier=s.arm if target==s.ARM else s.elf
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    result=s.check(IR,bytes(m),"muladd",target)
                    self.refused(result);self.assertIn("paths differ",result["reason"])
            if target==s.ARM:
                # SMULH X9,X0,X1 -> SMULH X9,X0,X2 (another otherwise
                # valid register). Matching low/high product guard fails.
                m=bytearray(obj);m[off+4+2]^=3
                with patch.object(s.arm,"verify",return_value=r["checked_bytes"]):
                    result=s.check(IR,bytes(m),"muladd",target)
                    self.refused(result);self.assertIn("same low product",result["reason"])
    def test_first_and_second_trap_independent_mathematics(self):
        self.assertEqual(expected("mulmul",MIN,-1,0),(1,CANARY,1))
        self.assertEqual(expected("mulsub",MAX,2,MAX),(1,CANARY,1))
        self.assertEqual(expected("muladd",MAX,1,1),(1,CANARY,2))
        self.assertEqual(expected("mulmul",MAX,1,2),(1,CANARY,2))
        self.assertEqual(expected("addmul",MAX,1,0),(1,CANARY,1))
        for n in OPS:
            counts=[0,0,0]
            for a,b,c in itertools.product(VALUES,repeat=3):
                counts[expected(n,a,b,c)[2]]+=1
            self.assertTrue(all(x>0 for x in counts),counts)

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64","actual pinned local solver required")
class WidenedBV(unittest.TestCase):
    def test_all_ordered_paths_flags_vs_widened_abstract_products(self):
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
            for p,q in (("add","mul"),("mul","add"),("mul","mul"),("mul","sub"),("sub","mul")):
                # ADD/SUB sign-based OF versus 65-bit widened signed
                # arithmetic; abstract arbitrary 128-bit product, upper 64
                # versus low sign replication equals sign-extension test.
                # Overapproximate each mathematical product independently
                # rather than time out bit-blasting a 128-bit multiplier.
                # ISA signed-product semantics and same-operand decoding
                # are separate, explicit premises of this lemma.
                lines=["(set-logic QF_BV)","(set-option :timeout 5000)"]
                lines += [f"(declare-const {x} (_ BitVec 64))" for x in ("a","b","c")]
                lines += ["(define-fun sign ((x (_ BitVec 64))) (_ BitVec 1) ((_ extract 63 63) x))"]
                for step,op,l,r in ((1,p,"a","b"),(2,q,"w1","c")):
                    if op=="mul":
                        lines += [f"(declare-const wide{step} (_ BitVec 128))",
                                  f"(define-fun w{step} () (_ BitVec 64) ((_ extract 63 0) wide{step}))",
                                  f"(define-fun high{step} () (_ BitVec 64) ((_ extract 127 64) wide{step}))",
                                  f"(define-fun ref{step} () Bool (distinct wide{step} ((_ sign_extend 64) w{step})))",
                                  f"(define-fun of{step} () Bool (distinct high{step} (bvashr w{step} (_ bv63 64))))"]
                    else:
                        lines += [f"(define-fun w{step} () (_ BitVec 64) (bv{op} {l} {r}))",
                            f"(define-fun wide{step} () (_ BitVec 65) (bv{op} ((_ sign_extend 1) {l}) ((_ sign_extend 1) {r})))",
                            f"(define-fun ref{step} () Bool (distinct wide{step} ((_ sign_extend 1) w{step})))",
                            f"(define-fun of{step} () Bool (and ({'=' if op=='add' else 'distinct'} (sign {l}) (sign {r})) (distinct (sign {l}) (sign w{step}))))"]
                # Three ordered cases (first trap; second trap; success):
                # compare modeled flag guard with widened reference guard.
                lines += ["(assert (or (distinct of1 ref1) (distinct (and (not of1) of2) (and (not ref1) ref2)) (distinct (and (not of1) (not of2)) (and (not ref1) (not ref2)))))","(check-sat)"]
                cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
                try:r=lib.Z3_eval_smtlib2_string(ctx,("\n".join(lines)+"\n").encode()).decode().strip()
                finally:lib.Z3_del_context(ctx)
                self.assertEqual(r,"unsat",(p,q,r))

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-mul-composition")
                    self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
                    self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
    @unittest.skipUnless(CC and platform.system()=="Linux" and platform.machine()=="x86_64","actual native Linux x64")
    def test_native_x64_vm_and_independent_oracle(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);obj=p/"a.o";obj.write_bytes(OBJECTS[s.X64]);ir=p/"a.durir";ir.write_bytes(IR);driver=p/"driver.c";exe=p/"driver"
            driver.write_text("#include <stdint.h>\n#include <stdio.h>\n#include <inttypes.h>\n"+
                "\n".join(f"extern int dur8_{n}(int64_t,int64_t,int64_t,int64_t*);" for n in OPS)+
                f"\nint main(void){{int i;int64_t a,b,c,o;while(scanf(\"%d %\" SCNd64 \" %\" SCNd64 \" %\" SCNd64,&i,&a,&b,&c)==4){{o=INT64_C({CANARY});int status;switch(i){{"+
                "".join(f"case {i}:status=dur8_{n}(a,b,c,&o);break;" for i,n in enumerate(OPS))+
                "default:return 1;}printf(\"%d %\" PRId64 \"\\n\",status,o);}return 0;}")
            subprocess.run([CC,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            vectors=[(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in itertools.product(VALUES,repeat=3)]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b} {c}\n" for i,n,a,b,c in vectors).encode()).decode().splitlines()
            self.assertEqual(len(rows),6655)
            counts=[0,0,0]
            for row,(_,n,a,b,c) in zip(rows,vectors):
                status,value,step=expected(n,a,b,c);counts[step]+=1
                self.assertEqual(row,f"{status} {value}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b),"--arg",str(c)]))
                if status:
                    self.assertEqual(vm["outcome"],"trapped");self.assertEqual(vm["trap"]["kind"],"overflow")
                    self.assertEqual(vm["trap"]["pc"],2 if step==1 else 4)
                    self.assertEqual(vm["trap"]["function"],n)
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(value)}))
            self.assertEqual(counts,[3824,1518,1313])

if __name__=="__main__":unittest.main()
