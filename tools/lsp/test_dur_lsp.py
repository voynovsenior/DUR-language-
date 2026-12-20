import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dur_lsp import apply_document_changes, document_path, emit, read_packet, source_range, serve, supported_interfaces


class BridgeTest(unittest.TestCase):
    def test_formatting_requires_a_known_cli_interface_version(self):
        for version in (None, True, 2, 1):
            values = "{}" if version is None else (
                '{"format_stdin":' + ("true" if version is True else str(version)) + "}"
            )
            output = ('{"schema":1,"protocol":"dur-cli","binary":"dur-next","interfaces":'
                      + values + "}").encode()
            fake = SimpleNamespace(returncode=0, stderr=b"", stdout=output)
            with self.subTest(version=version), patch("dur_lsp.subprocess.run", return_value=fake):
                self.assertEqual("format_stdin" in supported_interfaces("compiler"), type(version) is int and version == 1)

        incoming, outgoing = io.BytesIO(), io.BytesIO()
        emit(incoming, method="initialize", id=1, params={})
        emit(incoming, method="textDocument/formatting", id=2, params={})
        emit(incoming, method="shutdown", id=3)
        emit(incoming, method="exit")
        incoming.seek(0)
        with patch("dur_lsp.supported_interfaces", return_value=frozenset()):
            checker = SimpleNamespace(command=["previous-compiler"])
            self.assertEqual(serve(incoming, outgoing, checker, Path("main.dur"), Path(".")), 0)
        outgoing.seek(0)
        caps = read_packet(outgoing)["result"]["capabilities"]
        self.assertNotIn("documentFormattingProvider", caps)
        self.assertEqual(read_packet(outgoing)["error"]["code"], -32601)
        self.assertIsNone(read_packet(outgoing)["result"])

    def test_single_entry_only_compiler_preserves_its_diagnostic_fallback(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            main, provider = root / "main.dur", root / "provider.dur"
            main.write_text("int main(){return false;}", encoding="utf-8")
            provider.write_text("int n(){return 0;}", encoding="utf-8")
            entry_text = "int main(){return 42;}"
            incoming, outgoing = io.BytesIO(), io.BytesIO()
            emit(incoming, method="initialize", id=1,
                 params={"capabilities": {"textDocument": {"diagnostic": {}}}})
            for path, text in [(main, entry_text), (provider, "int n(){return 42;}")]:
                emit(incoming, method="textDocument/didOpen",
                     params={"textDocument": {"uri": path.as_uri(), "version": 1, "text": text}})
            emit(incoming, method="textDocument/diagnostic", id=2,
                 params={"textDocument": {"uri": provider.as_uri()}})
            emit(incoming, method="shutdown", id=3)
            emit(incoming, method="exit")
            incoming.seek(0)
            with (patch("dur_lsp.supported_interfaces", return_value={"check_overlay_json"}),
                  patch("dur_lsp.check_overlay", return_value={"ok": True, "diagnostic": None}) as check):
                self.assertEqual(serve(incoming, outgoing, SimpleNamespace(command=["old-dur"]), main, root), 0)
                check.assert_called_once_with("old-dur", main, entry_text.encode("utf-8"))
            outgoing.seek(0)
            self.assertIn("diagnosticProvider", read_packet(outgoing)["result"]["capabilities"])
            self.assertEqual(read_packet(outgoing)["result"], {"kind": "full", "items": []})

    def test_entry_alias_close_keeps_other_unsaved_diagnostic_snapshot(self):
        # Local file URIs can encode an unreserved letter. Versions belong
        # to individual documents, not to the underlying filesystem path.
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            main = root / "main.dur"
            main.write_text("int main(){return 42;}", encoding="utf-8")
            canonical = main.as_uri()
            alias = canonical[:-8] + "%6dain.dur"
            bad, clean = "int main(){return missing;}", main.read_text()
            for interfaces in ({"check_overlay_json"}, {"check_project_overlay_json"}):
                incoming, outgoing = io.BytesIO(), io.BytesIO()
                emit(incoming, method="initialize", id=1,
                     params={"capabilities": {"textDocument": {"diagnostic": {}}}})
                for uri, version, text in ((canonical, 10, bad), (alias, 1, clean)):
                    emit(incoming, method="textDocument/didOpen",
                         params={"textDocument": {"uri": uri, "version": version, "text": text}})
                def pull(i):
                    emit(incoming, method="textDocument/diagnostic", id=i,
                         params={"textDocument": {"uri": canonical}})
                pull(2)
                emit(incoming, method="textDocument/didClose", params={"textDocument": {"uri": alias}})
                pull(3)
                emit(incoming, method="shutdown", id=4)
                emit(incoming, method="exit")
                incoming.seek(0)
                bad_report = {"ok": False, "diagnostic": {"code": "DUR-E-TYPE", "message": "unknown name",
                    "primary": {"file": "main.dur", "start": 18, "end": 25}}}
                def overlay(_, __, data, **kwargs):
                    self.assertIn(bad.encode(), data)
                    return bad_report
                checker = SimpleNamespace(command=["compiler"], check=lambda: {"ok": True})
                with (self.subTest(interfaces=interfaces),
                      patch("dur_lsp.supported_interfaces", return_value=interfaces),
                      patch("dur_lsp.check_overlay", side_effect=overlay)):
                    self.assertEqual(serve(incoming, outgoing, checker, main, root), 0)
                    outgoing.seek(0)
                    self.assertIn("result", read_packet(outgoing))
                    self.assertEqual(read_packet(outgoing)["error"]["code"], -32602)
                    [item] = read_packet(outgoing)["result"]["items"]
                    self.assertEqual(item["code"], "DUR-E-TYPE")
                    self.assertEqual(item["range"], {"start": {"line": 0, "character": 18},
                                                     "end": {"line": 0, "character": 25}})

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_alias_diagnostics_match_cli_after_one_buffer_closes(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        script = Path(__file__).with_name("dur_lsp.py").absolute()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            main = root / "main.dur"
            clean = "int main(){return 42;}"
            bad = "/* 🦀 */ int main(){return missing;}"
            main.write_text(clean, encoding="utf-8")
            direct = subprocess.run([compiler, "check-overlay-json", main], input=bad.encode(),
                                    capture_output=True, timeout=20)
            self.assertEqual(direct.returncode, 1)
            raw = json.loads(direct.stdout)["diagnostic"]
            self.assertEqual(raw["primary"]["start"], bad.encode().index(b"missing"))
            uri, alias = main.as_uri(), main.as_uri()[:-8] + "%6dain.dur"
            stream = io.BytesIO()
            emit(stream, method="initialize", id=1,
                 params={"capabilities": {"textDocument": {"diagnostic": {}}}})
            for name, version, text in ((uri, 10, bad), (alias, 1, clean)):
                emit(stream, method="textDocument/didOpen",
                     params={"textDocument": {"uri": name, "version": version, "text": text}})
            for i in (2, 3):
                if i == 3:
                    emit(stream, method="textDocument/didClose", params={"textDocument": {"uri": alias}})
                emit(stream, method="textDocument/diagnostic", id=i, params={"textDocument": {"uri": uri}})
            emit(stream, method="shutdown", id=4)
            emit(stream, method="exit")
            proc = subprocess.run([sys.executable, "-B", script, "--entry", main, "--compiler", compiler],
                                  input=stream.getvalue(), capture_output=True, timeout=30)
            self.assertEqual((proc.returncode, proc.stderr), (0, b""))
            results = io.BytesIO(proc.stdout)
            self.assertIn("diagnosticProvider", read_packet(results)["result"]["capabilities"])
            self.assertEqual(read_packet(results)["error"]["code"], -32602)
            [item] = read_packet(results)["result"]["items"]
            self.assertEqual((item["message"], item["code"]), (raw["message"], raw["code"]))
            unit = len(bad[:bad.index("missing")].encode("utf-16-le")) // 2
            self.assertEqual(item["range"], {"start": {"line": 0, "character": unit},
                                             "end": {"line": 0, "character": unit + 7}})
            self.assertEqual(main.read_text(encoding="utf-8"), clean)

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_real_related_ownership_label_covers_move_declaration_and_loan(self):
        from dur_lsp import check_overlay, diagnostic
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            entry = root / "main.dur"
            entry.write_text("int main(){return 42;}", encoding="utf-8")
            for body, subcode in [
                ('mut own Bytes x;return take(move x);', 'DUR-O006'),
                ('own Bytes x=own_bytes(bytes_from_hex("01"));int n=take(move x);return take(move x);', 'DUR-O001'),
                ('mut int x=2;mut ref int hold=mut ref x;return x+*hold;', 'DUR-O002'),
            ]:
                raw = ('/* 😃 */ int take(own Bytes v){return 1;} int main(){' + body + '}').encode()
                report = check_overlay(os.environ["DUR_TEST_COMPILER"], entry, raw)
                self.assertIn(subcode, report["diagnostic"]["message"])
                uri, item = diagnostic(entry, root, report, overlay=raw)
                self.assertEqual(uri, entry.as_uri())
                self.assertEqual(item["relatedInformation"][0]["message"], "Related ownership location")
                self.assertNotEqual(item["range"], item["relatedInformation"][0]["location"]["range"])

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_imported_move_and_declaration_spans_survive_formatting(self):
        from dur_lsp import diagnostic, format_document
        compiler = os.environ["DUR_TEST_COMPILER"]
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            entry = root / "main.dur"
            entry.write_bytes(b"module app scoped;import lib.values;int main(){return lib.values.answer();}")
            dep = root / "lib" / "values.dur"
            dep.parent.mkdir()
            for code, setup, cause, length in [
                ("DUR-O001", 'own Bytes x=own_bytes(bytes_from_hex("01"));\r\n'
                             '/* café 🦀 */ int n=take(move x);', "move x", 6),
                ("DUR-O006", "/* café 🦀 */ mut own Bytes x;", "x;", 1),
            ]:
                raw = ("module lib.values;\r\nint take(own Bytes v){return 1;}\r\npub int answer(){\r\n"
                       + setup + "\r\n/* тест 😃 */ return take(move x);\r\n}\r\n")
                [edit] = format_document(compiler, raw)
                for label, src in [("raw", raw), ("formatted", edit["newText"])]:
                    with self.subTest(code=code, layout=label):
                        dep.write_bytes(src.encode("utf-8"))
                        out = subprocess.run([compiler, "check-json", entry], capture_output=True, timeout=30)
                        self.assertEqual((out.returncode, out.stderr), (1, b""), out)
                        report = json.loads(out.stdout)
                        diag = report["diagnostic"]
                        self.assertIn(code, diag["message"])
                        uri, item = diagnostic(entry, root, report)
                        self.assertEqual(uri, dep.as_uri())
                        related = item["relatedInformation"][0]["location"]
                        self.assertEqual(related["uri"], dep.as_uri())
                        for role, at, width, span in [
                            ("primary", src.rindex("move x"), 6, item["range"]),
                            ("related", src.index(cause), length, related["range"]),
                        ]:
                            prefix = src[:at]
                            byte = len(prefix.encode("utf-8"))
                            self.assertEqual(diag[role], {"file": "lib/values.dur", "start": byte, "end": byte + width})
                            line = prefix.count("\r\n")
                            col = len(prefix.rsplit("\r\n", 1)[-1].encode("utf-16-le")) // 2
                            self.assertEqual(span, {"start": {"line": line, "character": col},
                                                    "end": {"line": line, "character": col + width}})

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

    def test_ordered_utf16_edits_and_bounded_invalid_sequences(self):
        def span(a, b, text, **fields):
            return dict(range={"start": dict(line=a[0], character=a[1]),
                               "end": dict(line=b[0], character=b[1])},
                        text=text, **fields)

        source = "a😃b\r\ncd\re\n"
        self.assertEqual(apply_document_changes(source, [
            span((0, 1), (0, 3), "Ω", rangeLength=2),
            span((0, 3), (1, 1), "-"),
            span((2, 0), (2, 0), "z"),
        ]), "aΩb-d\re\nz")
        self.assertEqual(apply_document_changes(None, [{"text": source}]), source)
        self.assertEqual(len(apply_document_changes("x" * 65_534,
            [span((0, 0), (0, 0), "Ω")]).encode("utf-8")), 65_536)
        for changes in (
            [],
            [{"text": ""}] * 33,
            [span((0, 2), (0, 3), "!")],
            [span((0, 1), (0, 3), "Ω", rangeLength=1)],
            [span((0, 4), (0, 5), "")],
            [span((2, 0), (1, 0), "")],
            [span((4, 0), (4, 0), "")],
            [span((True, 0), (True, 0), "")],
            [{"text": "x" * 65_535}, span((0, 0), (0, 0), "Ω")],
        ):
            with self.subTest(change_count=len(changes)), self.assertRaises(ValueError):
                apply_document_changes(source, changes)
        with self.assertRaises(ValueError):
            apply_document_changes(None, [span((0, 0), (0, 0), "a")])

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
            data = "a\r😃b\r\nc\n".encode("utf-8")
            entry.write_bytes(data)
            self.assertEqual(source_range(entry, root, {"file": "main.dur",
                "start": data.index(b"b"), "end": data.index(b"c")}),
                (entry.as_uri(), {"start": {"line": 1, "character": 2},
                                  "end": {"line": 2, "character": 0}}))
            self.assertIsNone(source_range(entry, root, {"file": "main.dur",
                "start": data.index(b"b"), "end": data.index(b"\r\n") + 1}))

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
                    self.assertEqual(init["textDocumentSync"]["change"], 2)
                    emit(p.stdin, method="textDocument/didOpen",
                         params={"textDocument": {"uri": uri, "version": 1, "text": "int main(){return 1;}"}})
                    self.assertEqual(read_packet(p.stdout)["params"]["diagnostics"], [])
                    wanted = "int main(){\nreturn 42;\n} /* 😃 */"
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 2},
                                 "contentChanges": [
                                     {"range": {"start": {"line": 0, "character": 11},
                                                "end": {"line": 0, "character": 21}},
                                      "text": "\nreturn 24;\n} /* 😃 */"},
                                     {"range": {"start": {"line": 1, "character": 7},
                                                "end": {"line": 1, "character": 9}},
                                      "rangeLength": 2, "text": "42"},
                                 ]})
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
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 4},
                                 "contentChanges": [{"text": wanted.replace("42", "7")}]})
                    self.assertIn("return 7", formatting(4)["result"][0]["newText"])
                    emit(p.stdin, method="textDocument/didClose", params={"textDocument": {"uri": uri}})
                    self.assertEqual(formatting(5)["error"]["code"], -32602)
                    emit(p.stdin, method="shutdown", id=6)
                    self.assertIsNone(read_packet(p.stdout)["result"])
                    emit(p.stdin, method="exit")
                    self.assertEqual(p.wait(timeout=10), 0)
                    self.assertEqual(p.stderr.read(), b"")
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait()

    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_pull_diagnostics_check_unsaved_entry_and_recover_after_edit(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        script = Path(__file__).with_name("dur_lsp.py").absolute()
        with tempfile.TemporaryDirectory() as work:
            source = Path(work).resolve() / "main.dur"
            saved = b"int main(){return 42;}"
            source.write_bytes(saved)
            uri = source.as_uri()
            bad = "/* 😃 */ int main(){mut int v=42;mut ref int hold=mut ref v;return v+*hold;}"
            with subprocess.Popen([sys.executable, "-B", script, "--entry", source, "--compiler", compiler],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    emit(p.stdin, method="initialize", id=1,
                         params={"capabilities": {"textDocument": {"diagnostic": {}}}})
                    response = read_packet(p.stdout)["result"]["capabilities"]
                    self.assertEqual(response["diagnosticProvider"],
                                     {"interFileDependencies": True, "workspaceDiagnostics": False})
                    emit(p.stdin, method="textDocument/didOpen",
                         params={"textDocument": {"uri": uri, "version": 1, "text": bad}})

                    def pull(ident):
                        emit(p.stdin, method="textDocument/diagnostic", id=ident,
                             params={"textDocument": {"uri": uri}})
                        packet = read_packet(p.stdout)
                        self.assertEqual(packet["id"], ident)
                        return packet["result"]

                    first = pull(2)
                    self.assertEqual(first["kind"], "full")
                    [conflict] = first["items"]
                    begin = len(bad[:bad.index("v+*hold")].encode("utf-16-le")) // 2
                    self.assertEqual(conflict["code"], "DUR-E-OWNERSHIP")
                    self.assertEqual(conflict["range"]["start"], {"line": 0, "character": begin})
                    self.assertEqual(conflict["relatedInformation"][0]["location"]["uri"], uri)
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 2}, "contentChanges": [{
                             "range": {"start": {"line": 0, "character": begin},
                                       "end": {"line": 0, "character": begin + 2}},
                             "text": ""}]})
                    self.assertEqual(pull(3), {"kind": "full", "items": []})
                    unresolved = "/* 😃 */ int main(){return missing;}"
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 3},
                                 "contentChanges": [{"text": unresolved}]})
                    [name_error] = pull(4)["items"]
                    at = len(unresolved[:unresolved.index("missing")].encode("utf-16-le")) // 2
                    self.assertEqual(name_error["code"], "DUR-E-TYPE")
                    self.assertEqual(name_error["range"], {"start": {"line": 0, "character": at},
                                                            "end": {"line": 0, "character": at + 7}})
                    self.assertNotIn("relatedInformation", name_error)
                    syntax = "/* 😃 */ int main(){return 😃;}"
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 4},
                                 "contentChanges": [{"text": syntax}]})
                    [lex_error] = pull(5)["items"]
                    at = len(syntax[:syntax.rindex("😃")].encode("utf-16-le")) // 2
                    self.assertEqual(lex_error["code"], "DUR-E-LOAD")
                    self.assertEqual(lex_error["range"], {"start": {"line": 0, "character": at},
                                                           "end": {"line": 0, "character": at + 2}})
                    self.assertNotIn("relatedInformation", lex_error)
                    unfinished = "/* 😃 */ int main(){\r\n    return 42;"
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 5},
                                 "contentChanges": [{"text": unfinished}]})
                    [eof_error] = pull(6)["items"]
                    at = {"line": 1, "character": len("    return 42;")}
                    self.assertEqual(eof_error["code"], "DUR-E-LOAD")
                    self.assertEqual(eof_error["range"], {"start": at, "end": at})
                    wrong_return = "/* 😃 */ int main(){return /* between */ (false);}"
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 6},
                                 "contentChanges": [{"text": wrong_return}]})
                    [return_error] = pull(7)["items"]
                    at = len(wrong_return[:wrong_return.index("(false)")].encode("utf-16-le")) // 2
                    self.assertEqual(return_error["code"], "DUR-E-TYPE")
                    self.assertEqual(return_error["range"], {
                        "start": {"line": 0, "character": at},
                        "end": {"line": 0, "character": at + len("(false)")},
                    })
                    self.assertEqual(source.read_bytes(), saved)
                    emit(p.stdin, method="shutdown", id=8)
                    self.assertIsNone(read_packet(p.stdout)["result"])
                    emit(p.stdin, method="exit")
                    self.assertEqual(p.wait(timeout=10), 0)
                    self.assertEqual(p.stderr.read(), b"")
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait()


    @unittest.skipUnless(os.environ.get("DUR_TEST_COMPILER"), "set DUR_TEST_COMPILER for compiler e2e")
    def test_dependency_pulls_use_the_current_entry_graph(self):
        compiler = os.environ["DUR_TEST_COMPILER"]
        script = Path(__file__).with_name("dur_lsp.py").absolute()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            entry = root / "main.dur"
            dependency = root / "values.dur"
            saved = "module app scoped;import values;int main(){return values.answer();}"
            clean = "module app scoped;int main(){return 42;}"
            broken = ("module values;\r\nint id(int n){return n;}\r\n"
                      "/* café 🦀 */ pub int answer(){return id /* gap */ ();}")
            entry.write_bytes(saved.encode())
            dependency.write_bytes(broken.encode("utf-8"))
            uri = entry.as_uri()
            dep_uri = dependency.as_uri()
            with subprocess.Popen([sys.executable, "-B", script, "--entry", entry, "--compiler", compiler],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    emit(p.stdin, method="initialize", id=1,
                         params={"capabilities": {"textDocument": {"diagnostic": {}}}})
                    self.assertIn("diagnosticProvider", read_packet(p.stdout)["result"]["capabilities"])

                    def pull(ident, doc_uri):
                        emit(p.stdin, method="textDocument/diagnostic", id=ident,
                             params={"textDocument": {"uri": doc_uri}})
                        packet = read_packet(p.stdout)
                        self.assertEqual(packet["id"], ident)
                        return packet["result"]["items"]

                    [original] = pull(2, dep_uri)
                    line = broken.split("\r\n")[-1]
                    column = len(line[:line.rindex("id")].encode("utf-16-le")) // 2
                    self.assertEqual(original["range"], {
                        "start": {"line": 2, "character": column},
                        "end": {"line": 2, "character": column + 2},
                    })
                    self.assertEqual(original["code"], "DUR-E-TYPE")

                    repaired = "module values; pub int answer(){return 42;}"
                    emit(p.stdin, method="textDocument/didOpen",
                         params={"textDocument": {"uri": dep_uri, "version": 1, "text": repaired}})
                    self.assertEqual(pull(3, dep_uri), [])
                    emit(p.stdin, method="textDocument/didOpen",
                         params={"textDocument": {"uri": uri, "version": 1, "text": clean}})
                    self.assertEqual(pull(4, uri), [])
                    self.assertEqual(pull(5, dep_uri), [])

                    # Restoring the unsaved import does not restore the
                    # dependency's on-disk arity error when its buffer is fixed.
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 2},
                                 "contentChanges": [{"text": saved}]})
                    self.assertEqual(pull(6, dep_uri), [])
                    unknown = broken.replace("id /* gap */ ()", "/* another 😃 */ missing()")
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": dep_uri, "version": 2},
                                 "contentChanges": [{"text": unknown}]})
                    [linked] = pull(7, dep_uri)
                    line = unknown.split("\r\n")[-1]
                    column = len(line[:line.index("missing")].encode("utf-16-le")) // 2
                    self.assertEqual(linked["code"], "DUR-E-LOAD")
                    self.assertEqual(linked["range"], {
                        "start": {"line": 2, "character": column},
                        "end": {"line": 2, "character": column + 1},
                    })
                    [forwarded] = pull(8, uri)
                    self.assertEqual(forwarded["relatedInformation"][0]["location"],
                                     {"uri": dep_uri, "range": linked["range"]})

                    changed_initializer = ("module values;\r\n"
                                           "/* café 🦀 */ pub int answer(){int n=/* 😀 */ (false);return n;}")
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": dep_uri, "version": 3},
                                 "contentChanges": [{"text": changed_initializer}]})
                    [initializer] = pull(9, dep_uri)
                    line = changed_initializer.split("\r\n")[-1]
                    column = len(line[:line.index("(false)")].encode("utf-16-le")) // 2
                    self.assertEqual(initializer["code"], "DUR-E-TYPE")
                    self.assertEqual(initializer["range"], {
                        "start": {"line": 1, "character": column},
                        "end": {"line": 1, "character": column + len("(false)")},
                    })
                    self.assertEqual(pull(10, dep_uri), [initializer])

                    changed_branch = ("module values;\r\n"
                                      "/* café 🦀 */ pub int answer(){if (/* 😀 */ (1+2) /* end */){}return 42;}")
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": dep_uri, "version": 4},
                                 "contentChanges": [{"text": changed_branch}]})
                    [branch] = pull(11, dep_uri)
                    line = changed_branch.split("\r\n")[-1]
                    column = len(line[:line.index("(1+2)")].encode("utf-16-le")) // 2
                    self.assertEqual(branch["code"], "DUR-E-TYPE")
                    self.assertEqual(branch["range"], {
                        "start": {"line": 1, "character": column},
                        "end": {"line": 1, "character": column + len("(1+2)")},
                    })
                    [branch_forwarded] = pull(12, uri)
                    self.assertEqual(branch_forwarded["relatedInformation"][0]["location"],
                                     {"uri": dep_uri, "range": branch["range"]})

                    duplicate = ("module values;\r\n"
                                 "/* café 🦀 */ pub int answer(){int total=42;auto total /*second*/ =1;return total;}")
                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": dep_uri, "version": 5},
                                 "contentChanges": [{"text": duplicate}]})
                    [binding] = pull(13, dep_uri)
                    line = duplicate.split("\r\n")[-1]
                    column = len(line[:line.index("total /*second*/")].encode("utf-16-le")) // 2
                    self.assertEqual(binding["code"], "DUR-E-TYPE")
                    self.assertIn("duplicate local or parameter", binding["message"])
                    self.assertEqual(binding["range"], {
                        "start": {"line": 1, "character": column},
                        "end": {"line": 1, "character": column + len("total")},
                    })
                    self.assertEqual(pull(14, dep_uri), [binding])

                    emit(p.stdin, method="textDocument/didChange",
                         params={"textDocument": {"uri": uri, "version": 3},
                                 "contentChanges": [{"text": clean}]})
                    self.assertEqual(pull(15, dep_uri), [])
                    emit(p.stdin, method="textDocument/didClose", params={"textDocument": {"uri": uri}})
                    self.assertEqual(pull(16, dep_uri), [binding])
                    emit(p.stdin, method="textDocument/didClose", params={"textDocument": {"uri": dep_uri}})
                    self.assertEqual(pull(17, dep_uri), [original])
                    self.assertEqual(entry.read_bytes(), saved.encode())
                    self.assertEqual(dependency.read_bytes(), broken.encode("utf-8"))

                    emit(p.stdin, method="shutdown", id=18)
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
