"""Test the extracted CLI, both example binaries, files and a localhost TCP peer (Python 3)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile

VERSION = "DUR Next 0.3.0-alpha.1"
LIMIT = 1 << 20
RECEIPT = {"height": 42, "payload_sha256": hashlib.sha256(b"abc").hexdigest()}


def checked(args, cwd, env, output=None, failure=None, timeout=60):
    r = subprocess.run([str(a) for a in args], cwd=cwd, env=env, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if failure is not None:
        ok = r.returncode != 0 and failure.lower() in r.stderr.lower()
    else:
        ok = r.returncode == 0 and (output is None or r.stdout.strip() == output)
    if not ok:
        raise RuntimeError(f"{Path(args[0]).name} {list(map(str, args[1:]))}: "
                           f"exit {r.returncode}; stdout={r.stdout!r}; stderr={r.stderr!r}")
    return r


def receive_exact(conn, length):
    data = bytearray()
    while len(data) < length:
        chunk = conn.recv(length - len(data))
        if not chunk:
            raise RuntimeError("local echo: frame ended early")
        data.extend(chunk)
    return bytes(data)


def echo_one(server):
    conn, _ = server.accept()
    with conn:
        conn.settimeout(8)
        header = receive_exact(conn, 4)
        size, = struct.unpack(">I", header)
        if not 0 < size <= LIMIT:
            raise RuntimeError(f"local echo: invalid receipt length {size}")
        body = receive_exact(conn, size)
        if json.loads(body.decode("utf-8")) != RECEIPT:
            raise RuntimeError("local echo: receipt contents do not match")
        conn.sendall(header + body)
        return body


def run_receipt(executable, tmp, store, clean_env):
    # The OS chooses a free port; never accept connections on a non-loopback interface.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(12)
        with ThreadPoolExecutor(max_workers=1) as pool:
            body = pool.submit(echo_one, server)
            env = dict(clean_env, DUR_STORAGE_ROOT=str(store),
                       DUR_NET_ADDR=f"127.0.0.1:{server.getsockname()[1]}")
            checked([executable], tmp, env, output="receipt OK\n42", timeout=25)
            return body.result(timeout=12)


def smoke(folder):
    folder = folder.resolve(strict=True)
    suffix = ".exe" if os.name == "nt" else ""
    cli = folder / ("dur-next" + suffix)
    ledger = folder / "ledger_batch.dur"
    receipt = folder / "block_receipt.dur"
    clean = dict(os.environ)
    for name in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
        clean.pop(name, None)
    with tempfile.TemporaryDirectory(prefix="dur-next-smoke-") as raw:
        tmp = Path(raw).resolve()
        checked([cli, "--version"], tmp, clean, output=VERSION)
        checked([cli, "check", ledger], tmp, clean, output="OK")
        checked([cli, "run", ledger], tmp, clean, output="910", timeout=180)
        checked([cli, "run", folder / "inference_int.dur"], tmp, clean, output="11", timeout=180)
        checked([cli, "check", receipt], tmp, clean, output="OK")
        exported = tmp / "receipt-rust"
        checked([cli, "export-rust", receipt, exported], tmp, clean)
        if ((exported / "Cargo.lock").read_text(encoding="utf-8") !=
                (folder / "host-Cargo.lock").read_text(encoding="utf-8")):
            raise RuntimeError("exported dependency lock differs from the distributed one")
        if not (exported / "src/main.rs").is_file() or not (exported / "Cargo.toml").is_file():
            raise RuntimeError("export did not create a complete Rust project")
        executable = tmp / ("receipt-demo" + suffix)
        # One host build; first use can fetch the exact Cargo.lock dependencies.
        checked([cli, "build", receipt, executable], tmp, clean, timeout=900)
        checked([cli, "build", receipt, executable], tmp, clean, failure="not overwritten")
        checked([executable], tmp, clean, failure="storage capability disabled")
        no_net = tmp / "without-net"
        no_net.mkdir()
        checked([executable], tmp, dict(clean, DUR_STORAGE_ROOT=str(no_net)),
                failure="TCP capability disabled")
        store = tmp / "store"
        store.mkdir()
        first = run_receipt(executable, tmp, store, clean)
        if first != (store / "receipt.json").read_bytes() or json.loads(first) != RECEIPT:
            raise RuntimeError("receipt on disk differs from the verified network payload")
        second = run_receipt(executable, tmp, store, clean)
        if second != first or (store / "receipt.json").read_bytes() != first:
            raise RuntimeError("a second run changed the already-stored receipt")
    print("OK: CLI, export; ledger = 910, inference = 11; bytes, SHA-256, RFC 8032, JSON; "
          "new-only storage, denied capabilities and loopback TCP; receipt = 42")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=Path(__file__).resolve().parent,
                        help="extracted package directory (defaults to this script's directory)")
    smoke(parser.parse_args().folder)
