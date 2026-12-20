import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from dur_lsp import document_path, emit, read_packet, source_range


class BridgeTest(unittest.TestCase):
    def test_strict_byte_framing_can_read_consecutive_unicode_messages(self):
        stream = io.BytesIO()
        emit(stream, id=1, result="😃")
        emit(stream, method="shutdown", id=2)
        stream.seek(0)
        self.assertEqual(read_packet(stream)["result"], "😃")
        self.assertEqual(read_packet(stream)["id"], 2)
        self.assertIsNone(read_packet(stream))
        for data in [
            b"Content-Length: 9000000\r\n\r\n", b"Content-Length: 1\r\ncontent-length: 1\r\n\r\n{}",
            b"Content-Length: 9\r\n\r\n{}", b"Content-Length: 2\r\n\r\n{}",
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_packet(io.BytesIO(data))

    def test_utf16_range_and_workspace_boundary(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            entry = root / "main.dur"
            entry.write_text("/* 😃 */ int value", encoding="utf-8")
            self.assertEqual(document_path(entry.as_uri(), root), entry)
            self.assertIsNone(document_path("file://untrusted.invalid/share/main.dur", root))
            self.assertIsNone(document_path("file:////untrusted.invalid/share/main.dur", root))
            self.assertIsNone(document_path("https://example.invalid/main.dur", root))
            raw = entry.read_bytes()
            offset = raw.index(b"value")
            self.assertEqual(source_range(entry, root, {"file": "main.dur", "start": offset, "end": offset+5}),
                (entry.as_uri(), {"start": {"line": 0, "character": 13},
                                "end": {"line": 0, "character": 18}}))
            self.assertIsNone(source_range(entry, root, {"file": "../main.dur", "start": 0, "end": 1}))
            self.assertIsNone(source_range(entry, root, {"file": "main.dur", "start": 4, "end": 5}))

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_real_stdio_bridge_reports_ownership_ranges_then_clears(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        script = Path(__file__).with_name("dur_lsp.py").absolute()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            source = root / "main.dur"
            bad = "/* 😃 */ int main(){mut int v=42;mut ref int hold=mut ref v;return v+*hold;}"
            source.write_text(bad, encoding="utf-8")
            with subprocess.Popen([sys.executable, "-B", script, "--entry", source, "--compiler", compiler],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    emit(p.stdin, method="initialize", id=1, params={})
                    init = read_packet(p.stdout)
                    self.assertEqual(init["result"]["capabilities"]["positionEncoding"], "utf-16")
                    emit(p.stdin, method="textDocument/didOpen",
                         params={"textDocument": {"uri": source.as_uri(), "text": "not used"}})
                    first = read_packet(p.stdout)
                    self.assertEqual(first["method"], "textDocument/publishDiagnostics")
                    self.assertEqual(first["params"]["uri"], source.as_uri())
                    diagnostic = first["params"]["diagnostics"][0]
                    self.assertEqual(diagnostic["code"], "DUR-E-OWNERSHIP")
                    offset = len(bad[:bad.index("v+*hold")].encode("utf-16-le")) // 2
                    self.assertEqual(diagnostic["range"]["start"], {"line": 0, "character": offset})
                    self.assertEqual(diagnostic["relatedInformation"][0]["location"]["uri"], source.as_uri())
                    source.write_text("int main(){return 42;}", encoding="utf-8")
                    emit(p.stdin, method="textDocument/didSave", params={"textDocument": {"uri": source.as_uri()}})
                    clean = read_packet(p.stdout)
                    self.assertEqual(clean["params"]["diagnostics"], [])
                    emit(p.stdin, method="shutdown", id=2)
                    self.assertIsNone(read_packet(p.stdout)["result"])
                    emit(p.stdin, method="exit")
                    self.assertEqual(p.wait(timeout=10), 0)
                    self.assertEqual(p.stderr.read(), b"")
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait()


    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_real_formatting_uses_latest_unsaved_version_and_does_not_write(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        script = Path(__file__).with_name("dur_lsp.py").absolute()
        with tempfile.TemporaryDirectory() as work:
            source = Path(work).resolve() / "main.dur"
            saved = b"int main(){return 0;}"
            source.write_bytes(saved)
            uri = source.as_uri()
            with subprocess.Popen([sys.executable, "-B", script, "--entry", source, "--compiler", compiler],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    emit(p.stdin, method="initialize", id=1, params={})
                    init = read_packet(p.stdout)["result"]["capabilities"]
                    self.assertTrue(init["documentFormattingProvider"])
                    self.assertEqual(init["textDocumentSync"]["change"], 1)
                    emit(p.stdin, method="textDocument/didOpen",
                         params={"textDocument": {"uri": uri, "version": 1, "text": "int main(){return 1;}"}})
                    self.assertEqual(read_packet(p.stdout)["params"]["diagnostics"], [])
                    wanted = "int main(){\nreturn 42;\n} /* 😃 */"
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 2},
                                 "contentChanges": [{"text": wanted}]})
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 1},
                                 "contentChanges": [{"text": "int main(){return 99;}"}]})

                    def formatting(ident):
                        emit(p.stdin, method="textDocument/formatting", id=ident,
                             params={"textDocument": {"uri": uri}, "options": {"tabSize": 4, "insertSpaces": True}})
                        return read_packet(p.stdout)

                    [edit] = formatting(2)["result"]
                    self.assertIn("return 42", edit["newText"])
                    self.assertIn("😃", edit["newText"])
                    self.assertEqual(edit["range"]["end"], {
                        "line": 2, "character": len(wanted.split("\n")[-1].encode("utf-16-le")) // 2})
                    self.assertEqual(source.read_bytes(), saved)
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 3},
                                 "contentChanges": [{"text": "x" * 65_537}]})
                    self.assertEqual(formatting(3)["error"]["code"], -32602)
                    emit(p.stdin, method="textDocument/didClose", params={"textDocument": {"uri": uri}})
                    self.assertEqual(formatting(4)["error"]["code"], -32602)
                    emit(p.stdin, method="shutdown", id=5)
                    self.assertIsNone(read_packet(p.stdout)["result"])
                    emit(p.stdin, method="exit")
                    self.assertEqual(p.wait(timeout=10), 0)
                    self.assertEqual(p.stderr.read(), b"")
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait()


if __name__ == "__main__":
    unittest.main()
