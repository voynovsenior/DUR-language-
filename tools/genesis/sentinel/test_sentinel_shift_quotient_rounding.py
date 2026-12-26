"""Checked DUR arithmetic: rounding relation between signed shift and division."""
import ctypes
import hashlib
import os
from pathlib import Path
import platform
import tempfile
import unittest
import verify_typed_i64_smt as pin

Z3 = os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")

@unittest.skipUnless(Z3 and platform.system()=="Linux" and platform.machine()=="x86_64",
                     "pinned local solver required")
class ShiftQuotientRounding(unittest.TestCase):
    def test_floor_shift_to_truncating_quotient_and_remainder(self):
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
(define-fun aw () (_ BitVec 65) ((_ sign_extend 1) a))
(define-fun divisor () (_ BitVec 65) (_ bv{d} 65))
(define-fun floor () (_ BitVec 65) ((_ sign_extend 1) (bvashr a (_ bv{k} 64))))
(define-fun residual () (_ BitVec 65) ((_ zero_extend 1) (bvand a (_ bv{d-1} 64))))
(define-fun fraction () Bool (distinct residual (_ bv0 65)))
(define-fun adjust () Bool (and (bvslt a (_ bv0 64)) fraction))
(define-fun trunc () (_ BitVec 65) (ite adjust (bvadd floor (_ bv1 65)) floor))
(define-fun rem () (_ BitVec 65) (ite adjust (bvsub residual divisor) residual))
(assert (or (distinct trunc (bvsdiv aw divisor))
            (distinct rem (bvsrem aw divisor))
            (distinct aw (bvadd (bvmul floor divisor) residual))
            (bvuge residual divisor)))
(check-sat)"""
                config = lib.Z3_mk_config()
                ctx = lib.Z3_mk_context(config)
                lib.Z3_del_config(config)
                try:
                    actual = lib.Z3_eval_smtlib2_string(ctx, query.encode()).decode().strip()
                finally:
                    lib.Z3_del_context(ctx)
                self.assertEqual(actual, "unsat", (k, actual))
                print(f"shift={k} rounding_relation=UNSAT", flush=True)

if __name__ == "__main__":
    unittest.main()
