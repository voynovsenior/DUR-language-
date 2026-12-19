import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

import package


class Packaging(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'LICENSE').write_text('MIT', encoding='utf-8')
        self.patcher = mock.patch.object(package, 'ROOT', self.root)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_injects_real_compiler_at_contract_path(self):
        studio = self.root / 'studio'
        studio.mkdir()
        (studio / 'main.cjs').write_text('', encoding='utf-8')
        (studio / 'package.json').write_text('{"main": "main.cjs"}', encoding='utf-8')
        compiler = self.root / 'built-dur'
        compiler.write_bytes(b'compiled-test-fixture')
        for win in (True, False):
            with self.subTest(windows=win):
                folder = self.root / str(win) / package.DISPLAY
                _, resources = package.app_and_resources(folder, win)
                resources.mkdir(parents=True)
                (resources / 'default_app.asar').write_bytes(b'default fixture')
                embedded = package.inject_studio(resources, compiler, win)
                self.assertEqual(embedded.name, 'dur.exe' if win else 'dur')
                self.assertEqual(embedded.parent.name, 'compiler')
                self.assertEqual(embedded.read_bytes(), compiler.read_bytes())
                self.assertTrue((resources / 'app' / 'main.cjs').is_file())
                self.assertFalse((resources / 'default_app.asar').exists())

    def test_studio_assets_and_start_instructions_survive_windows_zip(self):
        stage = self.root / 'DUR Studio'
        stage.mkdir()
        package.docs_and_example(stage, True)
        output = self.root / 'test.zip'
        package.zip_windows(stage, output)
        extracted = self.root / 'unpacked'
        package.normal_windows_extract(output, extracted)
        self.assertIn('42', (extracted / 'DUR Studio' / 'START-HERE.txt').read_text(encoding='utf-8'))
        self.assertEqual((extracted / 'DUR Studio' / 'example' / 'hello.dur').read_text(), package.STARTER)

    def test_mac_and_windows_entry_paths(self):
        base = Path('DUR Studio')
        self.assertEqual(package.app_and_resources(base, False)[0], base / 'DUR Studio.app/Contents/MacOS/DUR Studio')
        self.assertEqual(package.app_and_resources(base, True)[0], base / 'DUR Studio.exe')


    @unittest.skipIf(os.name == "nt", "Windows does not require symlinks in packaged Electron")
    def test_signing_order_is_inside_out_and_retains_framework_symlink(self):
        bundle = self.root / "DUR Studio.app"
        framework = bundle / "Contents/Frameworks/Electron Framework.framework"
        version = framework / "Versions/A"
        version.mkdir(parents=True)
        (framework / "Versions/Current").symlink_to("A", target_is_directory=True)
        lib = version / "libffmpeg.dylib"
        lib.touch()
        (framework / "libffmpeg.dylib").symlink_to("Versions/Current/libffmpeg.dylib")
        helper = bundle / "Contents/Frameworks/Electron Helper.app"
        binary_dir = helper / "Contents/MacOS"
        binary_dir.mkdir(parents=True)
        helper_main = binary_dir / "Electron Helper"
        helper_main.touch()
        shim = version / "Helpers/app_shim_loader"
        shim.parent.mkdir()
        shim.touch()
        compiler = bundle / "Contents/Resources/compiler/dur"
        ordered = list(package.mac_signing_order(bundle, compiler))
        self.assertEqual(ordered, [compiler, shim, lib, version, helper, bundle])



if __name__ == '__main__':
    unittest.main()
