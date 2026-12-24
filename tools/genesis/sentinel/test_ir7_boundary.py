"""IR7 shift execution and source replay do not imply machine certification."""
import base64
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import sentinel
import verify_module
import verify_source

FIX=Path(__file__).parent/'fixtures'
SOURCE=b'int main(){return 21 << 1;}\n'

class IR7Boundary(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('GENESIS_SENTINEL_DUR'),'set exact Genesis CLI for source replay')
    def test_ir7_source_match_does_not_certify_legacy_object(self):
        compiler=Path(os.environ['GENESIS_SENTINEL_DUR']).resolve(strict=True)
        with tempfile.TemporaryDirectory() as name:
            wd=Path(name);src=wd/'sample.dur';ir=wd/'sample.durir';obj=wd/'legacy.o'
            src.write_bytes(SOURCE)
            wire=subprocess.check_output([compiler,'ir',src])
            self.assertTrue(wire.startswith(b'DURIR 7 i64-checked\n'))
            ir.write_bytes(wire)
            data=base64.b64decode((FIX/'profile.macho.b64').read_bytes());obj.write_bytes(data)
            old=sentinel.check((FIX/'profile.durir').read_bytes(),data,'main')
            self.assertEqual(old['status'],'VERIFIED_LEAF',old)
            result=verify_source.replay(compiler,src,ir,obj,'main')
            self.assertEqual((result['source_ir_match'],result['status']),(True,'UNVERIFIED'),result)
            self.assertNotIn('proof_kind',result);self.assertNotIn('checked_bytes',result)
            aggregate=verify_module.verify_module(compiler,src,ir,obj)
            self.assertEqual((aggregate['source_ir_match'],aggregate['status'],aggregate['functions']),(True,'UNVERIFIED',[]),aggregate)
            self.assertEqual(aggregate['counts']['verified'],0)

if __name__=='__main__':unittest.main()
