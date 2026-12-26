"""Actual LLVM19 ordered checked add/sub division/remainder, full count guard and output pointer proof."""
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
import sentinel_typed_checked_divarith as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures";SRC=(F/"typed-checked-divarith.dur").read_bytes();IR=(F/"typed-checked-divarith.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-divarith.macho.b64").read_bytes()),s.X64:base64.b64decode((F/"typed-checked-divarith.elf.b64").read_bytes())}
HASH={s.ARM:"a84af0204c816006de5f9d7c825581b8d963c71f360b2d288b2c8c2655cc0f3f",s.X64:"e4ba3f84ffb57ee96940791c465d91b5475a2675d52d70862c18b4f795ed2cc0"}
OPS={a+b:(a,b) for a,b in itertools.product(("add","sub"),("div","rem"))}
OPS.update({b+a:(b,a) for a,b in itertools.product(("add","sub"),("div","rem"))})
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-(1<<63),(1<<63)-1
VALUES=(MIN,-1,0,1,MAX-1,MAX);COUNTS=(MIN,-1,0,1,31,63,64,MAX)
CANARY=0x1122334455667788
def expected(n,a,b,c):
    def op(k,l,r):
        if k in ("div","rem"):
            if r==0:return None,"division_by_zero"
            if l==MIN and r==-1:return None,"overflow"
            q=(abs(l)//abs(r))*(-1 if (l<0)!=(r<0) else 1)
            v=q if k=="div" else l-q*r
        else:v=l+r if k=="add" else l-r
        return (v,None) if MIN<=v<=MAX else (None,"overflow")
    x,trap=op(OPS[n][0],a,b)
    if trap:return 1,CANARY,trap,1
    v,trap=op(OPS[n][1],x,c)
    if trap:return 1,CANARY,trap,2
    return 0,v,None,0

class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r);self.assertNotIn("proof_kind",r)
    def test_exact_pins_cross_target_and_all_selected_bits(self):
        count=0
        for target,obj in OBJECTS.items():
            self.assertEqual(hashlib.sha256(obj).hexdigest(),HASH[target])
            other=OBJECTS[s.X64 if target==s.ARM else s.ARM]
            for n in OPS:
                r=s.check(IR,obj,n,target);size=({"divadd":56,"divsub":56,"remadd":60,"remsub":60,"adddiv":60,"subdiv":60,"addrem":64,"subrem":64}[n] if target==s.ARM else 62)
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,4),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,(480+496)*8)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"add\narg 2\ndiv",b"sub\narg 2\ndiv",1),
                  IR.replace(b"arg 0\narg 1\nadd",b"arg 0\narg 0\nadd",1),
                  IR.replace(b"fn adddiv",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"adddiv",target))
            self.refused(s.shared.check(IR,obj,"adddiv",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"adddiv",target))
            self.refused(s.check(IR,obj+b"\0","adddiv",target));self.refused(s.check(IR,obj,"main",target))
    def test_independent_decoder_rejects_arithmetic_op_flags_pointer_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            for n,ops in OPS.items():
                r=s.check(IR,obj,n,target);off=r["object_offset"]
                first=ops[0] in ("add","sub")
                at=0 if first else (40 if n.startswith("rem") else 36) if target==s.ARM else 45
                m=bytearray(obj)
                if target==s.ARM:m[off+at+3]^=0x40
                else:m[off+at+1]^=0x28
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused);self.assertIn("paths differ",refused["reason"])
                m=bytearray(obj);m[off+(at+4 if target==s.ARM else at+3)]^=1
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused)
                m=bytearray(obj)
                if target==s.ARM:m[off+r["checked_bytes"]-8]^=0x20 # wrong result pointer
                else:m[off+58]^=1 # store via RAX rather than RCX
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),n,target))
    def test_independent_decoder_rejects_division_guard_operand_and_remainder_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            r=s.check(IR,obj,"divadd",target);off=r["object_offset"]
            mutants=((24,0x20),(28,0x20),(34,3),(16,0x20),(20,1)) if target==s.ARM else ((31,1),(35,1),(44,7),(27,1),(41,1))
            for at,mask in mutants:
                m=bytearray(obj);m[off+at]^=mask
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"divadd",target))
            r=s.check(IR,obj,"remadd",target);off=r["object_offset"];m=bytearray(obj)
            if target==s.ARM:m[off+38]^=3 # MSUB wrong divisor
            else:m[off+47]=0xc0 # add quotient RAX not remainder RDX
            with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"remadd",target))
            if target==s.X64:
                r=s.check(IR,obj,"adddiv",target);off=r["object_offset"];m=bytearray(obj);m[off+40]=0xfe
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"adddiv",target))
    def test_first_trap_categories(self):
        self.assertEqual(expected("divadd",MIN,-1,1),(1,CANARY,"overflow",1))
        self.assertEqual(expected("divadd",MAX,0,MAX),(1,CANARY,"division_by_zero",1))
        self.assertEqual(expected("divadd",MAX,1,1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("adddiv",MAX,1,0),(1,CANARY,"overflow",1))
        self.assertEqual(expected("subrem",MIN,0,-1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("remadd",MAX-1,MAX,MAX),(1,CANARY,"overflow",2))
        self.assertEqual(expected("remsub",-7,2,2),(0,-3,None,0))

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64","actual pinned local solver required")
class WidenedBV(unittest.TestCase):
    def test_widened_64bit_arithmetic_division_and_remainder_lemmas(self):
        blob=Path(Z3).read_bytes();self.assertEqual(hashlib.sha256(blob).hexdigest(),pin.Z3_SHA256)
        with tempfile.TemporaryDirectory() as td:
            library=Path(td)/"trusted.so";library.write_bytes(blob);lib=ctypes.CDLL(str(library))
            lib.Z3_get_full_version.restype=ctypes.c_char_p;self.assertEqual(lib.Z3_get_full_version().decode(),pin.Z3_VERSION)
            lib.Z3_mk_config.restype=ctypes.c_void_p
            lib.Z3_mk_context.argtypes=[ctypes.c_void_p];lib.Z3_mk_context.restype=ctypes.c_void_p
            lib.Z3_del_config.argtypes=[ctypes.c_void_p];lib.Z3_del_context.argtypes=[ctypes.c_void_p]
            lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p];lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
            def prove(name,lines):
                cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
                try:r=lib.Z3_eval_smtlib2_string(ctx,"\n".join(lines).encode()).decode().strip()
                finally:lib.Z3_del_context(ctx)
                self.assertEqual(r,"unsat",(name,r))
            base=["(set-logic QF_BV)","(set-option :timeout 5000)","(declare-const a (_ BitVec 64))"]
            for op in ("add","sub"):
                same="=" if op=="add" else "distinct"
                prove(op+"-overflow",base+[
                    "(declare-const b (_ BitVec 64))",
                    "(define-fun sign ((x (_ BitVec 64))) (_ BitVec 1) ((_ extract 63 63) x))",
                    f"(define-fun low () (_ BitVec 64) (bv{op} a b))",
                    f"(define-fun wide () (_ BitVec 65) (bv{op} ((_ sign_extend 1) a) ((_ sign_extend 1) b)))",
                    f"(assert (or (distinct low ((_ extract 63 0) wide)) (distinct (and ({same} (sign a) (sign b)) (distinct (sign a) (sign low))) (distinct wide ((_ sign_extend 1) low)))))","(check-sat)"])
            prove("division-guard-encodings",base+[
                "(declare-const b (_ BitVec 64))",
                "(define-fun bad () Bool (and (= a #x8000000000000000) (= b #xffffffffffffffff)))",
                "(define-fun x86bad () Bool (= (bvor (bvxor a #x8000000000000000) (bvnot b)) (_ bv0 64)))",
                "(define-fun armbad () Bool (ite (= a #x8000000000000000) (= (bvadd b (_ bv1 64)) (_ bv0 64)) false))",
                "(assert (or (distinct bad x86bad) (distinct bad armbad)))","(check-sat)"])
            prove("cqo-signed-dividend",base+[
                "(assert (distinct (concat (bvashr a (_ bv63 64)) a) ((_ sign_extend 64) a)))","(check-sat)"])
            # Abstract absolute quotient bounds follow from Euclidean magnitude
            # division by nonzero |b|: q<=|a|; if |b|==1 equality; if |b|>1
            # and |a|>0 strict inequality. ISA truncation semantics are a premise.
            prove("signed-quotient-representability",base+[
                "(declare-const b (_ BitVec 64))","(declare-const q (_ BitVec 65))",
                "(define-fun amag () (_ BitVec 65) (ite (bvslt a (_ bv0 64)) (bvneg ((_ sign_extend 1) a)) ((_ sign_extend 1) a)))",
                "(define-fun bmag () (_ BitVec 65) (ite (bvslt b (_ bv0 64)) (bvneg ((_ sign_extend 1) b)) ((_ sign_extend 1) b)))",
                "(assert (distinct b (_ bv0 64)))","(assert (bvule q amag))",
                "(assert (=> (= bmag (_ bv1 65)) (= q amag)))",
                "(assert (=> (and (bvugt bmag (_ bv1 65)) (bvugt amag (_ bv0 65))) (bvult q amag)))",
                "(define-fun neg () Bool (xor (bvslt a (_ bv0 64)) (bvslt b (_ bv0 64))))",
                "(define-fun bad () Bool (ite neg (bvugt q (_ bv9223372036854775808 65)) (bvugt q (_ bv9223372036854775807 65))))",
                "(assert (distinct bad (and (= a #x8000000000000000) (= b #xffffffffffffffff))))","(check-sat)"])

            prove("msub-signed-remainder",base+[
                "(declare-const pmag (_ BitVec 65))",
                "(define-fun amag () (_ BitVec 65) (ite (bvslt a (_ bv0 64)) (bvneg ((_ sign_extend 1) a)) ((_ sign_extend 1) a)))",
                "(assert (bvule pmag amag))",
                "(define-fun product () (_ BitVec 65) (ite (bvslt a (_ bv0 64)) (bvneg pmag) pmag))",
                "(define-fun remainder () (_ BitVec 65) (bvsub ((_ sign_extend 1) a) product))",
                "(define-fun low () (_ BitVec 64) (bvsub a ((_ extract 63 0) product)))",
                "(define-fun remmag () (_ BitVec 65) (ite (bvslt remainder (_ bv0 65)) (bvneg remainder) remainder))",
                "(assert (or (distinct product ((_ sign_extend 1) ((_ extract 63 0) product))) (distinct remainder ((_ sign_extend 1) low)) (distinct remmag (bvsub amag pmag)) (and (distinct remainder (_ bv0 65)) (distinct (bvslt remainder (_ bv0 65)) (bvslt a (_ bv0 64))))))","(check-sat)"])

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-divarith")
                    self.assertFalse(r["certified"]);self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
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
            cases=[(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in itertools.product(VALUES,repeat=3)]
            cases += [(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in itertools.product((-7,7),(-2,2),(-2,2))]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b} {c}\n" for i,n,a,b,c in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),1792);counts={n:set() for n in OPS}
            for row,(_,n,a,b,c) in zip(rows,cases):
                status,v,trap,step=expected(n,a,b,c);counts[n].add((trap,step));self.assertEqual(tuple(map(int,row.split())),(status,v))
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b),"--arg",str(c)]))
                if status:self.assertEqual((vm["outcome"],vm["trap"]["kind"],vm["trap"]["pc"]),("trapped",trap,2 if step==1 else 4))
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(v)}))
            self.assertEqual({n:len(v) for n,v in counts.items()},{n:4 for n in OPS})
if __name__=="__main__":unittest.main()
