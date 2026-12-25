"""Actual LLVM19 selected conditional checked arithmetic and speculative subtraction proof."""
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
import sentinel_typed_checked_cond as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures";SRC=(F/"typed-checked-cond.dur").read_bytes();IR=(F/"typed-checked-cond.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-cond.macho.b64").read_bytes()),s.X64:base64.b64decode((F/"typed-checked-cond.elf.b64").read_bytes())}
HASH={s.ARM:"626b22455b897428f623d6e8715601b6a988b0f9fb8f8e9a2d8506a44a600ef0",s.X64:"26f44bfa827ff957d17574200ba573210df56d4a391414328fc15f69cf9e536f"}
OPS=("lessmix","signmix","signmixrev")
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-(1<<63),(1<<63)-1
VALUES=(MIN,MIN+1,-2,-1,0,1,2,MAX-1,MAX)
CANARY=0x1122334455667788
def expected(n,a,b):
    cond=a<b if n=="lessmix" else a<0
    add=not cond if n=="signmixrev" else cond
    v=a+b if add else a-b
    return (0,v,cond) if MIN<=v<=MAX else (1,CANARY,cond)

class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r);self.assertNotIn("proof_kind",r)
    def test_exact_pins_cross_target_and_all_selected_bits(self):
        count=0
        for target,obj in OBJECTS.items():
            self.assertEqual(hashlib.sha256(obj).hexdigest(),HASH[target])
            other=OBJECTS[s.X64 if target==s.ARM else s.ARM]
            for n in OPS:
                r=s.check(IR,obj,n,target);size=48 if target==s.ARM else 33 if n=="lessmix" else 27
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,4),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,(48*3+33+27*2)*8)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"arg 1\nlt",b"arg 1\nle",1),IR.replace(b"brfalse 8",b"brfalse 6",1),
                  IR.replace(b"arg 1\nadd\nret\narg 0\narg 1\nsub",b"arg 1\nsub\nret\narg 0\narg 1\nadd",1),
                  IR.replace(b"fn lessmix",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:self.refused(s.check(ir,obj,"lessmix",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"lessmix",target))
            self.refused(s.check(IR,obj+b"\0","lessmix",target));self.refused(s.check(IR,obj,"main",target))
    def test_independent_decoder_rejects_order_flag_branch_and_cycles(self):
        for target,obj in OBJECTS.items():
            for n in OPS:
                r=s.check(IR,obj,n,target);off=r["object_offset"];verifier=s.arm if target==s.ARM else s.elf
                # Valid signed branch polarity mutation despite mocked successful byte template.
                m=bytearray(obj)
                if target==s.ARM:m[off+(4 if n=="lessmix" else 3)]^=1
                else:m[off+(6 if n=="lessmix" else 3)]^=1
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused);self.assertIn("paths differ",refused["reason"])
                m=bytearray(obj);m[off+(12 if n=="lessmix" else 8) if target==s.ARM else off+(11 if n=="lessmix" else 8)]^=1
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused);self.assertIn("paths differ",refused["reason"])
            r=s.check(IR,obj,"signmix",target);off=r["object_offset"];m=bytearray(obj)
            if target==s.ARM:m[off+8:off+12]=(0x54000007).to_bytes(4,"little") # B.VC self
            else:m[off+20]=0xfe # JO self
            with patch.object(s.arm if target==s.ARM else s.elf,"verify",return_value=r["checked_bytes"]):
                refused=s.check(IR,bytes(m),"signmix",target);self.refused(refused);self.assertIn("cyclic",refused["reason"])
            r=s.check(IR,obj,"lessmix",target);off=r["object_offset"];m=bytearray(obj)
            if target==s.ARM:m[off+3]^=0x40 # SUBS becomes ADDS; signed comparator flag invalid
            else:m[off+4]=0x01 # speculative subtraction replaced by add
            with patch.object(s.arm if target==s.ARM else s.elf,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"lessmix",target))
    def test_unselected_speculative_overflow_independent_mathematics(self):
        self.assertEqual(expected("lessmix",MIN,1),(0,MIN+1,True))
        self.assertEqual(expected("lessmix",MAX,-1),(1,CANARY,False))
        self.assertEqual(expected("lessmix",MIN,-1),(1,CANARY,True))
        self.assertEqual(expected("signmix",MIN,1),(0,MIN+1,True))

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64","actual pinned local solver required")
class WidenedBV(unittest.TestCase):
    def test_signed_comparison_and_selected_overflow_against_widened_reference(self):
        blob=Path(Z3).read_bytes();self.assertEqual(hashlib.sha256(blob).hexdigest(),pin.Z3_SHA256)
        with tempfile.TemporaryDirectory() as td:
            library=Path(td)/"trusted.so";library.write_bytes(blob);lib=ctypes.CDLL(str(library))
            lib.Z3_get_full_version.restype=ctypes.c_char_p;self.assertEqual(lib.Z3_get_full_version().decode(),pin.Z3_VERSION)
            lib.Z3_mk_config.restype=ctypes.c_void_p
            lib.Z3_mk_context.argtypes=[ctypes.c_void_p];lib.Z3_mk_context.restype=ctypes.c_void_p
            lib.Z3_del_config.argtypes=[ctypes.c_void_p];lib.Z3_del_context.argtypes=[ctypes.c_void_p]
            lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p];lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
            common=["(set-logic QF_BV)","(set-option :timeout 10000)","(declare-const a (_ BitVec 64))","(declare-const b (_ BitVec 64))",
                    "(define-fun sign ((x (_ BitVec 64))) (_ BitVec 1) ((_ extract 63 63) x))"]
            for op in ("add","sub"):
                signop="=" if op=="add" else "distinct"
                common += [f"(define-fun {op} () (_ BitVec 64) (bv{op} a b))",
                           f"(define-fun wide{op} () (_ BitVec 65) (bv{op} ((_ sign_extend 1) a) ((_ sign_extend 1) b)))",
                           f"(define-fun refov{op} () Bool (distinct wide{op} ((_ sign_extend 1) {op})))",
                           f"(define-fun ov{op} () Bool (and ({signop} (sign a) (sign b)) (distinct (sign a) (sign {op}))))"]
            # Split the arithmetic/flag lemmas and abstract select theorem.
            # A monolithic disjunction of both arithmetic paths was UNKNOWN
            # within the initial solver bound; never count it as a proof.
            checks={"add-v":"(distinct ovadd refovadd)","sub-v":"(distinct ovsub refovsub)",
                    "add-low":"(distinct add ((_ extract 63 0) wideadd))",
                    "sub-low":"(distinct sub ((_ extract 63 0) widesub))",
                    "sign-bit":"(distinct (= (sign a) #b1) (bvslt a (_ bv0 64)))",
                    "signed-order-flags":"(distinct (xor (= (sign sub) #b1) ovsub) (= ((_ extract 64 64) widesub) #b1))",
                    "wide-order":"(distinct (= ((_ extract 64 64) widesub) #b1) (bvslt a b))"}
            def solve(name,lines):
                cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
                try:r=lib.Z3_eval_smtlib2_string(ctx,"\n".join(lines).encode()).decode().strip()
                finally:lib.Z3_del_context(ctx)
                self.assertEqual(r,"unsat",(name,r))
            for name,bad in checks.items():solve(name,common+[f"(assert {bad})","(check-sat)"])
            # Given arithmetic and predicate equivalence for all input values,
            # selected-arm outcome only observes selected overflow and value.
            # Abstract independent flags permit unselected overflow either way.
            for reverse in (False,True):
                yes,no=("sub","add") if reverse else ("add","sub")
                lines=["(set-logic QF_BV)","(declare-const cond Bool)","(declare-const refcond Bool)",
                       "(declare-const ovadd Bool)","(declare-const ovsub Bool)","(declare-const refovadd Bool)","(declare-const refovsub Bool)",
                       "(declare-const add (_ BitVec 64))","(declare-const sub (_ BitVec 64))","(declare-const refadd (_ BitVec 64))","(declare-const refsub (_ BitVec 64))",
                       "(assert (and (= cond refcond) (= ovadd refovadd) (= ovsub refovsub) (= add refadd) (= sub refsub)))",
                       f"(assert (or (distinct (ite cond ov{yes} ov{no}) (ite refcond refov{yes} refov{no})) (and (not (ite cond ov{yes} ov{no})) (distinct (ite cond {yes} {no}) (ite refcond ref{yes} ref{no})))))","(check-sat)"]
                solve("select-reversed" if reverse else "select",lines)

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-cond")
                    self.assertFalse(r["certified"]);self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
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
            cases=[(i,n,a,b) for i,n in enumerate(OPS) for a,b in itertools.product(VALUES,VALUES)]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b}\n" for i,n,a,b in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),243);counts={n:set() for n in OPS}
            for row,(_,n,a,b) in zip(rows,cases):
                status,v,cond=expected(n,a,b);counts[n].add((status,cond));self.assertEqual(tuple(map(int,row.split())),(status,v))
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b)]))
                if status:self.assertEqual((vm["outcome"],vm["trap"]["kind"]),("trapped","overflow"))
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(v)}))
            self.assertTrue(all(len(v)==4 for v in counts.values()),counts)
if __name__=="__main__":unittest.main()
