#!/usr/bin/env python3
"""Local saved-project diagnostics and bounded editor-buffer formatting."""
import argparse
import json
import os
from pathlib import Path
import queue
import re
import stat
import subprocess
import sys
import threading
from urllib.parse import unquote, urlsplit

MAX_MESSAGE = 1 << 20
MAX_LINE = 1024
MAX_HEADERS = 16
MAX_SOURCE = 65_536
MAX_DOCUMENTS = 16
MAX_CHECK_REPLY = 256 * 1024
IO_SECONDS = 20

ZERO = {"line": 0, "character": 0}
CODES = {"DUR-E-PROJECT", "DUR-E-LOAD", "DUR-E-TYPE", "DUR-E-OWNERSHIP"}


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def read_packet(stream):
    headers = {}
    for _ in range(MAX_HEADERS + 1):
        line = stream.readline(MAX_LINE + 1)
        if not line and not headers:
            return None
        if line == b"\r\n":
            break
        if not line.endswith(b"\r\n") or len(line) > MAX_LINE:
            raise ValueError("invalid or oversize LSP header")
        name, sep, value = line[:-2].partition(b":")
        name = name.lower()
        if not sep or name in headers or not re.fullmatch(rb"[a-z0-9-]+", name):
            raise ValueError("invalid or repeated LSP header field")
        headers[name] = value.strip()
    else:
        raise ValueError("too many LSP headers")
    length = headers.get(b"content-length", b"")
    if not re.fullmatch(rb"[0-9]{1,7}", length) or not 1 <= int(length) <= MAX_MESSAGE:
        raise ValueError("invalid or oversize LSP message length")
    body = stream.read(int(length))
    if len(body) != int(length):
        raise ValueError("truncated LSP message")
    packet = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    if type(packet) is not dict or packet.get("jsonrpc") != "2.0":
        raise ValueError("not a JSON-RPC 2.0 request or notification")
    return packet


def emit(stream, **fields):
    payload = json.dumps({"jsonrpc": "2.0", **fields}, ensure_ascii=True,
                         separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(payload) > MAX_MESSAGE:
        raise ValueError("LSP response byte limit")
    stream.write(f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii"))
    stream.write(payload)
    stream.flush()


def local_regular(path, root):
    if not path.is_absolute() or not path.is_relative_to(root):
        return None
    rel = path.relative_to(root)
    if not rel.parts or any(part in (".", "..") for part in rel.parts):
        return None
    node = root
    for i, part in enumerate(rel.parts):
        node /= part
        metadata = node.lstat()
        mode = metadata.st_mode
        if stat.S_ISLNK(mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
            return None
        if i + 1 == len(rel.parts):
            return node if stat.S_ISREG(mode) else None
        if not stat.S_ISDIR(mode):
            return None
    return None


def document_path(uri, root):
    if not isinstance(uri, str) or len(uri) > MAX_SOURCE:
        return None
    try:
        split = urlsplit(uri)
        if split.scheme != "file" or split.netloc or split.query or split.fragment:
            return None
        path = unquote(split.path, errors="strict")
        if path.startswith(("//", "\\")) or "\\" in path:
            return None
        if sys.platform == "win32" and re.match(r"^/[A-Za-z]:/", path):
            path = path[1:]
        path = Path(path)
        if path.suffix != ".dur":
            return None
        return local_regular(path, root)
    except (OSError, ValueError):
        return None


def source_range(entry, root, value):
    if type(value) is not dict or set(value) != {"file", "start", "end"}:
        return None
    name, lo, hi = value["file"], value["start"], value["end"]
    if (not isinstance(name, str) or not name or Path(name).is_absolute()
            or "\\" in name or ":" in name or any(x in (".", "..", "") for x in name.split("/"))
            or type(lo) is not int or type(hi) is not int or not 0 <= lo < hi <= MAX_SOURCE):
        return None
    try:
        path = local_regular(entry.parent / name, root)
        if path is None:
            return None
        with path.open("rb") as stream:
            data = stream.read(MAX_SOURCE + 1)
        if len(data) > MAX_SOURCE or hi > len(data):
            return None

        def position(offset):
            prefix = data[:offset].decode("utf-8")
            rest = prefix.rsplit("\n", 1)[-1]
            return {"line": prefix.count("\n"), "character": len(rest.encode("utf-16-le")) // 2}

        return path.as_uri(), {"start": position(lo), "end": position(hi)}
    except (OSError, ValueError, UnicodeError):
        return None


class Checker:
    def __init__(self, compiler, entry):
        self.command = [str(compiler), "check-session", str(entry)]
        self.child = None

    def close(self):
        if self.child is not None:
            self.child.stdin.close()
            try:
                self.child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
            self.child.stdout.close()
            self.child = None

    def _start(self):
        self.child = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL)

    def check(self):
        if self.child is None or self.child.poll() is not None:
            self.close()
            self._start()
        reply = queue.Queue(1)
        # Keep a process-local bounded timeout even if the native checker fails
        # unexpectedly. A bound on the compiler's input is not a time bound.
        process = self.child

        def read_result():
            try:
                reply.put(process.stdout.readline(MAX_CHECK_REPLY + 1))
            except OSError as err:
                reply.put(err)

        try:
            process.stdin.write(b"check\n")
            process.stdin.flush()
            reader = threading.Thread(target=read_result, daemon=True)
            reader.start()
            line = reply.get(timeout=IO_SECONDS)
            if isinstance(line, OSError):
                raise line
            if len(line) > MAX_CHECK_REPLY or not line.endswith(b"\n"):
                raise ValueError("invalid checker response")
            wrapper = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
            if type(wrapper) is not dict or wrapper.get("schema") != 1:
                raise ValueError("unexpected checker schema")
            report = wrapper.get("report")
            if type(report) is not dict or type(report.get("ok")) is not bool:
                raise ValueError("invalid checker report")
            return report
        except (OSError, ValueError, UnicodeError, queue.Empty):
            self.close()
            raise ValueError("local DUR checker unavailable") from None


def valid_text(value):
    if not isinstance(value, str) or len(value) > MAX_SOURCE:
        return False
    try:
        return len(value.encode("utf-8")) <= MAX_SOURCE
    except UnicodeError:
        return False


def format_document(compiler, source):
    env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
    result = subprocess.run([compiler, "fmt", "--stdin"], input=source.encode("utf-8"),
                            capture_output=True, timeout=IO_SECONDS, env=env, check=False)
    if result.returncode or result.stderr or len(result.stdout) > MAX_SOURCE:
        raise ValueError("formatter could not process this document")
    formatted = result.stdout.decode("utf-8")
    if formatted == source:
        return []
    last = re.split(r"\r\n|\r|\n", source)
    end = {"line": len(last) - 1, "character": len(last[-1].encode("utf-16-le")) // 2}
    return [{"range": {"start": ZERO, "end": end}, "newText": formatted}]


def diagnostic(entry, root, report):
    if report["ok"]:
        return None
    known = report.get("diagnostic")
    if type(known) is not dict or not isinstance(known.get("message"), str):
        raise ValueError("invalid checker diagnostic")
    code = known.get("code")
    primary = source_range(entry, root, known.get("primary"))
    related = source_range(entry, root, known.get("related"))
    uri, span = primary if primary else (entry.as_uri(), {"start": ZERO, "end": ZERO})
    item = {"range": span, "severity": 1, "source": "DUR", "message": known["message"][:8192]}
    if isinstance(code, str) and code in CODES:
        item["code"] = code
    if primary and related:
        item["relatedInformation"] = [
            {"location": {"uri": related[0], "range": related[1]}, "message": "Live loan originates here"}
        ]
    return uri, item


def serve(incoming, outgoing, checker, entry, root):
    initialized, stopping, last = False, False, None
    documents = {}
    while True:
        packet = read_packet(incoming)
        if packet is None:
            return 0
        method = packet.get("method")
        wants_reply = "id" in packet
        identity = packet.get("id")
        if wants_reply and type(identity) not in (int, str, type(None)):
            raise ValueError("invalid JSON-RPC request identifier")
        if method == "exit":
            return 0 if stopping else 1
        if method == "initialize" and wants_reply and not initialized:
            initialized = True
            emit(outgoing, id=identity, result={
                "capabilities": {
                    "positionEncoding": "utf-16",
                    "textDocumentSync": {"openClose": True, "change": 1, "save": True},
                    "documentFormattingProvider": True,
                },
                "serverInfo": {"name": "DUR local diagnostics", "version": "2.1.5-dev"},
            })
        elif method == "shutdown" and wants_reply and initialized:
            stopping = True
            emit(outgoing, id=identity, result=None)
        elif (initialized and not stopping and not wants_reply
              and method in ("textDocument/didChange", "textDocument/didClose")):
            params = packet.get("params")
            doc = params.get("textDocument") if type(params) is dict else None
            if type(doc) is not dict:
                continue
            uri = doc.get("uri")
            if not isinstance(uri, str) or uri not in documents:
                continue
            if method == "textDocument/didClose":
                documents.pop(uri, None)
                continue
            if document_path(uri, root) is None:
                continue
            version = doc.get("version")
            changes = params.get("contentChanges")
            if type(version) is not int or version <= documents[uri][0]:
                continue
            if (type(changes) is list and len(changes) == 1 and type(changes[0]) is dict
                    and set(changes[0]) == {"text"} and valid_text(changes[0]["text"])):
                documents[uri] = (version, changes[0]["text"])
            else:
                # A newer unrepresentable change invalidates the previously
                # tracked snapshot rather than formatting stale contents.
                documents[uri] = (version, None)
        elif initialized and not stopping and wants_reply and method == "textDocument/formatting":
            params = packet.get("params")
            doc = params.get("textDocument") if type(params) is dict else None
            uri = doc.get("uri") if type(doc) is dict else None
            text = documents.get(uri, (None, None))[1] if document_path(uri, root) is not None else None
            if text is None:
                emit(outgoing, id=identity, error={"code": -32602, "message": "No current local DUR text buffer"})
                continue
            try:
                edits = format_document(checker.command[0], text)
                emit(outgoing, id=identity, result=edits)
            except (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired):
                emit(outgoing, id=identity, error={"code": -32603, "message": "DUR formatter could not finish"})
        elif (initialized and not stopping and not wants_reply
              and method in ("textDocument/didOpen", "textDocument/didSave")):
            params = packet.get("params")
            doc = params.get("textDocument") if type(params) is dict else None
            path = document_path(doc.get("uri"), root) if type(doc) is dict else None
            if path is None:
                continue
            uri = doc["uri"]
            if method == "textDocument/didOpen" and (uri in documents or len(documents) < MAX_DOCUMENTS):
                version, text = doc.get("version"), doc.get("text")
                if type(version) is int:
                    previous = documents.get(uri)
                    if previous is None or version > previous[0]:
                        documents[uri] = (version, text if valid_text(text) else None)
            try:
                current = diagnostic(entry, root, checker.check())
            except ValueError:
                emit(outgoing, method="window/logMessage", params={
                    "type": 2, "message": "The local DUR checker could not finish this request.",
                })
                continue
            target = current[0] if current else entry.as_uri()
            if last is not None and last != target:
                emit(outgoing, method="textDocument/publishDiagnostics",
                     params={"uri": last, "diagnostics": []})
            emit(outgoing, method="textDocument/publishDiagnostics",
                 params={"uri": target, "diagnostics": [current[1]] if current else []})
            last = target
        elif wants_reply:
            emit(outgoing, id=identity, error={"code": -32601, "message": "Method not supported"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--entry", required=True, type=Path)
    parser.add_argument("--workspace", type=Path)
    args = parser.parse_args()
    checker = None
    try:
        if any(str(path).replace(chr(92), "/").startswith("//")
               for path in (args.compiler, args.entry, args.workspace) if path is not None):
            raise ValueError("network paths are not supported")
        root = (args.workspace or args.entry.absolute().parent).resolve(strict=True)
        entry = local_regular(args.entry.absolute(), root)
        if entry is None or entry.suffix != ".dur":
            raise ValueError("entry must be a DUR source inside the selected workspace")
        checker = Checker(args.compiler.resolve(strict=True), entry)
        return serve(sys.stdin.buffer, sys.stdout.buffer, checker, entry, root)
    except (OSError, ValueError, UnicodeError, RecursionError) as err:
        print(f"DUR LSP: {err}", file=sys.stderr)
        return 2
    finally:
        if checker:
            checker.close()


if __name__ == "__main__":
    raise SystemExit(main())
