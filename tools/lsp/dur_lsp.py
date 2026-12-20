#!/usr/bin/env python3
"""Local project diagnostics and bounded unsaved entry checking/formatting."""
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
MAX_DOCUMENT_CHANGES = 32
MAX_CHECK_REPLY = 256 * 1024
IO_SECONDS = 20

ZERO = {"line": 0, "character": 0}
LINE_BREAK = re.compile(r"\r\n|\r|\n")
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


def source_range(entry, root, value, overlay=None, *, syntax=False, project_overlays=None):
    if type(value) is not dict or set(value) != {"file", "start", "end"}:
        return None
    name, lo, hi = value["file"], value["start"], value["end"]
    if (not isinstance(name, str) or not name or Path(name).is_absolute()
            or "\\" in name or ":" in name or any(x in (".", "..", "") for x in name.split("/"))
            or type(lo) is not int or type(hi) is not int or not 0 <= lo <= hi <= MAX_SOURCE
            or (hi - lo > 4 if syntax else lo == hi)):
        return None
    try:
        path = local_regular(entry.parent / name, root)
        if path is None:
            return None
        if project_overlays is not None and path in project_overlays:
            data = project_overlays[path]
        elif overlay is not None and path == entry:
            data = overlay
        else:
            with path.open("rb") as stream:
                data = stream.read(MAX_SOURCE + 1)
        if len(data) > MAX_SOURCE or hi > len(data) or (lo == hi and hi != len(data)):
            return None

        def position(offset):
            if 0 < offset < len(data) and data[offset - 1:offset + 1] == b"\r\n":
                raise ValueError("diagnostic endpoint bisects CRLF")
            lines = LINE_BREAK.split(data[:offset].decode("utf-8"))
            return {"line": len(lines) - 1, "character": utf16_units(lines[-1])}

        return path.as_uri(), {"start": position(lo), "end": position(hi)}
    except (OSError, ValueError, UnicodeError):
        return None


class Checker:
    def __init__(self, compiler, entry):
        self.command = [str(compiler), "check-session", str(entry)]
        self.child = None

    def close(self, *, terminate=False):
        if self.child is not None:
            child, self.child = self.child, None
            if terminate and child.poll() is None:
                child.kill()
            try:
                child.stdin.close()
            except OSError:
                pass
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()

    def _start(self):
        self.child = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL)

    def check(self, frame=None):
        if self.child is None or self.child.poll() is not None:
            self.close()
            self._start()
        reply = queue.Queue(1)
        process = self.child
        payload = b"check\n" if frame is None else b"overlay %d\n" % len(frame) + frame

        def exchange():
            try:
                process.stdin.write(payload)
                process.stdin.flush()
                reply.put(process.stdout.readline(MAX_CHECK_REPLY + 1))
            except OSError as err:
                reply.put(err)

        try:
            # Put writes as well as reads behind the timeout: a large
            # overlay can fill a compiler pipe if the child is unresponsive.
            worker = threading.Thread(target=exchange, daemon=True)
            worker.start()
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
            self.close(terminate=True)
            raise ValueError("local DUR checker unavailable") from None


def valid_text(value):
    if not isinstance(value, str) or len(value) > MAX_SOURCE:
        return False
    try:
        return len(value.encode("utf-8")) <= MAX_SOURCE
    except UnicodeError:
        return False


def utf16_units(text):
    return len(text.encode("utf-16-le")) // 2


def offset_from_position(source, position):
    if type(position) is not dict or set(position) != {"line", "character"}:
        raise ValueError("invalid editor position")
    line, character = position["line"], position["character"]
    if (type(line) is not int or type(character) is not int
            or not 0 <= line <= len(source) or not 0 <= character <= MAX_SOURCE):
        raise ValueError("invalid editor position")
    start = current = 0
    finish = len(source)
    for separator in LINE_BREAK.finditer(source):
        if current == line:
            finish = separator.start()
            break
        start = separator.end()
        current += 1
    if current != line:
        raise ValueError("editor line is outside the buffer")
    units = 0
    for cursor in range(start, finish):
        if units == character:
            return cursor
        units += 2 if ord(source[cursor]) > 0xFFFF else 1
        if character < units:
            break
    if units == character:
        return finish
    raise ValueError("editor position is outside the line or splits a surrogate pair")


def apply_document_changes(source, changes):
    if type(changes) is not list or not 1 <= len(changes) <= MAX_DOCUMENT_CHANGES:
        raise ValueError("invalid editor change count")
    for change in changes:
        if type(change) is not dict or not valid_text(change.get("text")):
            raise ValueError("invalid document text")
        text = change["text"]
        fields = set(change)
        if fields == {"text"}:
            source = text
            continue
        if (source is None or fields not in ({"range", "text"}, {"range", "rangeLength", "text"})
                or type(change["range"]) is not dict or set(change["range"]) != {"start", "end"}):
            raise ValueError("invalid ranged editor change")
        position = change["range"]
        start = offset_from_position(source, position["start"])
        end = offset_from_position(source, position["end"])
        if start > end:
            raise ValueError("reversed editor range")
        if "rangeLength" in change:
            length = change["rangeLength"]
            if type(length) is not int or length != utf16_units(source[start:end]):
                raise ValueError("editor range length does not match buffer")
        source = source[:start] + text + source[end:]
        if not valid_text(source):
            raise ValueError("editor buffer byte limit")
    return source


def format_document(compiler, source):
    env = {**os.environ, "CARGO_NET_OFFLINE": "true"}
    result = subprocess.run([compiler, "fmt", "--stdin"], input=source.encode("utf-8"),
                            capture_output=True, timeout=IO_SECONDS, env=env, check=False)
    if result.returncode or result.stderr or len(result.stdout) > MAX_SOURCE:
        raise ValueError("formatter could not process this document")
    formatted = result.stdout.decode("utf-8")
    if formatted == source:
        return []
    last = LINE_BREAK.split(source)
    end = {"line": len(last) - 1, "character": utf16_units(last[-1])}
    return [{"range": {"start": ZERO, "end": end}, "newText": formatted}]


def supported_interfaces(compiler):
    try:
        proc = subprocess.run([compiler, "--protocol-json"], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=IO_SECONDS, check=False)
        if proc.returncode or proc.stderr or len(proc.stdout) > 4096:
            return frozenset()
        info = json.loads(proc.stdout.decode("utf-8"), object_pairs_hook=unique)
        versions = get_object(info, "interfaces")
        if (type(get_object(info, "schema")) is not int or info["schema"] != 1
                or info.get("protocol") != "dur-cli" or info.get("binary") != "dur-next"
                or type(versions) is not dict):
            return frozenset()
        return frozenset(key for key, value in versions.items() if type(value) is int and value == 1)
    except (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired):
        return frozenset()


def get_object(obj, key):
    return obj.get(key) if type(obj) is dict else None


def linked_buffers(entry, root, documents, *, entry_only=False):
    chosen = {}
    for uri, (_, source) in documents.items():
        path = document_path(uri, root)
        if path is None or not path.is_relative_to(entry.parent) or (entry_only and path != entry):
            continue
        if source is None:
            raise ValueError("No current local DUR text buffer")
        # A document version is local to its URI. Do not select stale text
        # by comparing versions of two spellings of the same local path.
        if path in chosen and chosen[path] != source:
            raise ValueError("Conflicting local DUR text buffers")
        chosen[path] = source
    return {path: source.encode("utf-8") for path, source in chosen.items()}


def project_frame(entry, overlays):
    data = bytearray(b"DUR-OVERLAY-1\n")
    for path, source in sorted(overlays.items()):
        relative = path.relative_to(entry.parent).as_posix()
        name = relative.encode("utf-8")
        if (len(name) > 2048 or any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in relative)
                or "\\" in relative or ":" in relative):
            raise ValueError("Invalid local overlay source path")
        data.extend(name + b"\t" + str(len(source)).encode("ascii") + b"\n")
        data.extend(source)
    return bytes(data)


def check_overlay(compiler, entry, source, *, project=False):
    command = "check-project-overlay-json" if project else "check-overlay-json"
    proc = subprocess.run([compiler, command, entry], input=source,
                          capture_output=True, timeout=IO_SECONDS, check=False)
    if proc.returncode not in (0, 1) or proc.stderr or len(proc.stdout) > MAX_CHECK_REPLY:
        raise ValueError("invalid overlay response")
    report = json.loads(proc.stdout.decode("utf-8"), object_pairs_hook=unique)
    if get_object(report, "ok") is not (proc.returncode == 0):
        raise ValueError("invalid overlay report")
    return report


def diagnostic(entry, root, report, overlay=None, *, project_overlays=None):
    if report["ok"]:
        return None
    known = report.get("diagnostic")
    if type(known) is not dict or not isinstance(known.get("message"), str):
        raise ValueError("invalid checker diagnostic")
    code = known.get("code")
    primary = source_range(entry, root, known.get("primary"), overlay,
                           syntax=code == "DUR-E-LOAD", project_overlays=project_overlays)
    related = source_range(entry, root, known.get("related"), overlay,
                           project_overlays=project_overlays)
    uri, span = primary if primary else (entry.as_uri(), {"start": ZERO, "end": ZERO})
    item = {"range": span, "severity": 1, "source": "DUR", "message": known["message"][:8192]}
    if isinstance(code, str) and code in CODES:
        item["code"] = code
    if primary and related:
        # Version 1 supplies paired positions but no machine-readable cause
        # subtype. Do not infer it from human text, which may aggregate errors.
        label = "Related ownership location" if code == "DUR-E-OWNERSHIP" else "Related source location"
        item["relatedInformation"] = [
            {"location": {"uri": related[0], "range": related[1]}, "message": label}
        ]
    return uri, item


def serve(incoming, outgoing, checker, entry, root):
    initialized, stopping, last = False, False, None
    pull = formatting = project_overlay = project_session = False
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
            client = get_object(packet.get("params"), "capabilities")
            requests = get_object(get_object(client, "textDocument"), "diagnostic")
            interfaces = supported_interfaces(checker.command[0])
            project_overlay = "check_project_overlay_json" in interfaces
            project_session = project_overlay and "check_project_overlay_session" in interfaces
            pull = type(requests) is dict and (project_overlay or "check_overlay_json" in interfaces)
            formatting = "format_stdin" in interfaces
            capabilities = {
                "positionEncoding": "utf-16",
                "textDocumentSync": {"openClose": True, "change": 2, "save": True},
            }
            if formatting:
                capabilities["documentFormattingProvider"] = True
            if pull:
                capabilities["diagnosticProvider"] = {"interFileDependencies": True,
                                                      "workspaceDiagnostics": False}
            emit(outgoing, id=identity, result={
                "capabilities": capabilities,
                # The bridge is the same source in development and candidate archives.
                # Its optional LSP version is not a compiler suite version.
                "serverInfo": {"name": "DUR local diagnostics"},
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
            try:
                text = apply_document_changes(documents[uri][1], changes)
            except ValueError:
                # A newer unrepresentable change invalidates the previously
                # tracked snapshot rather than formatting stale contents.
                text = None
            documents[uri] = (version, text)
        elif initialized and not stopping and wants_reply and pull and method == "textDocument/diagnostic":
            uri = get_object(get_object(packet.get("params"), "textDocument"), "uri")
            path = document_path(uri, root)
            if path is None:
                emit(outgoing, id=identity, error={"code": -32602, "message": "Not a local DUR source"})
                continue
            # A pull is a view of one current entry graph, even if the
            # requested file is a dependency and reads its text from disk.
            try:
                overlays = linked_buffers(entry, root, documents, entry_only=not project_overlay)
            except ValueError as err:
                emit(outgoing, id=identity, error={"code": -32602, "message": str(err)})
                continue
            try:
                if project_overlay:
                    if not overlays:
                        report = checker.check()
                    else:
                        frame = project_frame(entry, overlays)
                        report = (checker.check(frame) if project_session
                                  else check_overlay(checker.command[0], entry, frame, project=True))
                    current = diagnostic(entry, root, report, project_overlays=overlays)
                else:
                    overlay = overlays.get(entry)
                    report = (check_overlay(checker.command[0], entry, overlay)
                              if overlay is not None else checker.check())
                    current = diagnostic(entry, root, report, overlay)
                items = []
                if current is not None:
                    owner, item = current
                    if owner == path.as_uri():
                        items.append(item)
                    elif path == entry:
                        # Keep valid coordinates from a different source out
                        # of this entry's own coordinate space.
                        items.append({**item, "range": {"start": ZERO, "end": ZERO},
                            "relatedInformation": [
                                {"location": {"uri": owner, "range": item["range"]},
                                 "message": "Diagnostic in imported source"},
                                *item.get("relatedInformation", []),
                            ]})
                emit(outgoing, id=identity, result={"kind": "full", "items": items})
            except (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired):
                emit(outgoing, id=identity, error={"code": -32603, "message": "DUR checker could not finish"})
        elif initialized and not stopping and wants_reply and formatting and method == "textDocument/formatting":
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
            if pull:
                continue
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
