"""Actual LLVM19 ordered checked shift/multiply, full count guard and output pointer proof."""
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
import sentinel_typed_checked_mulshift as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures";SRC=(F/"typed-checked-mulshift.dur").read_bytes();IR=(F/"typed-checked-mulshift.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-mulshift.macho.b64").read_bytes()),s.X64:base64.b64decode((F/"typed-checked-mulshift.elf.b64").read_bytes())}
HASH={s.ARM:"582a87d034b646f9e205dd7f4f43ab3301b7fb29a675dbe1cd78b4bf4253073c",s.X64:"a8cb6c8636fb1096b09735f90e393b1663306dbb0a3919d058b20ccc4c4fd12d"}
OPS={"mulshl":("mul","shl"),"mulshr":("mul","shr"),"shlmul":("shl","mul"),"shrmul":("shr","mul")}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-(1<<63),(1<<63)-1
VALUES=(MIN,-1,0,1,MAX-1,MAX);COUNTS=(MIN,-1,0,1,31,63,64,MAX)
CANARY=0x1122334455667788
def expected(n,a,b,c):
    def op(k,l,r):
        if k in ("shl","shr") and not 0<=r<=63:return None,"invalid_shift"
        v=l*r if k=="mul" else l*(1<<r) if k=="shl" else l>>r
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
                r=s.check(IR,obj,n,target);size=(60 if "shl" in n else 48) if target==s.ARM else {"mulshl":46,"mulshr":32,"shlmul":47,"shrmul":32}[n]
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,4 if "shl" in n else 3),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,(60*2+48*2+46+32+47+32)*8)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"mul\narg 2\nshl",b"mul\narg 2\nshr",1),IR.replace(b"arg 0\narg 1\nmul",b"arg 0\narg 0\nmul",1),
                  IR.replace(b"fn mulshl",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"mulshl",target))
            self.refused(s.check(IR.replace(b"\nmul\n",b"\nadd\n"),obj,"mulshl",target))
            self.refused(s.shared.check(IR,obj,"mulshl",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"mulshl",target))
            self.refused(s.check(IR,obj+b"\0","mulshl",target));self.refused(s.check(IR,obj,"main",target))
    def test_independent_decoder_rejects_count_reverse_pointer_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            r=s.check(IR,obj,"mulshl",target);off=r["object_offset"]
            for at in (20 if target==s.ARM else 10,36 if target==s.ARM else 32):
                m=bytearray(obj);m[off+at]^=1
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),"mulshl",target);self.refused(refused)
            m=bytearray(obj)
            if target==s.ARM:m[off+52]^=0x20 # STR [X2] not [X3]
            else:m[off+17]=0xd6 # MOV RDX,RSI instead of RCX,RSI
            with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"mulshl",target))
    def test_independent_decoder_rejects_high_product_and_signed_overflow_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            for n in ("mulshl","shlmul"):
                r=s.check(IR,obj,n,target);m=bytearray(obj);off=r["object_offset"]
                if target==s.ARM:
                    at=4 if n=="mulshl" else 28
                    w=int.from_bytes(m[off+at:off+at+4],"little")
                    # Change high-half source only: still SMULH, no matching low product.
                    m[off+at:off+at+4]=(w^0x30000).to_bytes(4,"little")
                else:
                    at=3 if n=="mulshl" else 32
                    m[off+at]=0xfa if n=="mulshl" else 0xf6
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),n,target))
                m=bytearray(obj)
                at=(12 if n=="mulshl" else 36) if target==s.ARM else (4 if n=="mulshl" else 33)
                m[off+at]^=1
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused);self.assertIn("paths differ",refused["reason"])
            if target==s.ARM:
                r=s.check(IR,obj,"mulshl",target);off=r["object_offset"];m=bytearray(obj);m[off+9]^=4
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"mulshl",target))
    def test_first_trap_categories_and_unmasked_counts(self):
        self.assertEqual(expected("mulshl",MAX,2,-1),(1,CANARY,"overflow",1))
        self.assertEqual(expected("mulshl",MAX,1,1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("shlmul",MAX,-1,0),(1,CANARY,"invalid_shift",1))
        self.assertEqual(expected("shlmul",MAX,1,0),(1,CANARY,"overflow",1))
        self.assertEqual(expected("mulshr",0,0,64),(1,CANARY,"invalid_shift",2))
        self.assertEqual(expected("shrmul",MIN,0,-1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("shlmul",-1,63,0),(0,0,None,0))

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
            # ISA signed full product semantics plus exact same operands are
            # explicit premises. No nonlinear multiplier bit-blast claim.
            # Prove projection and representability for every possible 128-bit product.
            prove("abstract-signed-product-overflow",base+[
                "(declare-const product (_ BitVec 128))",
                "(define-fun low () (_ BitVec 64) ((_ extract 63 0) product))",
                "(define-fun high () (_ BitVec 64) ((_ extract 127 64) product))",
                "(assert (or (distinct product (concat high low)) (distinct (distinct high (bvashr low (_ bv63 64))) (distinct product ((_ sign_extend 64) low)))))","(check-sat)"])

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-mulshift")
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
            cases=[(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in (itertools.product(VALUES,VALUES,COUNTS) if n.startswith("mul") else itertools.product(VALUES,COUNTS,VALUES))]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b} {c}\n" for i,n,a,b,c in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),1152);counts={n:set() for n in OPS}
            for row,(_,n,a,b,c) in zip(rows,cases):
                status,v,trap,step=expected(n,a,b,c);counts[n].add((trap,step));self.assertEqual(tuple(map(int,row.split())),(status,v))
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b),"--arg",str(c)]))
                if status:self.assertEqual((vm["outcome"],vm["trap"]["kind"],vm["trap"]["pc"]),("trapped",trap,2 if step==1 else 4))
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(v)}))
            self.assertEqual({n:len(v) for n,v in counts.items()},{"mulshl":4,"mulshr":3,"shlmul":4,"shrmul":3})
if __name__=="__main__":unittest.main()
