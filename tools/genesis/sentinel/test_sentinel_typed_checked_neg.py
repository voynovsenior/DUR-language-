"""Actual LLVM19 checked negation and conditional abs, decoded paths + widened BV."""
import base64
import ctypes
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sentinel_typed_checked_neg as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-checked-neg.dur").read_bytes()
IR=(F/"typed-checked-neg.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-neg.macho.b64").read_bytes()),s.X64:base64.b64decode((F/"typed-checked-neg.elf.b64").read_bytes())}
HASH={s.ARM:"294d3d3c9cbbc62f02493f8e321b979eba3a4fce0e181107d553a30f5e10ba41",
      s.X64:"8b3fd5a77b223866c812683b7a29ba8201f0fb434321bae58c366aba7556104f"}
OPS={"abschecked":"abs","negadd":"negadd","negsub":"negsub","subneg":"subneg"}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-(1<<63),(1<<63)-1
VALUES=(MIN,MIN+1,-2,-1,0,1,2,MAX-1,MAX)
CANARY=0x1122334455667788
def expected(n,a,b):
    if n=="abschecked":
        if a==MIN:return 1,CANARY,1
        return 0,abs(a),0
    x=b if n=="subneg" else a
    if x==MIN:return 1,CANARY,1
    v=a+x if n=="subneg" else -x+b if n=="negadd" else -x-b
    if not MIN<=v<=MAX:return 1,CANARY,2
    return 0,v,0

class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r);self.assertNotIn("proof_kind",r)
    def test_exact_pins_cross_target_and_all_selected_bits(self):
        count=0
        for target,obj in OBJECTS.items():
            self.assertEqual(hashlib.sha256(obj).hexdigest(),HASH[target])
            other=OBJECTS[s.X64 if target==s.ARM else s.ARM]
            for n in OPS:
                r=s.check(IR,obj,n,target);size=(32 if n=="abschecked" else 36) if target==s.ARM else 22
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,3),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,(32+36*3+22*4)*8)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"const 0\nlt",b"const 0\nle",1),IR.replace(b"brfalse 7",b"brfalse 6",1),
                  IR.replace(b"arg 0\nneg\narg 1\nadd",b"arg 0\nneg\narg 1\nsub",1),
                  IR.replace(b"fn negadd",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:self.refused(s.check(ir,obj,"negadd",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"abschecked",target))
            self.refused(s.check(IR,obj+b"\0","abschecked",target));self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
    def test_independent_decoder_rejects_valid_opcode_mutants(self):
        for target,obj in OBJECTS.items():
            # Change overflow branch polarity despite mocked byte-template layer.
            for n in OPS:
                r=s.check(IR,obj,n,target);offset=r["object_offset"];m=bytearray(obj)
                branch=(8 if n=="abschecked" else 4) if target==s.ARM else (8 if n=="abschecked" else 3)
                m[offset+branch]^=1
                verifier=s.arm if target==s.ARM else s.elf
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused);self.assertIn("paths differ",refused["reason"])
            r=s.check(IR,obj,"abschecked",target);m=bytearray(obj);off=r["object_offset"]
            if target==s.ARM:m[off+2]^=8 # wrong bit index
            else:m[off+3]^=1 # JNS -> JS
            with patch.object(s.arm if target==s.ARM else s.elf,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"abschecked",target))
            r=s.check(IR,obj,"negadd",target);m=bytearray(obj);off=r["object_offset"]
            if target==s.ARM:m[off+2]^=1 # NEGS X8,X1 instead of X0
            else:m[off+2]^=1 # NEG RSI instead of RDI
            with patch.object(s.arm if target==s.ARM else s.elf,"verify",return_value=r["checked_bytes"]):
                refused=s.check(IR,bytes(m),"negadd",target);self.refused(refused);self.assertIn("paths differ",refused["reason"])

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64","actual pinned local solver required")
class WidenedBV(unittest.TestCase):
    def test_signed_negative_and_widened_65_bit_overflow_flags(self):
        blob=Path(Z3).read_bytes();self.assertEqual(hashlib.sha256(blob).hexdigest(),pin.Z3_SHA256)
        with tempfile.TemporaryDirectory() as td:
            library=Path(td)/"trusted.so";library.write_bytes(blob);lib=ctypes.CDLL(str(library))
            lib.Z3_get_full_version.restype=ctypes.c_char_p;self.assertEqual(lib.Z3_get_full_version().decode(),pin.Z3_VERSION)
            lib.Z3_mk_config.restype=ctypes.c_void_p
            lib.Z3_mk_context.argtypes=[ctypes.c_void_p];lib.Z3_mk_context.restype=ctypes.c_void_p
            lib.Z3_del_config.argtypes=[ctypes.c_void_p];lib.Z3_del_context.argtypes=[ctypes.c_void_p]
            lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p];lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
            for kind in OPS.values():
                x="b" if kind=="subneg" else "a"
                lines=["(set-logic QF_BV)","(set-option :timeout 5000)","(declare-const a (_ BitVec 64))","(declare-const b (_ BitVec 64))",
                       "(define-fun sign ((x (_ BitVec 64))) (_ BitVec 1) ((_ extract 63 63) x))",
                       f"(define-fun low () (_ BitVec 64) (bvneg {x}))",
                       f"(define-fun wide () (_ BitVec 65) (bvneg ((_ sign_extend 1) {x})))",
                       f"(define-fun ref1 () Bool (distinct wide ((_ sign_extend 1) low)))",
                       f"(define-fun flag1 () Bool (= {x} (_ bv9223372036854775808 64)))",
                       f"(define-fun armflag1 () Bool (and (= (sign {x}) #b1) (= (sign low) #b1)))"]
                if kind=="abs":
                    lines += ["(assert (or (distinct (= (sign a) #b1) (bvslt a (_ bv0 64))) (distinct flag1 ref1) (distinct armflag1 ref1) (distinct low ((_ extract 63 0) wide))))","(check-sat)"]
                else:
                    l,r=("a","low") if kind=="subneg" else ("low","b")
                    op="add" if kind=="negadd" else "sub";signop="=" if op=="add" else "distinct"
                    lines += [f"(define-fun out () (_ BitVec 64) (bv{op} {l} {r}))",
                              f"(define-fun wide2 () (_ BitVec 65) (bv{op} ((_ sign_extend 1) {l}) ((_ sign_extend 1) {r})))",
                              "(define-fun ref2 () Bool (distinct wide2 ((_ sign_extend 1) out)))",
                              f"(define-fun flag2 () Bool (and ({signop} (sign {l}) (sign {r})) (distinct (sign {l}) (sign out))))",
                              "(assert (or (distinct flag1 ref1) (distinct armflag1 ref1) (distinct low ((_ extract 63 0) wide)) (distinct (and (not flag1) flag2) (and (not ref1) ref2)) (and (not flag1) (not flag2) (distinct out ((_ extract 63 0) wide2)))))","(check-sat)"]
                cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
                try:r=lib.Z3_eval_smtlib2_string(ctx,"\n".join(lines).encode()).decode().strip()
                finally:lib.Z3_del_context(ctx)
                self.assertEqual(r,"unsat",(kind,r))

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-neg")
                    self.assertFalse(r["certified"]);self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
    @unittest.skipUnless(CC and platform.system()=="Linux" and platform.machine()=="x86_64","actual native Linux x64")
    def test_native_x64_vm_and_independent_oracle(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);obj=p/"a.o";obj.write_bytes(OBJECTS[s.X64]);ir=p/"a.durir";ir.write_bytes(IR);driver=p/"driver.c";exe=p/"driver"
            driver.write_text("#include <stdint.h>\n#include <stdio.h>\n#include <inttypes.h>\nextern int dur8_abschecked(int64_t,int64_t*);\n"+
                "\n".join(f"extern int dur8_{n}(int64_t,int64_t,int64_t*);" for n in OPS if n!="abschecked")+
                f"\nint main(void){{int i;int64_t a,b,o;while(scanf(\"%d %\" SCNd64 \" %\" SCNd64,&i,&a,&b)==3){{o=INT64_C({CANARY});int status;switch(i){{"+
                "".join(f"case {i}:status=dur8_{n}(a,{'b,' if n!='abschecked' else ''}&o);break;" for i,n in enumerate(OPS))+
                "default:return 1;}printf(\"%d %\" PRId64 \"\\n\",status,o);}return 0;}")
            subprocess.run([CC,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            cases=[(i,n,a,b) for i,n in enumerate(OPS) for a,b in (itertools.product(VALUES,(0,)) if n=="abschecked" else itertools.product(VALUES,VALUES))]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b}\n" for i,n,a,b in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),252);counts=[0,0,0]
            for row,(_,n,a,b) in zip(rows,cases):
                status,v,step=expected(n,a,b);counts[step]+=1;self.assertEqual(tuple(map(int,row.split())),(status,v))
                cmd=[VM,"typed","run",ir,"--function",n,"--arg",str(a)]
                if n!="abschecked":cmd+=["--arg",str(b)]
                vm=json.loads(subprocess.check_output(cmd))
                if status:self.assertEqual((vm["outcome"],vm["trap"]["kind"]),("trapped","overflow"))
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(v)}))
            self.assertTrue(all(counts),counts)
if __name__=="__main__":unittest.main()
