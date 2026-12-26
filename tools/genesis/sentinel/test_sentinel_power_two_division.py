"""Scoped mathematical cross-check of signed division by fixed powers of two.

Only arithmetic semantics of our Phase79 objects, not a new machine profile.
"""
import ctypes
import hashlib
import os
import json
import subprocess
import tempfile
from pathlib import Path
import platform
import unittest
import verify_typed_i64_smt as pin

Z3 = os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
MIN = -(1 << 63)

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64",
                     "pinned local solver required")
class PowerOfTwo(unittest.TestCase):
    def test_signed_quotient_and_remainder_of_fixed_power_two(self):
        blob = Path(Z3).read_bytes()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), pin.Z3_SHA256)
        lib = ctypes.CDLL(Z3)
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
            for negative in (False, True):
                if k == 63 and not negative:
                    continue
                divisor = (-1 if negative else 1) * (1 << k)
                with self.subTest(divisor=divisor):
                    b = divisor % (1 << 64)
                    guard = "(not (= a #x8000000000000000))" if divisor == -1 else "true"
                    query = f"""(set-logic QF_BV)
(set-option :timeout 10000)
(declare-const a (_ BitVec 64))
(define-fun b () (_ BitVec 64) (_ bv{b} 64))
(define-fun aw () (_ BitVec 65) ((_ sign_extend 1) a))
(define-fun neg () Bool (bvslt a (_ bv0 64)))
(define-fun mag () (_ BitVec 65) (ite neg (bvneg aw) aw))
(define-fun qmag () (_ BitVec 65) (bvlshr mag (_ bv{k} 65)))
(define-fun rmag () (_ BitVec 65) (bvand mag (_ bv{(1 << k)-1} 65)))
(define-fun qw () (_ BitVec 65) (ite (xor neg {'true' if negative else 'false'}) (bvneg qmag) qmag))
(define-fun rw () (_ BitVec 65) (ite neg (bvneg rmag) rmag))
(assert {guard})
(assert (or (distinct qw ((_ sign_extend 1) (bvsdiv a b)))
            (distinct rw ((_ sign_extend 1) (bvsrem a b)))
            (distinct aw (bvadd (bvmul qw ((_ sign_extend 1) b)) rw))))
(check-sat)"""
                    config = lib.Z3_mk_config()
                    ctx = lib.Z3_mk_context(config)
                    lib.Z3_del_config(config)
                    try:
                        actual = lib.Z3_eval_smtlib2_string(ctx, query.encode()).decode().strip()
                    finally:
                        lib.Z3_del_context(ctx)
                    self.assertEqual(actual, "unsat", (divisor, actual))
                    print(f"divisor={divisor} relation=UNSAT", flush=True)

@unittest.skipUnless(os.getenv("GENESIS_SENTINEL_DUR") and
                     os.getenv("GENESIS_SENTINEL_LLC") and
                     os.getenv("GENESIS_SENTINEL_CC") and
                     platform.system() == "Linux" and platform.machine() == "x86_64",
                     "actual local compiler, LLVM and native x64 required")
class NativePowerOfTwo(unittest.TestCase):
    def test_native_and_vm_against_magnitude_oracle(self):
        import test_sentinel_typed_checked_divarith as fixture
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
extern int dur8_divadd(int64_t,int64_t,int64_t,int64_t*);
extern int dur8_remadd(int64_t,int64_t,int64_t,int64_t*);
extern int dur8_adddiv(int64_t,int64_t,int64_t,int64_t*);
extern int dur8_addrem(int64_t,int64_t,int64_t,int64_t*);
int main(void){
 int i; int64_t a,b,o; int s;
 while(scanf("%d %" SCNd64 " %" SCNd64,&i,&a,&b)==3){
  o=INT64_C(12345);
  switch(i){
   case 0:s=dur8_divadd(a,b,0,&o);break;
   case 1:s=dur8_remadd(a,b,0,&o);break;
   case 2:s=dur8_adddiv(a,0,b,&o);break;
   case 3:s=dur8_addrem(a,0,b,&o);break;
   default:return 1;
  }
  printf("%d %" PRId64 "\n",s,o);
 }return 0;
}
""")
            subprocess.run([cc,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            names=("divadd","remadd","adddiv","addrem")
            values=(MIN,MIN+1,-9,-1,0,1,9,(1<<63)-1)
            divisors=tuple(v for k in range(64) for v in (-(1<<k),1<<k) if v<(1<<63))
            cases=[(i,a,b) for i in range(4) for a in values for b in divisors]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b}\n" for i,a,b in cases).encode()).decode().splitlines()
            self.assertEqual(len(rows), len(cases))
            for row,(i,a,b) in zip(rows,cases):
                n=names[i]
                trap=(a==MIN and b==-1)
                k=abs(b).bit_length()-1
                q=abs(a)>>k
                q=-q if (a<0)!=(b<0) else q
                r=abs(a)&(abs(b)-1)
                r=-r if a<0 else r
                value=r if "rem" in n else q
                self.assertEqual(tuple(map(int,row.split())), (1,12345) if trap else (0,value))
                args=(a,b,0) if i<2 else (a,0,b)
                result=json.loads(subprocess.check_output([vm,"typed","run",ir,"--function",n,
                    "--arg",str(args[0]),"--arg",str(args[1]),"--arg",str(args[2])]))
                if trap:
                    self.assertEqual((result["outcome"],result["trap"]["kind"]),("trapped","overflow"))
                else:
                    self.assertEqual((result["outcome"],result["value"]),("returned",{"int":str(value)}))
            print(f"native_and_vm_observations={len(cases)}",flush=True)

if __name__ == "__main__":
    unittest.main()
