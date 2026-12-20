#!/usr/bin/env python3
"""Build a native 2.1.4-dev ZIP; smoke-test its extracted contents before publishing it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from package141 import check, host_variant, run, VARIANTS
from zip_lsp215 import verify as verify_extracted_lsp

ROOT = Path(__file__).resolve().parents[2]
VERSION = "2.1.4-dev"
DEV_VERSIONS = (VERSION, "2.1.5-dev")
STABLE_VERSIONS = ("2.1.4", "2.1.5")
PROJECT = "examples/readiness14"
OWN = "examples/ownership141.dur"
REBORROW = "examples/reborrow214.dur"
ENUMS = "examples/enums214.dur"
NESTED_LOANS = "examples/nested-record-loans214.dur"
EXAMPLES_215 = ("examples/associated_types215.dur", "examples/generic_records215.dur",
                "examples/generic_enums215.dur", "examples/deferred-owner215.dur",
                "examples/partial-owned-fields215.dur", "examples/decimal-text215.dur",
                "examples/borrowed-receivers215.dur",
                "examples/projected-record-loans215.dur")
TYPED_TEXT_215 = "examples/typed_text215.dur"
GRADEBOOK_215 = "examples/gradebook215"
GRADEBOOK_RUNNER_215 = "tools/release/gradebook215.py"
GRADEBOOK_FILES_215 = tuple(f"{GRADEBOOK_215}/{name}" for name in
                           ("README.md", "dur.project", "main.dur", "scale.dur"))
DEV_215_FILES = (
    TYPED_TEXT_215, *GRADEBOOK_FILES_215, GRADEBOOK_RUNNER_215,
    "docs/adr/0127-utf8-byte-validation.md",
    "docs/adr/0130-string-unicode-escapes.md",
    "docs/adr/0201-source-syntax-ranges.md",
    "docs/adr/0202-recoverable-unicode-codecs.md",
    "docs/adr/0203-exact-check-session-report-cache.md",
    "docs/adr/0206-portable-relative-path-text.md",
    "docs/adr/0212-width-neutral-floating-literal-syntax.md",
    "docs/adr/0213-type-diagnostics-locate-callee.md",
    "docs/adr/0216-typed-scalar-text-access.md",
    "docs/adr/0217-scoped-call-link-diagnostic-points.md",
    "docs/adr/0218-canonical-wide-integer-decimal-text.md",
    "docs/adr/0219-return-type-diagnostic-ranges.md",
    "docs/adr/0220-bounded-reachable-source-overlays.md",
    "docs/adr/0221-cached-project-overlay-sessions.md",
    "docs/specification/DUR-2.1.5-portable-text.md",
    "docs/specification/DUR-2.1.5-ordinary-values.md",
    "docs/specification/DUR-2.1.5-ordinary-floating.ebnf",
)
WAREHOUSE_215 = "examples/warehouse215"
WAREHOUSE_215_FILES = tuple(f"{WAREHOUSE_215}/{name}" for name in
                            ("README.md", "dur.project", "main.dur", "lib/stock.dur"))
COUNT_TEXT_215 = "examples/count_text215"
COUNT_TEXT_215_FILES = tuple(f"{COUNT_TEXT_215}/{name}" for name in
                             ("README.md", "dur.project", "main.dur", "measure.dur"))
SEPARATE_INTERFACE_215 = "examples/separate-interface215"
SEPARATE_INTERFACE_215_FILES = tuple(f"{SEPARATE_INTERFACE_215}/{name}" for name in
                                     ("README.md", "provider/math.dur", "consumer/main.dur", "expected.duri"))
LEGACY_SCALAR = "examples/legacy_scalar214.dur"
PORTABLE_FLOW = "examples/portable_flow.dur"
PORTABLE_LOOP = "examples/portable_loop.dur"
EXAMPLES = ["examples/record-field-loans214.dur", NESTED_LOANS, OWN, REBORROW, ENUMS, LEGACY_SCALAR, PORTABLE_FLOW, PORTABLE_LOOP, "examples/text_scalars.dur", "examples/inference_int.dur", "examples/static214.dur", "examples/scoped_traits/main.dur", "examples/scoped_traits/lib/rank.dur", "examples/byte-loop-return214.dur",
            *(f"{PROJECT}/{p}" for p in ("dur.project", "main.dur", "lib/format.dur"))]
GUIDE = "docs/DUR-2.1.4-READINESS-RU.md"
GAPS_PROJECT = "examples/gaps214"
GAPS_FILES = [f"{GAPS_PROJECT}/{name}" for name in ("README.md", "dur.project", "main.dur", "lib/codec.dur")]
PROPAGATION_PROJECT = "examples/propagation214"
PROPAGATION_FILES = [f"{PROPAGATION_PROJECT}/{name}" for name in ("README.md", "dur.project", "main.dur", "lib/sensor.dur")]
BORROWED_BUFFER = "examples/borrowed-buffer214"
BORROWED_BUFFER_FILES = [f"{BORROWED_BUFFER}/{name}" for name in ("README.md", "dur.project", "main.dur", "lib/buffer.dur")]
SCALAR_BORROWS = "examples/scalar-borrows214"
SCALAR_BORROW_FILES = [f"{SCALAR_BORROWS}/{name}" for name in ("README.md", "dur.project", "main.dur", "lib/value.dur")]
DETERMINISTIC_LEDGER = "examples/deterministic-ledger214"
LEDGER_FILES = [f"{DETERMINISTIC_LEDGER}/{name}" for name in ("README.md", "dur.project", "main.dur", "lib/balances.dur")]
FREESTANDING = "examples/freestanding214"
FREESTANDING_FILES = [f"{FREESTANDING}/{name}" for name in ("README.md", "math.dur", "linux_probe.c", "linux_start.S")]
QEMU_PROBE = "examples/qemu_boot214"
QEMU_FILES = [f"{QEMU_PROBE}/{name}" for name in ("README.md", "boot.S", "kernel.dur", "link.ld", "run.sh", "wrong_value.dur")]
TRANSACTION_SOURCE = "examples/dur3_source214"
TRANSACTION_SOURCE_FILES = [f"{TRANSACTION_SOURCE}/{name}" for name in ("README.md", "contract.dur")]
QEMU_ARM_PROBE = "examples/qemu_arm64_boot214"
QEMU_ARM_FILES = [f"{QEMU_ARM_PROBE}/{name}" for name in ("README.md", "boot.S", "link.ld", "run.sh", "wrong_trap.dur")]
WORKSPACE = "examples/workspace214"
WORKSPACE_TOOL = "tools/workspace/dur_workspace.py"
WORKSPACE_FILES = [WORKSPACE_TOOL, "docs/adr/0009-local-workspace-lock.md",
                   *(f"{WORKSPACE}/{p}" for p in (".gitattributes", "dur.workspace.json", "dur.lock",
                       "app/dur.project", "app/main.dur", "calc/dur.project", "calc/lib.dur",
                       "base/dur.project", "base/lib.dur"))]


def make_archive(path, sources, folder, executable):
    with ZipFile(path, "x", ZIP_DEFLATED) as z:
        for name, source in sorted(sources.items()):
            if source.is_symlink() or not source.is_file() or source.stat().st_size == 0:
                raise ValueError(f"invalid artifact input for {name}: {source}")
            entry = ZipInfo(f"{folder}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            mode = 0o755 if name == executable or name in ("dur", "dur.exe", f"{QEMU_PROBE}/run.sh", f"{QEMU_ARM_PROBE}/run.sh") else 0o644
            entry.external_attr = (stat.S_IFREG | mode) << 16
            entry.compress_type = ZIP_DEFLATED
            z.writestr(entry, source.read_bytes())


def extract(path, destination, expected):
    with ZipFile(path) as z:
        if len(z.infolist()) != len(expected) or set(z.namelist()) != expected or z.testzip():
            raise ValueError("invalid archive inventory or CRC")
        for entry in z.infolist():
            file = Path(z.extract(entry, destination))
            if os.name != "nt":
                file.chmod(stat.S_IMODE(entry.external_attr >> 16))


def verify_gradebook(folder, cli, work, env, sans):
    # Both the project and its driver come from the extracted archive.
    check([cli, "package", "check", folder / GRADEBOOK_215], work, sans, "OK")
    check([sys.executable, "-I", "-B", folder / GRADEBOOK_RUNNER_215, "--compiler", cli],
          work, env, '{"package_checks": 2, "passed": true, "runtime_cases": 46, "stable_release_verified": false}',
          timeout=600)


def test_extracted(folder, executable, work, vm_name=None, *, version=VERSION):
    cli = folder / executable
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR")}
    env["CARGO_NET_OFFLINE"] = "true"
    empty = work / "empty-tool-path"
    empty.mkdir()
    sans = {k: v for k, v in env.items()
            if k.upper() not in ("PATH", "CARGO", "RUSTC", "RUSTUP_HOME", "CARGO_HOME")}
    sans.update(PATH=str(empty), CARGO=str(empty / "cargo"), RUSTC=str(empty / "rustc"),
                CARGO_HOME=str(empty / "cargo-home"), RUSTUP_HOME=str(empty / "rustup-home"))
    check([cli, "--version"], work, sans, f"DUR Next {version}")
    check([cli, "--suite-version"], work, sans, version)
    check([cli, "check", folder / OWN], work, sans, "OK")
    check([cli, "check", folder / REBORROW], work, sans, "OK")
    check([cli, "check", folder / ENUMS], work, sans, "OK")
    check([cli, "check", folder / NESTED_LOANS], work, sans, "OK")
    if version in ("2.1.5", "2.1.5-dev"):
        for example in EXAMPLES_215:
            check([cli, "check", folder / example], work, sans, "OK")
            check([cli, "run", folder / example], work, env, "42", timeout=600)
        example = folder / SEPARATE_INTERFACE_215
        provider, consumer, expected_interface = (
            example / name for name in ("provider/math.dur", "consumer/main.dur", "expected.duri")
        )
        expected_text = "DUR-PURE-SCALAR-INTERFACE-1\nlib.math\nint answer int bool\n"
        emitted = run([cli, "emit-interface", provider], work, sans)
        if emitted.returncode or emitted.stderr or emitted.stdout != expected_text:
            raise ValueError(f"unexpected archive provider contract: {emitted!r}")
        supplied = work / "supplied.duri"
        supplied.write_bytes(emitted.stdout.encode("ascii"))
        check([cli, "verify-interface", provider, expected_interface], work, sans, "OK (provider interface verified)")
        check([cli, "check-with-interfaces", consumer, expected_interface, supplied], work, sans,
              "OK (interface check only)")
        incompatible_source = work / "incompatible-provider.dur"
        incompatible_source.write_bytes(
            b"module lib.math; pub pure int answer(bool enabled,int value){return value;}"
        )
        incompatible = run([cli, "emit-interface", incompatible_source], work, sans)
        if incompatible.returncode or incompatible.stderr or incompatible.stdout == expected_text:
            raise ValueError(f"could not independently compile an incompatible provider: {incompatible!r}")
        supplied.write_bytes(incompatible.stdout.encode("ascii"))
        rejected = run([cli, "check-with-interfaces", consumer, expected_interface, supplied], work, sans)
        if (rejected.returncode != 1 or rejected.stdout
                or "does not match expected interface" not in rejected.stderr):
            raise ValueError(f"archive accepted an incompatible provider: {rejected!r}")
        warehouse = folder / WAREHOUSE_215
        check([cli, "package", "check", warehouse], work, sans, "OK")
        for profile in ("debug", "speed"):
            output = work / f"warehouse-{profile}{'.exe' if os.name == 'nt' else ''}"
            built = run([cli, "package", "build", "--profile", profile, warehouse, output],
                        work, env, timeout=600)
            if built.returncode != 0 or not output.is_file():
                raise ValueError(f"warehouse {profile} build failed: {built!r}")
            built_output = run([output], work, sans)
            if built_output.returncode != 0 or built_output.stdout != "35\n" or built_output.stderr:
                raise ValueError(f"warehouse {profile} returned unexpected result: {built_output!r}")
        text_cli = folder / COUNT_TEXT_215
        check([cli, "package", "check", text_cli], work, sans, "OK")
        text_out = work / f"count-text{'.exe' if os.name == 'nt' else ''}"
        built = run([cli, "package", "build", "--profile", "speed", text_cli, text_out],
                    work, env, timeout=600)
        if built.returncode != 0 or not text_out.is_file():
            raise ValueError(f"archive text counter build failed: {built!r}")
        check([text_out, "bytes", "A🦀", "é"], work, sans, "7")
        check([text_out, "scalars", "A🦀", "é"], work, sans, "3")
    if version == "2.1.5-dev":
        verify_gradebook(folder, cli, work, env, sans)
        typed_text = folder / TYPED_TEXT_215
        check([cli, "check", typed_text], work, sans, "OK")
        check([cli, "run", typed_text], work, env, "42", timeout=600)
    check([cli, "check", folder / "examples/byte-loop-return214.dur"], work, sans, "OK")
    check([cli, "check", folder / "examples/scoped_traits/main.dur"], work, sans, "OK")
    check([cli, "package", "check", folder / PROJECT], work, sans, "OK")
    check([cli, "package", "check", folder / GAPS_PROJECT], work, sans, "OK")
    check([cli, "package", "check", folder / PROPAGATION_PROJECT], work, sans, "OK")
    check([cli, "package", "check", folder / BORROWED_BUFFER], work, sans, "OK")
    check([cli, "package", "check", folder / SCALAR_BORROWS], work, sans, "OK")
    check([cli, "package", "check-deterministic", folder / DETERMINISTIC_LEDGER], work, sans, "OK")
    check([cli, "check-json", folder / OWN], work, sans, '{"ok":true,"diagnostic":null}')
    bad = work / "rejected move.dur"
    bad.write_text(
        'int main() { own Bytes x = own_bytes(bytes_from_hex("2a")); '
        'own Bytes y = move x; ref Bytes r = ref x; '
        'return bytes_get(borrow_bytes(r), 0); }\n', encoding="utf-8")
    result = run([cli, "check-json", bad], work, sans)
    if result.returncode != 1:
        raise ValueError(f"expected source diagnostic, got {result.returncode}: {result.stderr!r}")
    report = json.loads(result.stdout)
    diagnostic = report.get("diagnostic") or {}
    code_and_message = f"{diagnostic.get('code', '')} {diagnostic.get('message', '')}"
    if report.get("ok") is not False or "DUR-O001" not in code_and_message:
        raise ValueError(f"expected a move diagnostic without a host toolchain: {report!r}")
    workspace = folder / WORKSPACE
    helper = folder / WORKSPACE_TOOL
    check([sys.executable, helper, "verify", workspace], work, sans, "verified")
    if version in ("2.1.5", "2.1.5-dev"):
        check([cli, "check", folder / "examples/c_word_abi215/words.dur"], work, sans, "OK")
        verify_extracted_lsp(folder, cli, work, sans)
        for tool in ("tools/lsp/dur_lsp.py", "tools/workspace/dur_resolve.py"):
            help_reply = run([sys.executable, folder / tool, "--help"], work, sans)
            if help_reply.returncode or help_reply.stderr or "usage:" not in help_reply.stdout:
                raise ValueError(f"extracted developer tool did not answer --help: {tool}")
        workspace_bundle = work / "workspace.zip"
        check([sys.executable, helper, "bundle", workspace, workspace_bundle], work, sans, "bundled")
        unpacked = work / "recreated workspace"
        with ZipFile(workspace_bundle) as bundle:
            members = set(bundle.namelist())
            expected_files = {name[len(WORKSPACE) + 1:] for name in WORKSPACE_FILES
                              if name.startswith(WORKSPACE + "/") and not name.endswith("/.gitattributes")}
            if len(bundle.infolist()) != len(expected_files) or members != expected_files or bundle.testzip():
                raise ValueError("unexpected offline workspace ZIP inventory")
            bundle.extractall(unpacked)
        check([sys.executable, helper, "verify", unpacked], work, sans, "verified")
        check([sys.executable, helper, "check", unpacked, "--compiler", cli], work, sans, "OK")
        pinned = work / "pinned native workspace.zip"
        compiler_pin = "sha256:" + hashlib.sha256(cli.read_bytes()).hexdigest()
        lock_pin = "sha256:" + hashlib.sha256((unpacked / "dur.lock").read_bytes()).hexdigest()
        pins = ("--compiler-pin", compiler_pin, "--lock-pin", lock_pin)
        compiled = run([sys.executable, helper, "build-pinned", unpacked, pinned, "--compiler", cli, *pins],
                       work, env, timeout=600)
        if compiled.returncode != 0 or compiled.stderr or not pinned.is_file():
            raise ValueError(f"pinned native workspace build failed: {compiled!r}")
        artifact_pin = "sha256:" + hashlib.sha256(pinned.read_bytes()).hexdigest()
        if compiled.stdout.strip() != artifact_pin:
            raise ValueError("pinned workspace build returned the wrong artifact pin")
        check([sys.executable, helper, "verify-build", unpacked, pinned, "--artifact-pin", artifact_pin, *pins],
              work, sans, "verified native artifact")
        program = "program.exe" if os.name == "nt" else "program"
        with ZipFile(pinned) as bundle:
            extracted = Path(bundle.extract(program, work))
            if os.name != "nt":
                extracted.chmod(0o700)
        check([extracted], work, sans, "214")
    check([sys.executable, helper, "check", workspace, "--compiler", cli], work, sans, "OK")
    check([sys.executable, helper, "run", workspace, "--compiler", cli], work, env, "214", timeout=600)
    check([cli, "check", folder / "examples/static214.dur"], work, sans, "OK")
    for source, expected in ((folder / OWN, "142"),
                             (folder / REBORROW, "142"),
                             (folder / ENUMS, "42"),
                             (folder / NESTED_LOANS, "42"),
                             (folder / "examples/scoped_traits/main.dur", "42"),
                             (folder / "examples/static214.dur", "42"),
                             (folder / "examples/inference_int.dur", "11")):
        check([cli, "run", source], work, env, expected, timeout=600)
    check([cli, "package", "run", folder / PROJECT], work, env, "141", timeout=600)
    check([cli, "package", "run", folder / BORROWED_BUFFER], work, env, "42", timeout=600)
    check([cli, "package", "run", folder / SCALAR_BORROWS], work, env, "42", timeout=600)
    check([cli, "package", "run-deterministic", folder / DETERMINISTIC_LEDGER], work, env, "4258", timeout=600)
    if vm_name:
        bytecode = work / "verified.durb"
        vm = folder / vm_name
        check([vm, "--suite-version"], work, sans, version)
        if version in ("2.1.5", "2.1.5-dev"):
            check([sys.executable, ROOT / "tools/release/protocol215.py", "--compiler", cli,
                   "--vm", vm, "--suite", version], work, sans,
                  json.dumps({"binaries": ["dur-next", "dur"], "schema": 1,
                              "stable_release_verified": False, "suite_version": version,
                              "verified_without_toolchain": True}, sort_keys=True))
        check([vm, "build", folder / LEGACY_SCALAR, bytecode], work, sans, "")
        check([vm, "verify", bytecode], work, sans, "OK")
        check([vm, "run", bytecode], work, sans, "42")
        flow = work / "flow.durb"
        check([vm, "build-flow", folder / PORTABLE_FLOW, flow], work, sans, "")
        check([vm, "verify", flow], work, sans, "OK")
        check([vm, "run", flow], work, sans, "40")
        loop = work / "metered-loop.durb"
        check([vm, "build-loop", folder / PORTABLE_LOOP, loop], work, sans, "")
        check([vm, "verify", loop], work, sans, "OK")
        check([vm, "run", loop], work, sans, "42")
        txn, snapshot, published = (work / name for name in ("transaction.durb", "before.d3s", "after.d3s"))
        txn.write_bytes(bytes.fromhex(
            "445552330300000007000000000102000000000000002a0000000001000000080100000002000000"
            "07010000002b00000000040000000800000000050000000700000000060700000000"
        ))
        before = b"D3S1" + struct.pack("<Iqqq", 3, 10, -5, (1 << 63) - 1)
        after = b"D3S1" + struct.pack("<Iqqq", 3, 30, 20, (1 << 63) - 1)
        snapshot.write_bytes(before)
        committed = run([vm, "run-dur3-v1", txn, snapshot, published, "--fuel", "9"], work, sans)
        if (committed.returncode != 0 or committed.stderr
                or json.loads(committed.stdout) != {"profile": "dur3-transaction-v1", "outcome": "committed",
                                                    "value": 30, "fuel_used": 9}
                or published.read_bytes() != after or snapshot.read_bytes() != before):
            raise ValueError(f"unexpected DUR3 publication: {committed!r}")
        absent = work / "not-committed.d3s"
        rolled_back = run([vm, "run-dur3-v1", txn, snapshot, absent, "--fuel", "8"], work, sans)
        if (rolled_back.returncode != 0 or rolled_back.stderr or os.path.lexists(absent)
                or json.loads(rolled_back.stdout) != {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                                      "trap": 1, "pc": 8, "offset": 68, "fuel_used": 8}
                or snapshot.read_bytes() != before):
            raise ValueError(f"unexpected DUR3 rollback: {rolled_back!r}")

        checked = run([vm, "run-dur2-v1", loop, "--fuel", "239"], work, sans)
        evidence = {"profile": "dur2-integer-v1", "outcome": "returned", "value": 42, "fuel_used": 239}
        if checked.returncode != 0 or checked.stderr or json.loads(checked.stdout) != evidence:
            raise ValueError(f"unexpected DUR2 metered outcome: {checked!r}")

        def wire(magic, rows):
            return magic + struct.pack("<I", len(rows)) + b"".join(
                struct.pack("<" + "Q" * len(row), *row) for row in rows
            )

        initial, batch, out = (work / name for name in ("input.dls", "payment.dlt", "next.dls"))
        previous = wire(b"DLS1", [(1, 42, 0), (2, 0, 0)])
        initial.write_bytes(previous)
        batch.write_bytes(wire(b"DLT1", [(1, 2, 0, 42)]))
        check([vm, "ledger-replay", initial, batch, out], work, sans, "OK")
        if initial.read_bytes() != previous or out.read_bytes() != wire(b"DLS1", [(1, 0, 1), (2, 42, 0)]):
            raise ValueError("canonical ledger snapshot mismatch")
        rejected_out = work / "not-committed.dls"
        batch.write_bytes(wire(b"DLT1", [(1, 2, 0, 42), (1, 2, 1, 1)]))
        rejected = run([vm, "ledger-replay", initial, batch, rejected_out], work, sans)
        if (rejected.returncode != 1 or rejected.stdout or rejected.stderr.strip() != "DUR: ledger error 8 tx=1"
                or os.path.lexists(rejected_out) or initial.read_bytes() != previous):
            raise ValueError("ledger rollback or rejection receipt mismatch")


        contract = folder / TRANSACTION_SOURCE / "contract.dur"
        code = work / "compiled-source.durb"
        initial = work / "source-initial.d3s"
        next_state = work / "source-next.d3s"
        check([vm, "check-transaction", contract], work, sans, "OK")
        check([vm, "build-transaction", contract, code], work, sans, "")
        check([vm, "make-dur3-state", initial, "40", "2"], work, sans, "OK")
        check([vm, "run-dur3-v1", code, initial, next_state, "--fuel", "6"], work, sans,
              '{"profile":"dur3-transaction-v1","outcome":"committed","value":42,"fuel_used":6}')
        check([vm, "inspect-dur3-state", next_state], work, sans,
              '{"profile":"dur3-transaction-v1","slots":["42","2"]}')
        check([vm, "inspect-dur3-state", initial], work, sans,
              '{"profile":"dur3-transaction-v1","slots":["40","2"]}')

        if version in ("2.1.5", "2.1.5-dev"):
            args_state, args_ro, args_out, args_absent, empty_state = (
                work / name for name in ("args-state.d3s", "args-readonly.d3s", "args-result.d3s",
                                         "args-must-not-exist.d3s", "args-empty-state.d3s")
            )
            state_bytes = b"D3S1" + struct.pack("<Iq", 1, 40)
            argument_bytes = b"D3S1" + struct.pack("<Iq", 1, 2)
            args_state.write_bytes(state_bytes)
            args_ro.write_bytes(argument_bytes)
            empty_state.write_bytes(b"D3S1" + struct.pack("<I", 0))
            check([vm, "run-dur3-args-v1", code, args_state, args_ro, args_out, "--fuel", "6"], work, sans,
                  '{"profile":"dur3-args-v1","outcome":"committed","value":"42","fuel_used":6}')
            if args_out.read_bytes() != b"D3S1" + struct.pack("<Iq", 1, 42):
                raise ValueError("archive readonly argument output leaked the invocation suffix")
            check([vm, "run-dur3-args-v1", code, args_state, args_ro, args_absent, "--fuel", "5"], work, sans,
                  '{"profile":"dur3-args-v1","outcome":"rolled_back","trap":1,"pc":5,"offset":41,"fuel_used":5}')
            rejected_args = run([vm, "run-dur3-args-v1", code, empty_state, initial, args_absent,
                                 "--fuel", "0"], work, sans)
            if (rejected_args.returncode != 1 or rejected_args.stdout
                    or rejected_args.stderr.strip() != "DUR: read-only DUR3 argument slot 0 written at instruction 3, byte 27"
                    or os.path.lexists(args_absent) or args_state.read_bytes() != state_bytes
                    or args_ro.read_bytes() != argument_bytes):
                raise ValueError("archive readonly guard or atomic state rollback failed")

            batch, final, doomed, never = (
                work / name for name in ("source-batch.d3b", "batch-final.d3s",
                                         "source-doomed.d3b", "batch-must-not-exist.d3s")
            )
            check([vm, "make-dur3-batch", batch, "6", code, "6", code], work, sans, "OK")
            step = struct.pack("<II", 6, code.stat().st_size) + code.read_bytes()
            if batch.read_bytes() != b"D3B1" + struct.pack("<I", 2) + step + step:
                raise ValueError("unexpected archive D3B1 framing")
            check([vm, "run-dur3-batch", batch, initial, final], work, sans,
                  '{"profile":"dur3-batch-v1","outcome":"committed","steps":2,"value":"44","fuel_used":12}')
            if final.read_bytes() != b"D3S1" + struct.pack("<Iqq", 2, 44, 2):
                raise ValueError("unexpected archive batch commit bytes")
            check([vm, "make-dur3-batch", doomed, "6", code, "0", code], work, sans, "OK")
            check([vm, "run-dur3-batch", doomed, initial, never], work, sans,
                  '{"profile":"dur3-batch-v1","outcome":"rolled_back","step":1,"trap":1,"pc":0,"offset":8,"fuel_used":6}')
            if os.path.lexists(never) or initial.read_bytes() != b"D3S1" + struct.pack("<Iqq", 2, 40, 2):
                raise ValueError("archive batch rollback published state or changed the input")

            split_final = work / "batch-split-final.d3s"
            split_absent = work / "batch-split-must-not-exist.d3s"
            check([vm, "run-dur3-batch-args-v1", batch, args_state, args_ro, split_final], work, sans,
                  '{"profile":"dur3-batch-args-v1","outcome":"committed","steps":2,"value":"44","fuel_used":12}')
            if split_final.read_bytes() != b"D3S1" + struct.pack("<Iq", 1, 44):
                raise ValueError("archive readonly batch output included arguments or changed the state")
            check([vm, "run-dur3-batch-args-v1", doomed, args_state, args_ro, split_absent], work, sans,
                  '{"profile":"dur3-batch-args-v1","outcome":"rolled_back","step":1,"trap":1,"pc":0,"offset":8,"fuel_used":6}')
            if (os.path.lexists(split_absent) or args_state.read_bytes() != state_bytes
                    or args_ro.read_bytes() != argument_bytes):
                raise ValueError("archive readonly batch rollback published output or changed inputs")


def package(variant, binary, vm_binary=None, *, version=VERSION):
    if version not in (*DEV_VERSIONS, *STABLE_VERSIONS) or (version in STABLE_VERSIONS and vm_binary is None):
        raise ValueError("unknown package version or missing stable VM")
    if host_variant() != variant:
        raise ValueError(f"cannot package {host_variant()} executable as {variant}")
    executable = "dur-next.exe" if os.name == "nt" else "dur-next"
    sources = {executable: binary, "LICENSE.txt": ROOT / "LICENSE",
               "README-RU.md": ROOT / "tools/next/README-214-ZIP-RU.md", GUIDE: ROOT / GUIDE,
               "docs/stability-gates-2.1.4.json": ROOT / "docs/stability-gates-2.1.4.json",
               "tools/perf/README.md": ROOT / "tools/perf/README.md",
               **{name: ROOT / name for name in EXAMPLES + WORKSPACE_FILES + GAPS_FILES + PROPAGATION_FILES + BORROWED_BUFFER_FILES + SCALAR_BORROW_FILES + LEDGER_FILES + FREESTANDING_FILES + QEMU_FILES + QEMU_ARM_FILES + TRANSACTION_SOURCE_FILES + [
                   "docs/adr/0010-scalar-static-trait-methods.md",
                   "docs/adr/0011-native-byte-loans.md", "docs/adr/0012-native-build-profiles.md",
                   "docs/adr/0013-scalar-trait-defaults.md",
                   "docs/adr/0014-tagged-enums-and-exhaustive-match.md",
                   "docs/adr/0015-scalar-c-abi-v1.md", "docs/adr/0016-text-scalars.md",
                   "docs/adr/0017-deterministic-scalar-check.md",
                   "docs/adr/0018-explicit-borrowed-byte-returns.md",
                   "docs/adr/0019-standard-option-result.md",
                   "docs/adr/0020-scoped-function-modules.md",
                   "docs/adr/0021-scoped-data-types.md",
                   "docs/adr/0022-parametric-standard-sum-types.md",
                   "docs/adr/0023-dur1-bounded-control-flow.md",
                   "docs/adr/0024-standard-postfix-propagation.md",
                   "docs/adr/0025-exclusive-byte-return-loans.md",
                   "docs/adr/0026-scoped-traits.md",
                   "docs/adr/0027-named-scalar-borrows.md",
                   "docs/adr/0028-whole-place-borrow-return-lowering.md",
                   "docs/adr/0029-freestanding-scalar-object.md",
                   "docs/adr/0030-dur2-metered-loops.md",
                   "docs/adr/0031-checked-deterministic-native-build.md",
                   "docs/adr/0032-dur2-integer-v1-profile.md",
                   "docs/adr/0033-canonical-transfer-ledger.md",
                   "docs/adr/0034-dur3-transactional-slots-v1.md",
                   "docs/adr/0035-qemu-multiboot-probe.md",
                   "docs/adr/0037-native-scalar-flow-verifier.md",
                   "docs/adr/0038-dur3-transaction-source.md",
                   "docs/adr/0039-scalar-record-field-loans.md",
                   "docs/adr/0040-aarch64-freestanding-scalar.md",
                   "docs/adr/0041-verified-scalar-native-emission.md",
                   "docs/adr/0043-nested-record-places.md",
                   "docs/DUR-2.1.4-EVIDENCE-MAP-RU.md",
                   "docs/specification/DUR-TRANSACTION-V1-vectors.json",
                   "docs/specification/DUR-TRANSACTION-V1-vectors.md",
                   "examples/dur3_transaction.py",
                   "docs/DUR-CONSENSUS-V1-RU.md",
                   "docs/specification/DUR-CONSENSUS-V1-vectors.json",
                   "docs/DUR-2.1.4-CRITICAL-RU.md",
                   "docs/evidence/DUR-2.1.4-dev-input-limits.md",
                   "docs/specification/DUR0-legacy-bytecode.md", "docs/CHECK-JSON.md",
                   "docs/DUR-2.1.4-STABLE-PREFLIGHT.md",
                   "docs/evidence/DUR-2.1.4-dev-b247358-hosts.md"]}}
    if version in ("2.1.5", "2.1.5-dev"):
        sources["README-RU.md"] = ROOT / "tools/next/README-215-ZIP-RU.md"
        sources["docs/stability-gates-2.1.5.json"] = ROOT / "docs/stability-gates-2.1.5.json"
        sources["docs/DUR-2.1.5-READINESS-RU.md"] = ROOT / "docs/DUR-2.1.5-READINESS-RU.md"
        for name in (*EXAMPLES_215, *WAREHOUSE_215_FILES, *COUNT_TEXT_215_FILES, *SEPARATE_INTERFACE_215_FILES, "docs/adr/0044-scalar-trait-associated-types.md",
                     "docs/adr/0045-ownership-diagnostic-ranges.md",
                     "docs/adr/0046-signed-minimum-literal.md",
                     "docs/adr/0047-concrete-generic-records.md",
                     "docs/adr/0048-deferred-byte-owner-initialization.md",
                     "docs/adr/0050-qemu-aarch64-virtual-timer.md",
                     "docs/adr/0052-offline-workspace-bundle.md",
                     "docs/adr/0053-concrete-generic-enums.md",
                     "docs/adr/0054-owned-byte-record-field-moves.md",
                     "docs/adr/0055-c-abi-layout-manifest.md",
                     "docs/adr/0056-cli-protocol-discovery.md",
                     "docs/adr/0057-local-affine-record-transfers.md",
                     "docs/adr/0058-transitive-pure-functions.md",
                     "docs/adr/0060-pinned-offline-package-sources.md",
                     "docs/adr/0061-hosted-record-abi.md",
                     "docs/adr/0064-scalar-verifier-budget.md",
                     "docs/adr/0065-nested-affine-byte-places.md",
                     "docs/adr/0066-intersection-bounds-and-supertraits.md",
                     "docs/adr/0068-canonical-int64-decimal-text.md",
                     "docs/adr/0069-shared-scalar-native-ir.md",
                     "docs/adr/0074-wire-migration-check.md",
                     "docs/specification/DUR-2.1.5-scoped-modules.md",
                     "docs/adr/0072-pinned-native-workspace-artifacts.md",
                     "docs/adr/0078-locked-package-import-edges.md",
                     "docs/adr/0082-d3b1-atomic-transaction-batches.md",
                     "docs/adr/0093-borrowed-scalar-trait-receivers.md",
                     "docs/adr/0102-shared-record-projection-lifetimes.md",
                     "docs/adr/0111-dur3-readonly-argument-abi.md",
                     "docs/adr/0116-dur3-batch-readonly-arguments.md",
                     "docs/adr/0086-separate-scalar-module-interfaces.md",
                     "docs/adr/0090-separate-linux-provider-objects.md",
                     "docs/adr/0095-dur-provider-native-consumers.md",
                     "docs/adr/0100-pinned-multi-provider-dur-linking.md",
                     "docs/adr/0105-aarch64-gnu-provider-linking.md",
                     "docs/adr/0110-native-aarch64-provider-ci.md",
                     "docs/adr/0115-apple-silicon-provider-objects.md",
                     "docs/adr/0120-intel-macos-provider-objects.md",
                     "docs/adr/0125-windows-coff-provider-objects.md",
                     "docs/adr/0179-entry-buffer-diagnostic-overlay.md",
                     "docs/adr/0182-prune-impossible-offline-resolver-branches.md",
                     "docs/adr/0184-structured-deterministic-profile-diagnostics.md",
                     "docs/adr/0185-hosted-c-word-abi.md",
                     "docs/adr/0148-local-check-syntax-session.md",
                     "docs/adr/0186-exhaustive-boolean-match.md",
                     "docs/adr/0187-exact-integer-widths-in-local-ranges.md",
                     "docs/adr/0188-bounded-typed-vector-prefixes.md",
                     "docs/adr/0189-structured-type-error-primary-ranges.md",
                     "docs/adr/0195-bounded-process-arguments.md",
                     "docs/adr/0196-recoverable-hosted-json.md",
                     "docs/specification/DUR-2.1.5-ordinary-control.ebnf",
                     "tools/lsp/dur_lsp.py",
                     "tools/workspace/dur_resolve.py",
                     "examples/c_word_abi215/words.dur",
                     "examples/c_word_abi215/harness.c",
                     "tools/workspace/dur_provider.py",
                     "examples/separate_provider215/math.dur",
                     "examples/separate_provider215/main.dur",
                     "examples/separate_provider215/main-many.dur",
                     "examples/separate_provider215/scale.dur",
                     "examples/separate_provider215/scale.duri",
                     "examples/separate_provider215/math.duri",
                     "examples/separate_provider215/harness.c",
                     "docs/specification/DUR-2.1.5-generic-enums.md",
                     "docs/specification/DUR-2.1.5-scalar-core.md",
                     "docs/specification/DUR-2.1.5-scalar-core.ebnf",
                     "docs/specification/DUR-2.1.5-named-ownership.md"):
            sources[name] = ROOT / name
    if version == "2.1.5-dev":
        for name in DEV_215_FILES:
            sources[name] = ROOT / name
    if version in STABLE_VERSIONS:
        stable_rules = f"docs/specification/DUR-{version}-stable-rules.json"
        sources[stable_rules] = ROOT / stable_rules
        suffix = version.replace(".", "")
        sources["README-RU.md"] = ROOT / f"tools/next/README-{suffix}-STABLE-RU.md"
    vm_name = ("dur.exe" if os.name == "nt" else "dur") if vm_binary else None
    if vm_name:
        sources[vm_name] = vm_binary
    folder = f"DUR-Next-{version}-{variant}"
    output = ROOT / "dist-next" / f"{folder}.zip"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage214-", dir=output.parent) as tmp:
        stage = Path(tmp).resolve()
        pending = stage / output.name
        make_archive(pending, sources, folder, executable)
        extract(pending, stage / "extract", {f"{folder}/{name}" for name in sources})
        work = stage / "foreign cwd"
        work.mkdir()
        test_extracted(stage / "extract" / folder, executable, work, vm_name, version=version)
        # Reproducible packaging for the same inputs; **not** a reproducible build claim.
        digest = hashlib.sha256(pending.read_bytes()).hexdigest()
        sums = stage / (output.name + ".sha256")
        sums.write_bytes(f"{digest}  {output.name}\n".encode("ascii"))
        os.replace(pending, output)
        os.replace(sums, output.with_suffix(".zip.sha256"))
    label = "development ZIP" if version in DEV_VERSIONS else "stable-candidate ZIP (not published)"
    print(f"Verified extracted {label}: {output.name} SHA-256={digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=VARIANTS)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--vm", type=Path, help="include and test the legacy DUR0 tool")
    parser.add_argument("--version", default=VERSION, choices=DEV_VERSIONS + STABLE_VERSIONS)
    args = parser.parse_args()
    if args.version in STABLE_VERSIONS:
        parser.error("stable-candidate packaging must use the exact-candidate verifier")
    package(args.variant, args.binary, args.vm, version=args.version)
