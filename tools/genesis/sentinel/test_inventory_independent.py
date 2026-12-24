"""Independent real-object inventory acceptance and fail-closed controls."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import sentinel
import verify_inventory as inv

FIX=Path(__file__).parent/'fixtures'
SHIFTS='shifts'
SHIFT_HASH='31b5f413bec4533ccef98c259f57a3f38fcc2f9a6b7f664441e28cb7520ecb13'
EXPECTED={'left_shift':'VERIFIED_LEAF','main':'UNVERIFIED','right_shift':'VERIFIED_LEAF'}
LLVM_DIR=os.environ.get('GENESIS_SENTINEL_LLVM_BIN')


def digest(data):return hashlib.sha256(data).hexdigest()


class IndependentInventorySyntax(unittest.TestCase):
    def test_inventory_names_reject_noncanonical_inputs(self):
        ir=(FIX/'shifts.durir').read_bytes()
        source=(FIX/'shifts.dur').read_bytes()
        self.assertEqual(inv.names(ir,len(source)),['left_shift','main','right_shift'])
        variants=(
            ir.replace(b'DURIR 7',b'DURIR 6'),
            ir.replace(b'DURIR 7',b'DURIR 8'),
            ir.replace(b'arg 0',b'arg 2',1),
            ir.replace(b'shl\n',b'unknown_instruction\n',1),
            ir.replace(b'fn right_shift',b'fn left_shift',1),
            ir.replace(b'fn main',b'fn absent',1),
            ir.replace(b'const 0\nend',b'end',1),
            ir.replace(b'const 0\nend',b'const 0\nbrfalse 0\nret\nend',1),
            ir.replace(b'const 0\nend',b'call 127\nend',1),
            ir.rstrip(b'\n'),
        )
        for bad in variants:
            self.assertNotEqual(bad,ir)
            with self.subTest(wire=bad[:100]),self.assertRaises(ValueError):
                inv.names(bad,len(source))
        with self.assertRaises(ValueError):inv.names(ir,1)


@unittest.skipUnless(os.environ.get('GENESIS_SENTINEL_DUR'),'set exact trusted dur-genesis executable')
class IndependentInventory(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='sentinel inventory independent ')
        self.addCleanup(self.temp.cleanup)
        self.wd=Path(self.temp.name)
        self.compiler=Path(os.environ['GENESIS_SENTINEL_DUR']).resolve(strict=True)
        self.source=self.wd/'fixture.dur';self.ir=self.wd/'fixture.durir';self.obj=self.wd/'fixture.o'
        self.load(SHIFTS)

    def load(self,name):
        self.source.write_bytes((FIX/(name+'.dur')).read_bytes())
        self.ir.write_bytes((FIX/(name+'.durir')).read_bytes())
        self.obj.write_bytes(base64.b64decode((FIX/(name+'.macho.b64')).read_bytes()))

    def report(self):
        before=[p.read_bytes() for p in (self.source,self.ir,self.obj,self.compiler)]
        r=inv.verify_inventory(self.compiler,self.source,self.ir,self.obj)
        self.assertEqual([p.read_bytes() for p in (self.source,self.ir,self.obj,self.compiler)],before)
        self.assertEqual(r['profile'],'dur3-leaf-inventory-v1')
        for field,data in zip(('source_sha256','ir_sha256','object_sha256','compiler_sha256'),before):
            self.assertEqual(r[field],digest(data),r)
        return r

    def assert_inventory(self,r,expected,status):
        self.assertEqual(r['status'],status,r)
        self.assertIs(r['source_ir_match'],True)
        self.assertEqual(r['reproduced_ir_sha256'],r['ir_sha256'])
        self.assertEqual([f['symbol'] for f in r['functions']],['_dur3_'+n for n in sorted(expected)])
        found={f['symbol'][6:]:f for f in r['functions']}
        self.assertEqual({name:f['status'] for name,f in found.items()},expected)
        verified=sum(state=='VERIFIED_LEAF' for state in expected.values())
        self.assertEqual(r['counts'],{'total':len(expected),'verified':verified,'unverified':len(expected)-verified})
        for name,f in found.items():
            for field in ('source_sha256','ir_sha256','object_sha256'):
                self.assertEqual(f[field],r[field],f)
            self.assertIn('profile',f)
            self.assertIn('scope',f)
            if expected[name]=='VERIFIED_LEAF':
                self.assertGreater(f['checked_bytes'],0)
                self.assertIn('proof_kind',f)
            else:
                self.assertNotIn('checked_bytes',f)
                self.assertNotIn('proof_kind',f)
        self.assertNotIn('whole_program_verified',r)
        self.assertNotIn('machine_certified',r)
        return found

    def test_exact_pinned_mixed_ir7(self):
        self.assertEqual(digest(self.obj.read_bytes()),SHIFT_HASH)
        r=self.report()
        found=self.assert_inventory(r,EXPECTED,'PARTIALLY_VERIFIED')
        for name,kind,size in [('left_shift','checked-shl',44),('right_shift','checked-shr',36)]:
            f=found[name]
            self.assertEqual((f['profile'],f['proof_kind'],f['checked_bytes']),
                             (sentinel.PROFILE_IR7,kind,size))
        self.assertIn('selected IR7 function is not direct shift',found['main']['reason'])

    def test_object_mutation_is_local_not_aggregate_success(self):
        original=self.obj.read_bytes()
        offsets={name:sentinel.function_bytes(original,name)[1] for name in ('left_shift','right_shift')}
        for selected in [('left_shift',),('right_shift',),('left_shift','right_shift')]:
            changed=bytearray(original)
            for name in selected:changed[offsets[name]]^=1
            self.obj.write_bytes(changed)
            want=dict(EXPECTED)
            for name in selected:want[name]='UNVERIFIED'
            with self.subTest(selected=selected):
                r=self.report()
                self.assertNotEqual(r['object_sha256'],SHIFT_HASH)
                self.assert_inventory(r,want,'UNVERIFIED' if len(selected)==2 else 'PARTIALLY_VERIFIED')

    def test_source_and_ir_mismatch_never_publish_positive_leaves(self):
        source=self.source.read_bytes()
        wire=self.ir.read_bytes()
        cases=[(source.replace(b'value << count',b'count << value'),wire),
               (source,wire.replace(b'shr\n',b'shl\n',1))]
        for altered_source,altered_wire in cases:
            self.source.write_bytes(altered_source);self.ir.write_bytes(altered_wire)
            r=self.report()
            self.assertEqual(r['status'],'SOURCE_IR_MISMATCH',r)
            self.assertIs(r['source_ir_match'],False)
            self.assertNotEqual(r['reproduced_ir_sha256'],r['ir_sha256'])
            self.assertEqual(r['counts']['verified'],0)
            self.assertEqual(r['functions'],[])

    def test_non_object_and_truncated_object_produce_no_proofs(self):
        original=self.obj.read_bytes()
        wrong=bytearray(original);wrong[4:8]=(0x01000007).to_bytes(4,'little')
        expected={name:'UNVERIFIED' for name in EXPECTED}
        for data in (b'',original[:32],original[:-1],bytes(wrong)):
            self.obj.write_bytes(data)
            with self.subTest(length=len(data),hash=digest(data)):
                self.assert_inventory(self.report(),expected,'UNVERIFIED')

    def test_full_leaf_coverage_remains_leaf_inventory_only(self):
        self.load('all-leaves')
        report=self.report()
        expected={name:'VERIFIED_LEAF' for name in ('add','identity','main','negate','product','sub')}
        self.assert_inventory(report,expected,'ALL_LEAVES_VERIFIED')
        self.assertIn('scope',report)
        # Exact byte-level proof does not claim linked program safety or
        # validation from unrelated VM tests.
        scope=report['scope'].lower()
        self.assertTrue('full program' in scope or 'whole-program' in scope or 'whole program' in scope,scope)
        self.assertNotIn('test_results',report)

    def test_missing_source_and_invalid_source_fail_closed(self):
        self.source.write_bytes(b'int main( {')
        result=inv.verify_inventory(self.compiler,self.source,self.ir,self.obj)
        self.assertEqual(result['status'],'UNVERIFIED',result)
        self.assertEqual(result['counts']['verified'],0)
        self.assertEqual(result['functions'],[])
        self.source.unlink()
        result=inv.verify_inventory(self.compiler,self.source,self.ir,self.obj)
        self.assertEqual(result['status'],'UNVERIFIED',result)
        self.assertEqual(result['counts']['verified'],0)
        self.assertEqual(result['functions'],[])

    def test_cli_partial_and_mismatch_are_distinct_nonzero(self):
        script=Path(inv.__file__).resolve()
        args=[sys.executable,str(script),'--dur',str(self.compiler),str(self.source),str(self.ir),str(self.obj)]
        p=subprocess.run(args,capture_output=True,timeout=30)
        self.assertEqual(p.returncode,2,p.stderr)
        self.assertEqual(json.loads(p.stdout)['status'],'PARTIALLY_VERIFIED')
        self.source.write_bytes(self.source.read_bytes().replace(b'value << count',b'count << value'))
        p=subprocess.run(args,capture_output=True,timeout=30)
        self.assertEqual(p.returncode,3,p.stderr)
        self.assertEqual(json.loads(p.stdout)['status'],'SOURCE_IR_MISMATCH')
        self.load('all-leaves')
        p=subprocess.run(args,capture_output=True,timeout=30)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)['status'],'ALL_LEAVES_VERIFIED')

    @unittest.skipUnless(LLVM_DIR,'set GENESIS_SENTINEL_LLVM_BIN to generate actual unsupported Mach-O')
    def test_actual_nested_branch_object_remains_unproven(self):
        # This source executes and compiler emits a valid real Mach-O object;
        # neither fact establishes a machine proof for its IR4 terminal tree.
        self.source.write_bytes(b'int main(){if(true&&false){return 9;}else{return 42;}}\n')
        p=subprocess.run([self.compiler,'ir',self.source],capture_output=True,check=True,timeout=30)
        self.ir.write_bytes(p.stdout)
        self.assertTrue(p.stdout.startswith(b'DURIR 4 '))
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'llvm'))
        try:
            from build_object import build
            self.obj.unlink()
            build(self.compiler,self.ir,'arm64-macos',self.obj,Path(LLVM_DIR))
        finally:
            sys.path.pop(0)
        vm=subprocess.run([self.compiler,'run',self.ir],capture_output=True,check=True,timeout=30)
        self.assertEqual(json.loads(vm.stdout)['value'],'42')
        self.assert_inventory(self.report(),{'main':'UNVERIFIED'},'UNVERIFIED')


if __name__=='__main__':unittest.main()
