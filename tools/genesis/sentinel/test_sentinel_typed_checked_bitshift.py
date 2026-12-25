"""Actual LLVM19 ordered checked shift/bitwise, full count guard and output pointer proof."""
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
import sentinel_typed_checked_bitshift as s
import sentinel_typed_report as report
import verify_typed_i64_smt as pin

F=Path(__file__).parent/"fixtures";SRC=(F/"typed-checked-bitshift.dur").read_bytes();IR=(F/"typed-checked-bitshift.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-checked-bitshift.macho.b64").read_bytes()),s.X64:base64.b64decode((F/"typed-checked-bitshift.elf.b64").read_bytes())}
HASH={s.ARM:"c871a9f69e08ef020f6e7c631a19ed956525994db18df84cfb7196d627f0a8f6",s.X64:"c7c02f6695edee09ce317c1036f943dff61492ce42efe5e70c017d96ba37ccbb"}
OPS={b+t:("bit"+b,t) for b in ("and","or","xor") for t in ("shl","shr")}
OPS.update({t+b:(t,"bit"+b) for b in ("and","or","xor") for t in ("shl","shr")})
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN,MAX=-(1<<63),(1<<63)-1
VALUES=(MIN,-1,0,1,MAX-1,MAX);COUNTS=(MIN,-1,0,1,31,63,64,MAX)
CANARY=0x1122334455667788
def expected(n,a,b,c):
    def op(k,l,r):
        if k in ("shl","shr") and not 0<=r<=63:return None,"invalid_shift"
        v=l&r if k=="bitand" else l|r if k=="bitor" else l^r if k=="bitxor" else l*(1<<r) if k=="shl" else l>>r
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
                r=s.check(IR,obj,n,target);size=(48 if "shl" in n else 40) if target==s.ARM else (44 if "shl" in n else 29)
                self.assertEqual((r["status"],r["checked_bytes"],r["symbolic_path_count"]),("VERIFIED_LEAF",size,3 if "shl" in n else 2),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,(48*6+40*6+44*6+29*6)*8)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"bitand\narg 2\nshl",b"bitor\narg 2\nshl",1),
                  IR.replace(b"arg 0\narg 1\nbitand",b"arg 0\narg 0\nbitand",1),
                  IR.replace(b"fn andshl",b"fn nope",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"andshl",target))
            self.refused(s.shared.check(IR,obj,"andshl",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"andshl",target))
            self.refused(s.check(IR,obj+b"\0","andshl",target));self.refused(s.check(IR,obj,"main",target))
    def test_independent_decoder_rejects_count_reverse_pointer_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            r=s.check(IR,obj,"andshl",target);off=r["object_offset"]
            for at,mask in [(4,1),(24 if target==s.ARM else 30,1)]:
                m=bytearray(obj);m[off+at]^=mask
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),"andshl",target);self.refused(refused)
            m=bytearray(obj)
            if target==s.ARM:m[off+40]^=0x20 # STR [X2] not [X3]
            else:m[off+8]=0xd0 # MOV RDX,RAX instead of RCX,RAX
            with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"andshl",target))
            # Compare wrong reverse value; legal instruction but false provenance.
            m=bytearray(obj)
            if target==s.ARM:m[off+22]^=1
            else:m[off+29]=0xf6
            with patch.object(verifier,"verify",return_value=r["checked_bytes"]):self.refused(s.check(IR,bytes(m),"andshl",target))
    def test_independent_decoder_rejects_logical_opcode_mutants(self):
        for target,obj in OBJECTS.items():
            verifier=s.arm if target==s.ARM else s.elf
            for n in OPS:
                r=s.check(IR,obj,n,target);m=bytearray(obj);off=r["object_offset"]
                if target==s.ARM:
                    at=8 if not n.startswith("sh") and "shl" in n else 24 if not n.startswith("sh") else 36 if "shl" in n else 28
                    w=int.from_bytes(m[off+at:off+at+4],"little")
                    m[off+at:off+at+4]=((w&0x1fffffff)|(0xa0000000 if "and" in n else 0x80000000)).to_bytes(4,"little")
                else:
                    at=13 if not n.startswith("sh") and "shl" in n else 16 if not n.startswith("sh") else 36 if "shl" in n else 21
                    m[off+at]=0x09 if "and" in n else 0x21
                with patch.object(verifier,"verify",return_value=r["checked_bytes"]):
                    refused=s.check(IR,bytes(m),n,target);self.refused(refused);self.assertIn("paths differ",refused["reason"])
    def test_first_trap_categories_and_unmasked_counts(self):
        self.assertEqual(expected("andshl",MAX,MAX,-1),(1,CANARY,"invalid_shift",2))
        self.assertEqual(expected("orshl",MAX,0,1),(1,CANARY,"overflow",2))
        self.assertEqual(expected("shland",MAX,1,0),(1,CANARY,"overflow",1))
        self.assertEqual(expected("shrxor",MIN,-1,0),(1,CANARY,"invalid_shift",1))
        self.assertEqual(expected("shland",-1,63,MAX),(0,0,None,0))
        self.assertEqual(expected("xorshr",-1,0,63),(0,-1,None,0))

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
            # Independent per-bit Boolean truth relation, all 64 bits, each op.
            for op in ("bvand","bvor","bvxor"):
                bitexpr=[]
                for i in reversed(range(64)):
                    a=f"((_ extract {i} {i}) a)";b=f"((_ extract {i} {i}) b)"
                    cond={"bvand":f"(and (= {a} #b1) (= {b} #b1))",
                          "bvor":f"(or (= {a} #b1) (= {b} #b1))",
                          "bvxor":f"(distinct {a} {b})"}[op]
                    bitexpr.append(f"(ite {cond} #b1 #b0)")
                # Every bit is independent; construct the entire 64-bit reference.
                wide=bitexpr[0]
                for bit in bitexpr[1:]:wide=f"(concat {wide} {bit})"
                prove(op,base+["(declare-const b (_ BitVec 64))",
                      f"(assert (distinct ({op} a b) {wide}))","(check-sat)"])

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-checked-bitshift")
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
            cases=[(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in (itertools.product(VALUES,VALUES,COUNTS) if not n.startswith("sh") else itertools.product(VALUES,COUNTS,VALUES))]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b} {c}\n" for i,n,a,b,c in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows),3456);counts={n:set() for n in OPS}
            for row,(_,n,a,b,c) in zip(rows,cases):
                status,v,trap,step=expected(n,a,b,c);counts[n].add((trap,step));self.assertEqual(tuple(map(int,row.split())),(status,v))
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b),"--arg",str(c)]))
                if status:self.assertEqual((vm["outcome"],vm["trap"]["kind"],vm["trap"]["pc"]),("trapped",trap,2 if step==1 else 4))
                else:self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(v)}))
            self.assertEqual({n:len(v) for n,v in counts.items()},{n:3 if "shl" in n else 2 for n in OPS})
if __name__=="__main__":unittest.main()
