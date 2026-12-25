"""Actual LLVM19 ordered checked shift/remainder, full count guard and output pointer proof."""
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
import sentinel_typed_checked_remshift as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures";SRC=(F/"typed-checked-remshift.dur").read_bytes();IR=(F/"typed-checked-remshift.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-remshift.macho.b64").read_bytes()),s.X64:base64.b64decode((F/"typed-checked-remshift.elf.b64").read_bytes())}
HASH={s.ARM:"972c6ee29dab93c1d46caa9d5d7b4963e9384ae04a55758f36d8c6d788746fc9",s.X64:"7102494be33f0b19bbd6c081dd8769ff81cfdfb1b9c4ead6543b468947e4e84a"}
OPS={"remshl":("rem","shl"),"remshr":("rem","shr"),"shlrem":("shl","rem"),"shrrem":("shr","rem")}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-(1<<63),(1<<63)-1
VALUES=(MIN,-1,0,1,MAX-1,MAX);COUNTS=(MIN,-1,0,1,31,63,64,MAX)
CANARY=0x1122334455667788
def expected(n,a,b,c):
    def op(k,l,r):
        if k in ("shl","shr") and not 0<=r<=63:return None,"invalid_shift"
        if k=="rem":
            if r==0:return None,"division_by_zero"
            if l==MIN and r==-1:return None,"overflow"
            q=(abs(l)//abs(r))*(-1 if (l<0)!=(r<0) else 1)
            v=l-q*r
        else:v=l*(1<<r) if k=="shl" else l>>r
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
                r=s.check(IR,obj,n,target);size=({"remshl":76,"remshr":64,"shlrem":88,"shrrem":68} if target==s.ARM else {"remshl":86,"remshr":72,"shlrem":83,"shrrem":71})[n]
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,5 if "shl" in n else 4),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,(76+64+88+68+86+72+83+71)*8)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"rem\narg 2\nshl",b"rem\narg 2\nshr",1),IR.replace(b"arg 0\narg 1\nrem",b"arg 0\narg 0\nrem",1),
                  IR.replace(b"fn remshl",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"remshl",target))
            self.refused(s.check(IR.replace(b"\nrem\n",b"\nadd\n"),obj,"remshl",target))
            self.refused(s.shared.check(IR,obj,"remshl",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"remshl",target))
            self.refused(s.check(IR,obj+b"\0","remshl",target));self.refused(s.check(IR,obj,"main",target))
    def test_independent_decoder_rejects_count_reverse_pointer_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            r=s.check(IR,obj,"remshl",target);off=r["object_offset"]
            for at in (36 if target==s.ARM else 49,60 if target==s.ARM else 72):
                m=bytearray(obj);m[off+at]^=1
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),"remshl",target);self.refused(refused)
            m=bytearray(obj)
            if target==s.ARM:m[off+68]^=0x20 # STR [X2] not [X3]
            else:m[off+82]=0x02 # store [RDX] not [RSI]
            with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"remshl",target))
    def test_independent_decoder_rejects_division_guard_operand_and_cycle_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            r=s.check(IR,obj,"remshl",target);off=r["object_offset"]
            # Zero and overflow guard changes, wrong signed divide operand.
            mutants=((24,0x20),(28,0x20),(42,3),(16,0x20),(20,1)) if target==s.ARM else ((31,1),(35,1),(44,7),(27,1),(41,1))
            for at,mask in mutants:
                m=bytearray(obj);m[off+at]^=mask
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"remshl",target))
            if target==s.X64:
                # A canonical shared earlier trap is admitted, but replacing the
                # later zero-divisor branch with a self-loop is not.
                r=s.check(IR,obj,"shlrem",target);m=bytearray(obj);off=r["object_offset"];m[off+64]=0xfe
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"shlrem",target))
    def test_independent_decoder_rejects_msub_operands_and_quotient_substitution(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            for n in ("remshl","remshr","shlrem","shrrem"):
                r=s.check(IR,obj,n,target);m=bytearray(obj);off=r["object_offset"]
                if target==s.ARM:
                    at={"remshl":44,"remshr":48,"shlrem":76,"shrrem":60}[n]
                    # MSUB with different divisor from the signed quotient.
                    m[off+at+2]^=3
                elif n=="remshl":m[off+53]=0xc0 # Move quotient RAX, not remainder RDX
                elif n=="remshr":m[off+65]=0xf8 # shift wrong RAX rather than RDX
                else:m[off+(79 if n=="shlrem" else 67)]=0x00 # store quotient RAX
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused)

    def test_first_trap_categories_and_unmasked_counts(self):
        self.assertEqual(expected("remshl",MIN,-1,-1),(1,CANARY,"overflow",1))
        self.assertEqual(expected("remshl",MAX,0,64),(1,CANARY,"division_by_zero",1))
        self.assertEqual(expected("remshl",MAX-1,MAX,1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("shlrem",MAX,-1,0),(1,CANARY,"invalid_shift",1))
        self.assertEqual(expected("shlrem",MAX,1,0),(1,CANARY,"overflow",1))
        self.assertEqual(expected("shlrem",-1,63,-1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("shrrem",MIN,0,0),(1,CANARY,"division_by_zero",2))
        self.assertEqual(expected("shrrem",-7,0,2),(0,-1,None,0))

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64","actual pinned local solver required")
class WidenedBV(unittest.TestCase):
    def test_all_64_counts_wide_shift_reverse_and_signed_guards(self):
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
            for n in range(64):
                lines=base+[f"(define-fun low () (_ BitVec 64) (bvshl a (_ bv{n} 64)))",
                            f"(define-fun wide () (_ BitVec 128) (bvshl ((_ sign_extend 64) a) (_ bv{n} 128)))",
                            f"(define-fun roundtrip () (_ BitVec 64) (bvashr low (_ bv{n} 64)))",
                            "(define-fun refov () Bool (distinct wide ((_ sign_extend 64) low)))",
                            f"(define-fun right () (_ BitVec 64) (bvashr a (_ bv{n} 64)))",
                            f"(define-fun wideright () (_ BitVec 128) (bvashr ((_ sign_extend 64) a) (_ bv{n} 128)))",
                            "(assert (or (distinct low ((_ extract 63 0) wide)) (distinct (distinct roundtrip a) refov) (distinct right ((_ extract 63 0) wideright))))","(check-sat)"]
                prove(n,lines)
            prove("count-guard",base+["(declare-const n (_ BitVec 64))",
                  "(define-fun bad () Bool (bvugt n (_ bv63 64)))",
                  "(assert (or (distinct bad (or (bvslt n (_ bv0 64)) (bvsgt n (_ bv63 64)))) (distinct bad (not (bvult n (_ bv64 64)))) (and (not bad) (or (distinct n (bvand n (_ bv63 64))) (distinct n ((_ zero_extend 32) ((_ extract 31 0) n)))))))","(check-sat)"])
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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-remshift")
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
            cases=[(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in (itertools.product(VALUES,VALUES,COUNTS) if n.startswith("rem") else itertools.product(VALUES,COUNTS,VALUES))]
            # All signs and nonintegral magnitudes exercise truncation toward zero.
            cases += [(i,n,a,b,c) for i,n in enumerate(OPS) for a,divisor,count in itertools.product((-7,7),(-2,2),(0,1))
                      for b,c in ((divisor,count) if n.startswith("rem") else (count,divisor),)]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b} {c}\n" for i,n,a,b,c in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),1184);counts={n:set() for n in OPS}
            for row,(_,n,a,b,c) in zip(rows,cases):
                status,v,trap,step=expected(n,a,b,c);counts[n].add((trap,step));self.assertEqual(tuple(map(int,row.split())),(status,v))
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b),"--arg",str(c)]))
                if status:self.assertEqual((vm["outcome"],vm["trap"]["kind"],vm["trap"]["pc"]),("trapped",trap,2 if step==1 else 4))
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(v)}))
            self.assertEqual({n:len(v) for n,v in counts.items()},{"remshl":5,"remshr":4,"shlrem":5,"shrrem":4})
if __name__=="__main__":unittest.main()
