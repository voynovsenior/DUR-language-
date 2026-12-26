"""Checked DUR arithmetic: exact range guard for signed left shift."""
import ctypes
import hashlib
import json
import subprocess
import os
from pathlib import Path
import platform
import tempfile
import unittest
import verify_typed_i64_smt as pin

Z3 = os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64",
                     "pinned local solver required")
class ShiftRangeGuard(unittest.TestCase):
    def test_range_guard_equivalent_to_widening_and_roundtrip(self):
        blob = Path(Z3).read_bytes()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), pin.Z3_SHA256)
        with tempfile.TemporaryDirectory() as td:
            local_lib = Path(td)/"trusted.so"
            local_lib.write_bytes(blob)
            lib = ctypes.CDLL(str(local_lib))
            lib.Z3_get_full_version.restype = ctypes.c_char_p
            self.assertEqual(lib.Z3_get_full_version().decode(), pin.Z3_VERSION)
            lib.Z3_mk_config.restype = ctypes.c_void_p
            lib.Z3_mk_context.argtypes = [ctypes.c_void_p]
            lib.Z3_mk_context.restype = ctypes.c_void_p
            lib.Z3_del_config.argtypes = [ctypes.c_void_p]
            lib.Z3_del_context.argtypes = [ctypes.c_void_p]
            lib.Z3_eval_smtlib2_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            lib.Z3_eval_smtlib2_string.restype = ctypes.c_char_p
            for k in range(64):
                d = 1 << k
                query = f"""(set-logic QF_BV)
(set-option :timeout 10000)
(declare-const a (_ BitVec 64))
(define-fun minimum () (_ BitVec 64) #x8000000000000000)
(define-fun maximum () (_ BitVec 64) #x7fffffffffffffff)
(define-fun bound_low () (_ BitVec 64) (bvashr minimum (_ bv{k} 64)))
(define-fun bound_high () (_ BitVec 64) (bvashr maximum (_ bv{k} 64)))
(define-fun allowed () Bool (and (bvsge a bound_low) (bvsle a bound_high)))
(define-fun low () (_ BitVec 64) (bvshl a (_ bv{k} 64)))
(define-fun exact () (_ BitVec 128) (bvmul ((_ sign_extend 64) a) (_ bv{d} 128)))
(define-fun fit () Bool (= exact ((_ sign_extend 64) low)))
(define-fun roundtrip () Bool (= a (bvashr low (_ bv{k} 64))))
(assert (or (distinct allowed fit)
            (distinct allowed roundtrip)
            (distinct low ((_ extract 63 0) exact))))
(check-sat)"""
                config = lib.Z3_mk_config()
                ctx = lib.Z3_mk_context(config)
                lib.Z3_del_config(config)
                try:
                    actual = lib.Z3_eval_smtlib2_string(ctx, query.encode()).decode().strip()
                finally:
                    lib.Z3_del_context(ctx)
                self.assertEqual(actual, "unsat", (k, actual))
                print(f"shift={k} range_guard_relation=UNSAT", flush=True)

@unittest.skipUnless(os.getenv("GENESIS_SENTINEL_DUR") and
                     os.getenv("GENESIS_SENTINEL_LLC") and
                     os.getenv("GENESIS_SENTINEL_CC") and
                     platform.system() == "Linux" and platform.machine() == "x86_64",
                     "actual local compiler, LLVM and native x64 required")
class NativeShiftRange(unittest.TestCase):
    def test_native_and_vm_at_exact_shift_boundaries(self):
        import test_sentinel_typed_checked_divshift as fixture
        vm, llc, cc = (os.environ["GENESIS_SENTINEL_"+n] for n in ("DUR","LLC","CC"))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            src, ir, ll, obj, driver, exe = (p/n for n in
                ("p.dur", "p.durir","p.ll","p.o","driver.c","driver"))
            src.write_bytes(fixture.SRC)
            ir.write_bytes(subprocess.check_output([vm,"typed","ir",src]))
            self.assertEqual(ir.read_bytes(),fixture.IR)
            ll.write_bytes(subprocess.check_output([vm,"typed","llvm",src,"--target",fixture.s.X64]))
            subprocess.run([llc,"-O2","-filetype=obj",ll,"-o",obj],check=True)
            self.assertEqual(obj.read_bytes(),fixture.OBJECTS[fixture.s.X64])
            driver.write_text(r"""#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>
extern int dur8_divshl(int64_t,int64_t,int64_t,int64_t*);
extern int dur8_shldiv(int64_t,int64_t,int64_t,int64_t*);
int main(void){
 int i; int64_t a,k,o; int s;
 while(scanf("%d %" SCNd64 " %" SCNd64,&i,&a,&k)==3){
  o=INT64_C(12345);
  if(i==0)s=dur8_divshl(a,1,k,&o);
  else if(i==1)s=dur8_shldiv(a,k,1,&o);
  else return 1;
  printf("%d %" PRId64 "\n",s,o);
 }return 0;
}
""")
            subprocess.run([cc,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            minimum,maximum=-(1<<63),(1<<63)-1
            cases=[]
            for k in range(64):
                lo,hi=minimum>>k, maximum>>k
                values=sorted({v for v in (minimum,maximum,-1,0,1,lo-1,lo,lo+1,hi-1,hi,hi+1)
                               if minimum<=v<=maximum})
                cases.extend((i,a,k) for i in range(2) for a in values)
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {k}\n" for i,a,k in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows), len(cases))
            for row,(i,a,k) in zip(rows,cases):
                v=a*(1<<k)
                trap=not minimum<=v<=maximum
                self.assertEqual(tuple(map(int,row.split())), (1,12345) if trap else (0,v))
                name,args=("divshl",(a,1,k)) if i==0 else ("shldiv",(a,k,1))
                result=json.loads(subprocess.check_output([vm,"typed","run",ir,"--function",name,
                    "--arg",str(args[0]),"--arg",str(args[1]),"--arg",str(args[2])]))
                if trap:
                    self.assertEqual((result["outcome"],result["trap"]["kind"]),("trapped","overflow"))
                else:
                    self.assertEqual((result["outcome"],result["value"]),("returned",{"int":str(v)}))
            print(f"native_and_vm_boundary_observations={len(cases)}",flush=True)

if __name__ == "__main__":
    unittest.main()
