#!/usr/bin/env python3
"""Host-independent architecture, PE admission and mode-gate controls."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import preview_smoke_windows as s


def pe(machine=0x8664, chars=2, magic=0x20b, off=0x80, opt_size=240):
    data=bytearray(off+24+opt_size)
    data[:2]=b'MZ'
    data[60:64]=off.to_bytes(4,'little')
    data[off:off+4]=b'PE\0\0'
    data[off+4:off+6]=machine.to_bytes(2,'little')
    data[off+20:off+22]=opt_size.to_bytes(2,'little')
    data[off+22:off+24]=chars.to_bytes(2,'little')
    if opt_size>=2:
        data[off+24:off+26]=magic.to_bytes(2,'little')
    return data


class WindowsSmoke(unittest.TestCase):
    def test_native_arch(self):
        for machine in ('AMD64','amd64','x86_64'):
            self.assertTrue(s.native_windows('Windows',machine,8))
        for system,machine,size in [('Linux','x86_64',8),('Darwin','x86_64',8),
                                    ('Windows','ARM64',8),('Windows','AMD64',4),
                                    ('Windows','x86',4)]:
            self.assertFalse(s.native_windows(system,machine,size))

    def test_host_gate(self):
        with patch.object(s.platform,'system',return_value='Linux'):
            self.assertFalse(s.host_mode(True))
            with self.assertRaises(ValueError):s.host_mode(False)
        with patch.object(s.platform,'system',return_value='Windows'),              patch.object(s,'native_windows',return_value=True), \
             patch.object(s,'windows_native_api',return_value=True):
            self.assertTrue(s.host_mode(False))
            with self.assertRaises(ValueError):s.host_mode(True)
        with patch.object(s,'native_windows',return_value=True), patch.object(s,'windows_native_api',return_value=False):
            with self.assertRaises(ValueError):s.host_mode(False)
        with patch.object(s,'native_windows',return_value=False):
            with self.assertRaises(ValueError):s.host_mode(False)

    def test_pe_machine_and_executable_format(self):
        valid=pe()
        bad_offset=bytearray(valid);bad_offset[60:64]=(2**32-1).to_bytes(4,'little')
        wrong_sig=bytearray(valid);wrong_sig[0x80:0x84]=b'ELF\0'
        choices=[pe(machine=0xAA64),pe(machine=0x14c),pe(magic=0x10b),
                 pe(chars=0x2002),pe(chars=0),pe(opt_size=0),bad_offset,
                 wrong_sig,valid[:63],valid[:-1],b'ELF\0',b'']
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'candidate.exe'
            path.write_bytes(valid)
            self.assertTrue(s.pe_amd64(path))
            for bad in choices:
                with self.subTest(length=len(bad)):
                    path.write_bytes(bad)
                    self.assertFalse(s.pe_amd64(path))

    def test_structural_ir_never_drops_operations(self):
        a=b'DURIR 6 i64-checked\nfn main 1 4\nconst 0\nend\n'
        self.assertEqual(s.structural_ir(a),s.structural_ir(a.replace(b'1 4',b'3 6')))
        self.assertNotEqual(s.structural_ir(a),s.structural_ir(a.replace(b'const 0',b'const 1')))
        with self.assertRaises(ValueError):
            s.structural_ir(a.replace(b'1 4',b'bad 6'))

if __name__=='__main__':
    unittest.main()
