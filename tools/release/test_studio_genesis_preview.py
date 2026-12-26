"""Host-independent layout/negative checks; no fake claim of native GUI."""
import contextlib
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import subprocess
import zipfile

import studio_genesis_preview as p


def pe(machine=0x8664,flags=2,magic=0x20b):
    b=bytearray(96)
    b[:2]=b"MZ"
    struct.pack_into("<I",b,60,64)
    b[64:68]=b"PE\0\0"
    struct.pack_into("<H",b,68,machine)
    struct.pack_into("<H",b,86,flags)
    struct.pack_into("<H",b,88,magic)
    return bytes(b)


class PreviewPackaging(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.legacy=self.root/"dur"
        self.genesis=self.root/"dur-genesis"
        self.legacy.write_bytes(pe()+b"fixture old")
        self.genesis.write_bytes(pe()+b"fixture new")

    def test_isolated_names_and_injected_second_binary(self):
        for win in (True,False):
            with self.subTest(windows=win):
                folder=self.root/str(win)/p.DISPLAY
                _,resources=p.paths(folder,win)
                resources.mkdir(parents=True)
                first,second=p.inject(resources,self.legacy,self.genesis,win)
                self.assertEqual((first,second),p.compiler_paths(resources,win))
                self.assertEqual(first.read_bytes(),self.legacy.read_bytes())
                self.assertEqual(second.read_bytes(),self.genesis.read_bytes())
                app=json.loads((resources/"app/package.json").read_text())
                self.assertEqual(app["productName"],p.DISPLAY)
                self.assertNotEqual(app["name"],"dur-studio")
                self.assertTrue((resources/"app/morph_scheduler.js").is_file())
                self.assertTrue((resources/"app/execution_panel.js").is_file())
                self.assertTrue((resources/"app/import_panel.js").is_file())
                self.assertFalse((resources/"app/test").exists())
                p.docs(folder,win)
                self.assertIn("Live Morph",(folder/"START-HERE.txt").read_text(encoding="utf-8"))
                self.assertEqual((folder/"example/ir6.dur").read_text(encoding="utf-8"),p.IR6)
                self.assertEqual((folder/"example/ir7.dur").read_text(encoding="utf-8"),p.IR7)
                self.assertEqual((folder/"example/logical.dur").read_text(encoding="utf-8"),p.LOGICAL)
                self.assertEqual((folder/"example/bool.dur").read_text(encoding="utf-8"),p.BOOL)
                self.assertEqual((folder/"example/typed.dur").read_text(encoding="utf-8"),p.TYPED)
                self.assertEqual((folder/"example/typed-lazy.dur").read_text(encoding="utf-8"),p.TYPED_LAZY)
                self.assertEqual((folder/"example/generic-two.dur").read_text(encoding="utf-8"),p.GENERIC_TWO)
                self.assertEqual((resources/"app/fixtures/generic-two.dur").read_text(encoding="utf-8"),p.GENERIC_TWO)
                self.assertEqual((folder/"example/generic-marker.dur").read_text(encoding="utf-8"),p.GENERIC_MARKER)
                self.assertEqual((resources/"app/fixtures/generic-marker.dur").read_text(encoding="utf-8"),p.GENERIC_MARKER)
                self.assertEqual((folder/"example/static-trait.dur").read_text(encoding="utf-8"),p.STATIC_TRAIT)
                self.assertEqual((resources/"app/fixtures/static-trait.dur").read_text(encoding="utf-8"),p.STATIC_TRAIT)
                self.assertEqual((folder/"example/two-static-methods.dur").read_text(encoding="utf-8"),p.TWO_STATIC_METHODS)
                self.assertEqual((resources/"app/fixtures/two-static-methods.dur").read_text(encoding="utf-8"),p.TWO_STATIC_METHODS)
                self.assertEqual((folder/"example/option-result.dur").read_text(encoding="utf-8"),p.OPTION_RESULT)
                self.assertEqual((resources/"app/fixtures/option-result.dur").read_text(encoding="utf-8"),p.OPTION_RESULT)
                self.assertEqual((folder/"example/scalar-kotlin.kt").read_text(encoding="utf-8"),p.KOTLIN_SOURCE)
                self.assertEqual((resources/"app/fixtures/scalar-kotlin.kt").read_text(encoding="utf-8"),p.KOTLIN_SOURCE)
                self.assertEqual((folder/"example/scalar-csharp.cs").read_text(encoding="utf-8"),p.CSHARP_SOURCE)
                self.assertEqual((resources/"app/fixtures/scalar-csharp.cs").read_text(encoding="utf-8"),p.CSHARP_SOURCE)
                self.assertEqual((folder/"example/scalar-swift.swift").read_text(encoding="utf-8"),p.SWIFT_SOURCE)
                self.assertEqual((resources/"app/fixtures/scalar-swift.swift").read_text(encoding="utf-8"),p.SWIFT_SOURCE)
                self.assertEqual((folder/"example/scalar-zig.zig").read_text(encoding="utf-8"),p.ZIG_SOURCE)
                self.assertEqual((resources/"app/fixtures/scalar-zig.zig").read_text(encoding="utf-8"),p.ZIG_SOURCE)
                self.assertEqual((folder/"example/scalar-cpp.cpp").read_text(encoding="utf-8"),p.CPP_SOURCE)
                self.assertEqual((resources/"app/fixtures/scalar-cpp.cpp").read_text(encoding="utf-8"),p.CPP_SOURCE)
                self.assertEqual((folder/"example/scalar-wat.wat").read_text(encoding="utf-8"),p.WAT_SOURCE)
                self.assertEqual((resources/"app/fixtures/scalar-wat.wat").read_text(encoding="utf-8"),p.WAT_SOURCE)
                self.assertEqual((folder/"example/studio-dpm-demo/main.dur").read_bytes(),p.DPM_EXAMPLE)
                self.assertEqual((folder/"example/studio-dpm-demo/dur.project").read_bytes(),p.DPM_MANIFEST)
                self.assertEqual((folder/"example/studio-typed-demo/main.dur").read_bytes(),p.TYPED_DPM_EXAMPLE)
                self.assertEqual((folder/"example/studio-typed-demo/dur.project").read_bytes(),p.TYPED_DPM_MANIFEST)
                self.assertEqual((folder/"example/studio-typed-v3-demo/dur.project").read_bytes(),p.TYPED_V3_MANIFEST)
                for name,data in p.TYPED_V3_FILES.items():
                    self.assertEqual((folder/"example/studio-typed-v3-demo"/name).read_bytes(),data)
        self.assertNotIn("Alpha",p.name_for("macOS-arm64"))

    def test_header_refuses_wrong_arch_dll_invalid_offset(self):
        p.header(self.legacy,"Windows-x64")
        for raw in (pe(machine=0xaa64),pe(flags=0x2002),pe(magic=0x10b),b"MZ"+b"\x00"*80):
            bad=self.root/"bad.exe"
            bad.write_bytes(raw)
            with self.assertRaises(ValueError):
                p.header(bad,"Windows-x64")
        with self.assertRaises(ValueError):
            p.header(self.legacy,"macOS-arm64")
        if os.name!="nt":
            b=bytearray(64)
            b[:4]=b"\xcf\xfa\xed\xfe"
            struct.pack_into("<I",b,4,0x100000c)
            struct.pack_into("<I",b,12,2)
            native=self.root/"native"
            native.write_bytes(b);native.chmod(0o755)
            p.header(native,"macOS-arm64")
            struct.pack_into("<I",b,4,0x1000007)
            native.write_bytes(b)
            with self.assertRaises(ValueError): p.header(native,"macOS-arm64")

    def test_ui_gate_refuses_legacy_only_or_missing_marker(self):
        for observed,code,ok in (("ok",0,False),("",0,False),("ok:genesis-ir7",0,False),("ok:genesis-logical",0,False),("ok:genesis-bool",0,False),("ok:genesis-dpm",0,False),("ok:genesis-go",0,False),("ok:genesis-ir8",1,False),
                                 ("ok:genesis-ir8",0,False),("ok:genesis-ir8-run",1,False),("ok:genesis-ir8-run",0,False),("ok:genesis-typed-dpm",1,False),("ok:genesis-typed-dpm",0,False),("ok:genesis-typed-import",1,False),("ok:genesis-typed-import",0,False),("ok:genesis-ir8-inspect",1,False),("ok:genesis-ir8-inspect",0,False),("ok:genesis-ir8-save",1,False),("ok:genesis-ir8-save",0,False),("ok:genesis-ir8-spans",1,False),("ok:genesis-ir8-spans",0,False),("ok:genesis-dpm-inventory",1,False),("ok:genesis-dpm-inventory",0,False),("ok:genesis-dpm-preview",1,False),("ok:genesis-dpm-preview",0,False),("ok:genesis-dpm-diff",1,False),("ok:genesis-dpm-diff",0,False),("ok:genesis-dpm-lock",1,False),("ok:genesis-dpm-lock",0,False),("ok:genesis-dpm-pin",1,False),("ok:genesis-dpm-pin",0,False),("ok:genesis-time-machine",1,False),("ok:genesis-time-machine",0,False),("ok:genesis-live-diagnostics",1,False),("ok:genesis-live-diagnostics",0,False),("ok:genesis-editor-find",1,False),("ok:genesis-editor-find",0,False),("ok:genesis-project-doc",1,False),("ok:genesis-project-doc",0,False),("ok:genesis-pinned-package",1,False),("ok:genesis-pinned-package",0,False),("ok:genesis-editor-goto",1,False),("ok:genesis-editor-goto",0,False),("ok:genesis-editor-bracket",1,False),("ok:genesis-editor-bracket",0,False),("ok:genesis-editor-indent",1,False),("ok:genesis-editor-indent",0,False),("ok:genesis-sentinel-viewer",1,False),("ok:genesis-sentinel-viewer",0,False),("ok:genesis-shield-slots",1,False),("ok:genesis-shield-slots",0,False),("ok:genesis-local-registry",1,False),("ok:genesis-local-registry",0,False),("ok:genesis-registry-restore",1,False),("ok:genesis-registry-restore",0,False),("ok:genesis-registry-inventory",1,False),("ok:genesis-registry-inventory",0,False),("ok:genesis-typed-javascript-morph",1,False),("ok:genesis-typed-javascript-morph",0,False),("ok:genesis-typed-cpp-morph",1,False),("ok:genesis-typed-cpp-morph",0,False),("ok:genesis-typed-typescript-morph",1,False),("ok:genesis-typed-typescript-morph",0,False),("ok:genesis-typed-java-morph",1,False),("ok:genesis-typed-java-morph",0,False),("ok:genesis-typed-wat-morph",1,False),("ok:genesis-typed-wat-morph",0,False),("ok:genesis-trinity-panel",1,False),("ok:genesis-trinity-panel",0,False),("ok:genesis-typed-zig-morph-trinity",1,False),("ok:genesis-typed-zig-morph-trinity",0,False),("ok:genesis-typed-kotlin-morph-trinity",1,False),("ok:genesis-typed-kotlin-morph-trinity",0,False),("ok:genesis-typed-csharp-generics2-trinity",1,False),("ok:genesis-typed-csharp-generics2-trinity",0,False),("ok:genesis-annotated-js-source-import",1,False),("ok:genesis-annotated-js-source-import",0,False),("ok:genesis-js-import-marker-example",1,False),("ok:genesis-js-import-marker-example",0,False),("ok:genesis-java-source-import-marker",1,False),("ok:genesis-java-source-import-marker",0,False),("ok:genesis-java-import-static-trait",1,False),("ok:genesis-java-import-static-trait",0,False),("ok:genesis-typed-swift-export",1,False),("ok:genesis-typed-swift-export",0,False),("ok:genesis-swift-two-static-methods",1,False),("ok:genesis-swift-two-static-methods",0,False),("ok:genesis-typescript-source-import",1,False),("ok:genesis-typescript-source-import",0,False),("ok:genesis-ts-import-dpm-format",1,False),("ok:genesis-ts-import-dpm-format",0,False),("ok:genesis-project-morph",1,False),("ok:genesis-project-morph",0,False),("ok:genesis-project-morph-verify",1,False),("ok:genesis-project-morph-verify",0,False),("ok:genesis-dependency-plan-audit",1,False),("ok:genesis-dependency-plan-audit",0,False),("ok:genesis-project-morph-go",1,False),("ok:genesis-project-morph-go",0,False),("ok:genesis-option-result",1,False),("ok:genesis-option-result",0,False),("ok:genesis-go-project-import",1,False),("ok:genesis-go-project-import",0,False),("ok:genesis-kotlin-source-import",1,False),("ok:genesis-kotlin-source-import",0,False),("ok:genesis-csharp-source-import",1,False),("ok:genesis-csharp-source-import",0,False),("ok:genesis-swift-source-import",1,False),("ok:genesis-swift-source-import",0,False),("ok:genesis-zig-source-import",1,False),("ok:genesis-zig-source-import",0,False),("ok:genesis-dependency-intent",1,False),("ok:genesis-dependency-intent",0,False),("ok:genesis-cpp-source-dependency-intent",1,False),("ok:genesis-cpp-source-dependency-intent",0,False),("ok:genesis-wat-source-dependency-intent",1,False),("ok:genesis-wat-source-dependency-intent",0,False),("ok:genesis-wat-source-dependency-activation",1,False),("ok:genesis-wat-source-dependency-activation",0,False),("ok:genesis-rust-project-import-dependency-activation",1,False),("ok:genesis-rust-project-import-dependency-activation",0,False),("ok:genesis-rust-project-import-dependency-resolver",1,False),("ok:genesis-rust-project-import-dependency-resolver",0,False),("ok:genesis-c-project-import-dependency-resolver",1,False),("ok:genesis-c-project-import-dependency-resolver",0,False),("ok:genesis-c-project-import-dependency-graph",1,False),("ok:genesis-c-project-import-dependency-graph",0,False),("ok:genesis-python-project-morph-dependency-graph",1,False),("ok:genesis-python-project-morph-dependency-graph",0,False),("ok:genesis-python-project-morph-graph-lock",1,False),("ok:genesis-python-project-morph-graph-lock",0,True)):
            with self.subTest(observed=observed,code=code):
                work=Path(tempfile.mkdtemp(dir=self.root))
                def fake(argv,**kw):
                    env=kw["env"]
                    self.assertEqual(env["DUR_STUDIO_REQUIRE_GENESIS"],"1")
                    self.assertNotIn("DUR_GENESIS_PATH",env)
                    self.assertNotIn("DUR_COMPILER_PATH",env)
                    self.assertIn("--dur-studio-smoke",argv)
                    if observed: Path(env["DUR_STUDIO_SMOKE_RESULT"]).write_text(observed)
                    return subprocess.CompletedProcess(argv,code)
                with mock.patch.object(p.subprocess,"run",side_effect=fake), contextlib.redirect_stdout(io.StringIO()):
                    if ok: p.ui_smoke(work/"app",work,work)
                    else:
                        with self.assertRaises(RuntimeError): p.ui_smoke(work/"app",work,work)

    def test_failed_process_does_not_hide_renderer_failure_marker(self):
        def fail(argv, **kwargs):
            Path(kwargs["env"]["DUR_STUDIO_SMOKE_RESULT"]).write_text("failure: Package picker")
            return subprocess.CompletedProcess(argv, 1)
        log=io.StringIO()
        with mock.patch.object(p.subprocess,"run",side_effect=fail), contextlib.redirect_stdout(log):
            with self.assertRaises(RuntimeError): p.ui_smoke(self.root/"app",self.root,self.root)
        self.assertIn("process=exit 1; marker=failure: Package picker",log.getvalue())

    def test_extracted_compiler_hash_mismatch_fails_before_ui(self):
        stage=self.root/p.DISPLAY
        exe,resources=p.paths(stage,True)
        resources.mkdir(parents=True)
        exe.write_bytes(b"fixture app")
        first,second=p.inject(resources,self.legacy,self.genesis,True)
        p.docs(stage,True)
        archive=self.root/p.name_for("Windows-x64")
        p.LEGACY.zip_windows(stage,archive)
        with mock.patch.object(p,"compiler_smoke") as compiler,mock.patch.object(p,"ui_smoke") as gui, mock.patch.object(p,"verify_project_example") as dpm:
            with self.assertRaisesRegex(ValueError,"differs"):
                p.smoke_zip(archive,"Windows-x64",[p.sha(first),"0"*64])
            compiler.assert_not_called()
            gui.assert_not_called()
            dpm.assert_not_called()
            p.smoke_zip(archive,"Windows-x64",[p.sha(first),p.sha(second)])
            compiler.assert_called_once()
            gui.assert_called_once()
            dpm.assert_called_once()
            self.assertNotEqual(compiler.call_args.args[0],first)
            self.assertNotEqual(compiler.call_args.args[1],second)

    def test_native_host_and_existing_output_guard_before_download(self):
        out=self.root/"out";out.mkdir()
        (out/p.name_for("Windows-x64")).write_bytes(b"preserve")
        with mock.patch.object(p.LEGACY,"check_host") as host,mock.patch.object(p.LEGACY,"official_runtime") as dl:
            with self.assertRaisesRegex(ValueError,"already exists"):
                p.build("Windows-x64",self.legacy,self.genesis,"0"*40,out)
            host.assert_called_once_with("Windows-x64")
            dl.assert_not_called()
        self.assertEqual((out/p.name_for("Windows-x64")).read_bytes(),b"preserve")


if __name__=="__main__":
    unittest.main()
