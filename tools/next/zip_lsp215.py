"""Acceptance probe for the LSP and compiler from the same extracted 2.1.5 ZIP."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys


def _frame(method, params=None, ident=None):
    msg = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if ident is not None:
        msg["id"] = ident
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    return f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw


def _read_replies(raw):
    stream = BytesIO(raw)
    replies = []
    for ident in range(1, 5):
        line = stream.readline(100)
        prefix = b"Content-Length: "
        if not (line.startswith(prefix) and line.endswith(b"\r\n") and line[len(prefix):-2].isdigit()
                and stream.read(2) == b"\r\n"):
            raise ValueError("invalid extracted LSP response framing")
        size = int(line[len(prefix):-2])
        if not 0 < size <= 65536:
            raise ValueError("invalid extracted LSP response size")
        body = stream.read(size)
        if len(body) != size:
            raise ValueError("truncated extracted LSP response")
        data = json.loads(body.decode("utf-8"))
        if (type(data) is not dict or data.get("jsonrpc") != "2.0" or type(data.get("id")) is not int
                or data["id"] != ident or "result" not in data or "error" in data):
            raise ValueError("missing or unexpected extracted LSP response")
        replies.append(data["result"])
    if stream.read(1):
        raise ValueError("unexpected extra extracted LSP response")
    return replies


def verify(folder, cli, work, env):
    probe = (work / "editor probe").resolve()
    probe.mkdir()
    entry, library = probe / "main.dur", probe / "values.dur"
    entry_text = b"import values; int main(){return answer();}\n"
    clean = "module values; int answer(){return 42;}"
    bad_line = "/* 🦀 */ int answer(){return missing;}"
    bad = "module values;\r\n" + bad_line
    entry.write_bytes(entry_text)
    library.write_bytes(clean.encode("ascii"))
    uri = library.as_uri()
    document = {"textDocument": {"uri": uri}}
    request = b"".join([
        _frame("initialize", {"capabilities": {"textDocument": {"diagnostic": {}}}}, 1),
        _frame("initialized", {}),
        _frame("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "dur", "version": 1, "text": bad}}),
        _frame("textDocument/diagnostic", document, 2),
        _frame("textDocument/didChange", {"textDocument": {"uri": uri, "version": 2}, "contentChanges": [{"text": clean}]}),
        _frame("textDocument/diagnostic", document, 3),
        _frame("shutdown", None, 4), _frame("exit"),
    ])
    result = subprocess.run([sys.executable, "-I", "-B", str((folder / "tools/lsp/dur_lsp.py").resolve()),
                             "--compiler", str(cli.resolve()), "--entry", str(entry)],
                            cwd=probe, env=env, input=request, capture_output=True, timeout=60, check=False)
    if result.returncode or result.stderr:
        raise ValueError(f"extracted LSP process failed ({result.returncode}): {result.stderr[:512]!r}")
    init, broken, repaired, shutdown = _read_replies(result.stdout)
    caps = init["capabilities"]
    if (caps.get("positionEncoding") != "utf-16" or caps.get("diagnosticProvider", {}).get("interFileDependencies") is not True):
        raise ValueError("extracted LSP did not negotiate project diagnostics")
    items = broken.get("items")
    col = len(bad_line.split("missing")[0].encode("utf-16-le")) // 2
    expected_range = {"start": {"line": 1, "character": col}, "end": {"line": 1, "character": col + len("missing")}}
    if (broken.get("kind") != "full" or not isinstance(items, list) or len(items) != 1
            or items[0].get("code") != "DUR-E-TYPE" or items[0].get("range") != expected_range
            or "unknown variable: missing" not in items[0].get("message", "")):
        raise ValueError(f"wrong extracted LSP diagnostic: {broken!r}")
    if repaired != {"kind": "full", "items": []} or shutdown is not None:
        raise ValueError("extracted LSP did not clear the diagnostic or shut down cleanly")
    if library.read_bytes() != clean.encode("ascii") or entry.read_bytes() != entry_text:
        raise ValueError("extracted LSP modified the test project on disk")
