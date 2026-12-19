#!/usr/bin/env python3
"""Exercise real C caller and portable VM CLI with a pinned, partial DUR profile."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import spec214

C_SOURCE = """int quotient(int a, int b) { return a / b; }
bool positive(int n) { return n > 0; }
bool toggle(bool b) { return !b; }
"""
C_CALLER = """#include "dur_abi_v1_spec.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
int main(void) {
    dur_abi_v1_result value = dur_abi_v1_spec_quotient(85, 2);
    assert(value.status == 0 && value.value == 42);
    value = dur_abi_v1_spec_quotient(1, 0);
    assert(value.status == 1);
    /* A trap returns to C; it must not end the process or poison future calls. */
    value = dur_abi_v1_spec_quotient(-85, 2);
    assert(value.status == 0 && value.value == -42);
    value = dur_abi_v1_spec_positive(-1);
    assert(value.status == 0 && value.value == 0);
    value = dur_abi_v1_spec_toggle(0);
    assert(value.status == 0 && value.value == 1);
    value = dur_abi_v1_spec_toggle(2);
    assert(value.status == 3);
    puts("C ABI contracts verified");
    return 0;
}
"""


def must_fail(out, expected, op):
    spec214.demand(out.returncode == 1 and not out.stdout and out.stderr,
                   f"expected ordinary {op} failure, got {out.returncode}: {out.stdout[:250]!r} {out.stderr[:350]!r}")
    spec214.demand(any(token in out.stderr.casefold() for token in expected),
                   f"{op} rejected for the wrong reason: {out.stderr[:400]}")


def c_toolchain(system, machine):
    if system == "Linux" and machine == "x86_64":
        return ["cc"], None
    if system == "Darwin":
        arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86_64"}.get(machine)
        if arch is not None:
            return ["xcrun", "--sdk", "macosx", "clang", "-arch", arch], arch
    raise ValueError(f"C ABI evidence lane does not support {system} {machine}")


def supported_abi(root, tool, env):
    src = root / "functions.dur"
    src.write_text(C_SOURCE, encoding="utf-8")
    out = root / "c-result"
    spec214.success(spec214.invoke([tool, "build-c", "--profile", "speed", src, "spec", out],
                                   root, env, 180), "build-c")
    header = out / "dur_abi_v1_spec.h"
    archive = out / "libdur_abi_v1_spec.a"
    response = out / "dur_abi_v1_spec.link.rsp"
    spec214.demand(all(path.is_file() for path in (header, archive, response)),
                   "build-c did not provide the documented header, archive and response file")
    command, arch = c_toolchain(platform.system(), platform.machine())
    if arch is not None:
        archs = spec214.invoke(["xcrun", "lipo", "-archs", archive], root, env, 20)
        spec214.success(archs, "inspect archive architecture")
        spec214.demand(archs.stdout.split() == [arch], f"expected archive architecture {arch}, got {archs.stdout!r}")
    caller = root / "caller.c"
    caller.write_text(C_CALLER, encoding="utf-8")
    exe = root / "caller"
    spec214.success(spec214.invoke([*command, "-std=c11", "-Wall", "-Wextra", "-Werror",
                                   "-I", out, caller, archive, f"@{response}", "-o", exe],
                                  root, env), "compile/link C caller")
    spec214.check_runtime(spec214.invoke([exe], root, env, 10), "C ABI contracts verified", None)


def unsupported_abi(root, tool, env):
    src = root / "floats.dur"
    src.write_text("float64 identity(float64 n) { return n; }\n", encoding="utf-8")
    out = root / "excluded"
    must_fail(spec214.invoke([tool, "build-c", src, "excluded", out], root, env, 20),
              ("does not support exports other than int/int64 and bool",), "C ABI type")
    spec214.demand(not out.exists(), "rejected build unexpectedly published artifacts")


FREESTANDING_TARGET = "x86_64-unknown-none"
FREESTANDING_SOURCE = "int add(int a, int b) { return a + b; }"
FREESTANDING_START = """
.section .text
.globl _start
.type _start, @function
_start:
    andq $-16, %rsp
    call check_dur_value
    movl %eax, %edi
    movl $60, %eax
    syscall
.size _start, .-_start
.section .note.GNU-stack,"",@progbits
"""
# Only this Linux-host smoke-test shim uses the host's exit syscall.
# The DUR object is independently inspected for unresolved dependencies.
FREESTANDING_CALLER = """
#include "dur_freestanding_v1_spec.h"
int check_dur_value(void) {
    dur_freestanding_v1_result good = dur_freestanding_v1_spec_add(40, 2);
    dur_freestanding_v1_result bad = dur_freestanding_v1_spec_add(INT64_MAX, 1);
    return good.status == DUR_FREESTANDING_V1_OK && good.value == 42
        && bad.status == DUR_FREESTANDING_V1_ARITHMETIC ? 0 : 1;
}
"""


def freestanding_command(tool, target, src, dest):
    return [tool, "build-freestanding", "--target", target, src, "spec", dest]


def freestanding_reject(root, tool, env, code, target, expected):
    src, dest = root / "unsupported.dur", root / "no-output"
    src.write_text(code, encoding="utf-8")
    must_fail(spec214.invoke(freestanding_command(tool, target, src, dest), root, env, 35),
              expected, "freestanding admission")
    spec214.demand(not dest.exists(), "rejected build published artifacts")


def freestanding_object(root, tool, env):
    src, dest = root / "input.dur", root / "object"
    src.write_text(FREESTANDING_SOURCE, encoding="utf-8")
    spec214.success(spec214.invoke(freestanding_command(tool, FREESTANDING_TARGET, src, dest), root, env, 180),
                    "build freestanding object")
    target_object = dest / "dur_freestanding_v1_spec.o"
    target_header = dest / "dur_freestanding_v1_spec.h"
    spec214.demand(target_header.is_file() and target_object.is_file(),
                   "expected the generated freestanding header and ELF object")
    info = spec214.invoke(["readelf", "--wide", "-h", target_object], root, env, 20)
    spec214.success(info, "inspect freestanding ELF")
    for marker in ("ELF64", "REL (Relocatable file)", "Advanced Micro Devices X86-64"):
        spec214.demand(marker in info.stdout, f"wrong freestanding ELF metadata: no {marker}")
    sym = spec214.invoke(["readelf", "--wide", "-Ws", target_object], root, env, 20)
    spec214.success(sym, "inspect freestanding symbols")
    spec214.demand("dur_freestanding_v1_spec_add" in sym.stdout, "expected a generated exported ABI symbol")
    for line in sym.stdout.splitlines():
        # The reserved index 0 has UND but no name.
        words = line.split()
        spec214.demand(not (len(words) > 7 and words[6] == "UND"),
                       "unexpected external dependency in freestanding object: " + line.strip())
    caller, start = root / "caller.c", root / "start.S"
    caller.write_text(FREESTANDING_CALLER, encoding="utf-8")
    start.write_text(FREESTANDING_START, encoding="utf-8")
    caller_o, start_o, out = root / "caller.o", root / "start.o", root / "elf-smoke"
    spec214.success(spec214.invoke(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                                   "-ffreestanding", "-fno-stack-protector", "-fno-pie", "-I", dest,
                                   "-c", caller, "-o", caller_o], root, env), "compile freestanding C caller")
    spec214.success(spec214.invoke(["cc", "-c", start, "-o", start_o], root, env), "assemble entry shim")
    spec214.success(spec214.invoke(["ld", "--no-undefined", "-static", "-e", "_start",
                                   start_o, caller_o, target_object, "-o", out], root, env), "link without CRT")
    linked = spec214.invoke(["readelf", "--wide", "-l", out], root, env, 20)
    spec214.success(linked, "inspect linked ELF program headers")
    spec214.demand("INTERP" not in linked.stdout and "DYNAMIC" not in linked.stdout,
                   "no-CRT proof unexpectedly produced a dynamically linked file")
    run = spec214.invoke([out], root, env, 10)
    spec214.demand(run.returncode == 0 and not run.stdout and not run.stderr,
                   f"freestanding host smoke test did not observe 42: exit={run.returncode}")


def compile_vm(root, tool, env, code, name):
    src, artifact = root / (name + ".dur"), root / (name + ".durb")
    src.write_text(code, encoding="utf-8")
    spec214.success(spec214.invoke([tool, "build", src, artifact], root, env, 20), "DVM compile")
    spec214.demand(artifact.is_file(), "DVM build produced no file")
    return artifact


def verify_vm(root, tool, env, artifact):
    spec214.check_runtime(spec214.invoke([tool, "verify", artifact], root, env, 10), "OK", None)


def compiled_vm(root, tool, env):
    program = compile_vm(root, tool, env, "int main() { int x = 6; return x * 7; }", "valid")
    verify_vm(root, tool, env, program)
    spec214.check_runtime(spec214.invoke([tool, "run", program], root, env, 10), "42", None)


def malformed_vm(root, tool, env, kind):
    if kind == "canonical":
        program = compile_vm(root, tool, env, "int main() { return 42; }", "canonical")
        raw = program.read_bytes() + b"\x00"
        expected = ("trailing bytecode",)
    else:
        # A copy operation reads an uninitialized register; the verifier must
        # report the ordinary structural error without reaching execution.
        raw = b"DUR0\x02\x00\x00\x00\x00\x00"
        expected = ("invalid register",)
    bad = root / "invalid.durb"
    bad.write_bytes(raw)
    for op in ("verify", "run"):
        must_fail(spec214.invoke([tool, op, bad], root, env, 10), expected, op)


def trap_vm(root, tool, env):
    program = compile_vm(root, tool, env, "int main() { return 1 / 0; }", "trap")
    verify_vm(root, tool, env, program)
    must_fail(spec214.invoke([tool, "run", program], root, env, 10), ("arithmetic trap",), "VM runtime")


FLOW_CASES = (
    ("nested-false-then-true",
     "int main() { int x = 5; if (x - 5) { return 1 / 0; } else { if (x) { return x * 8; } else { return 3; } } }",
     "40"),
    ("nested-true-then-false",
     "int main() { int x = -6; if (x) { if (x + 6) { return 1 / 0; } else { return 18; } } else { return 3; } }",
     "18"),
)


def flow_sources(root, tool, env, code, expected, malformed=False):
    src, vm = root / "flow.dur", root / "flow.durb"
    src.write_text(code, encoding="utf-8")
    spec214.check_runtime(spec214.invoke([tool, "check-flow", src], root, env, 10), "OK", None)
    spec214.success(spec214.invoke([tool, "build-flow", src, vm], root, env, 20), "DVM control-flow compile")
    raw = vm.read_bytes()
    spec214.demand(raw.startswith(b"DUR1"), "branching build must emit separate DUR1 bytecode")
    if malformed:
        vm.write_bytes(raw + b"\x00")
        for op in ("verify", "run"):
            must_fail(spec214.invoke([tool, op, vm], root, env, 10), ("trailing",), op)
    else:
        verify_vm(root, tool, env, vm)
        spec214.check_runtime(spec214.invoke([tool, "run", vm], root, env, 10), expected, None)


def flow_source_error(root, tool, env, code, expected):
    src, vm = root / "flow.dur", root / "flow.durb"
    src.write_text(code, encoding="utf-8")
    for args in (["check-flow", src], ["build-flow", src, vm]):
        must_fail(spec214.invoke([tool, *args], root, env, 15), expected, str(args[0]))
    spec214.demand(not vm.exists(), "rejected flow program published bytecode")


LOOP_SOURCE = (
    "int main() { mut int i = 21; mut int total = 0; "
    "while (i) { total = total + 2; i = i - 1; } return total; }"
)
LOOP_FUEL_TRAP = "fuel exhausted"


def loop_build(root, tool, env, code, stem):
    src, vm = root / (stem + ".dur"), root / (stem + ".durb")
    src.write_text(code, encoding="utf-8")
    spec214.check_runtime(spec214.invoke([tool, "check-loop", src], root, env, 10), "OK", None)
    spec214.success(spec214.invoke([tool, "build-loop", src, vm], root, env, 20), "DVM loop compile")
    spec214.demand(vm.read_bytes().startswith(b"DUR2"), "loop build did not emit distinct DUR2 wire")
    verify_vm(root, tool, env, vm)
    return vm


def loop_success(root, tool, env):
    vm = loop_build(root, tool, env, LOOP_SOURCE, "summation")
    repeat = loop_build(root, tool, env, LOOP_SOURCE, "repeat")
    spec214.demand(vm.read_bytes() == repeat.read_bytes(), "same source did not produce identical DUR2 bytes")
    spec214.check_runtime(spec214.invoke([tool, "run", vm], root, env, 10), "42", None)
    must_fail(spec214.invoke([tool, "run", vm, "--fuel", "8"], root, env, 10),
              (LOOP_FUEL_TRAP,), "DVM finite fuel")


def loop_fuel_boundary(root, tool, env):
    vm = loop_build(root, tool, env, "int main() { return 42; }", "literal")
    must_fail(spec214.invoke([tool, "run", vm, "--fuel", "1"], root, env, 10),
              (LOOP_FUEL_TRAP,), "DVM fuel before return")
    spec214.check_runtime(spec214.invoke([tool, "run", vm, "--fuel", "2"], root, env, 10), "42", None)


def loop_nonterminating(root, tool, env):
    vm = loop_build(root, tool, env, "int main() { mut int i = 1; while (i) { i = 1; } return i; }", "infinite")
    must_fail(spec214.invoke([tool, "run", vm, "--fuel", "50"], root, env, 10),
              (LOOP_FUEL_TRAP,), "DVM nonterminating loop")


def loop_uninitialized_slot(root, tool, env):
    # Independent DUR2 wire fixture: one path jumps around the first write.
    # Structural validation must not guess runtime branch truthiness.
    vm = root / "uninitialized.durb"
    vm.write_bytes(bytes.fromhex(
        "44555232 01000000 "   # DUR2, one slot
        "01 0100000000000000 " # 0: r0 = 1
        "04 00000000 03000000 " # 1: if r0 == 0 jump to ordinal 3
        "08 00000000 00000000 " # 2: slot 0 = r0
        "07 00000000 "         # 3: r3 = slot 0 (not initialized on all paths)
        "06 03000000 00"       # 4: return r3; sentinel
    ))
    for op in ("verify", "run"):
        must_fail(spec214.invoke([tool, op, vm], root, env, 10),
                  ("uninitialized", "not initialized", "invalid slot"), "DVM slot definite initialization")


def deterministic_case(root, tool, env, code, rejected=None):
    src = root / "deterministic.dur"
    src.write_text(code, encoding="utf-8")
    empty_path = root / "empty"
    empty_path.mkdir()
    out = spec214.invoke([tool, "check-deterministic", src], root, {**env, "PATH": str(empty_path)}, 20)
    if rejected is None:
        spec214.check_runtime(out, "OK", None)
    else:
        must_fail(out, (rejected,), "deterministic subset")


DETERMINISTIC_CASES = (
    ("plain-integer-bool",
     "int calculate(int n) { if (n > 1) { return calculate(n - 1) + n; } return n; } "
     "int main() { bool ok = calculate(4) == 10; if (ok) { return 42; } return 0; }", None),
    ("reject-host-even-through-hidden-helper",
     'int indirect() { return print_text("must not execute"); } '
     'int main() { if (false) { return indirect(); } return 42; }',
     "host/runtime call 'print_text' is not allowed"),
    ("reject-float-literal",
     "int main() { if (0.25 < 0.5) { return 42; } return 0; }",
     "float literals are not allowed"),
)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler", type=Path, help="DUR Next binary for C ABI cases on Linux x64 or macOS")
    cli.add_argument("--vm", type=Path, help="legacy DUR binary for portable bytecode cases")
    cli.add_argument("--deterministic-compiler", type=Path, help="DUR Next binary for opt-in deterministic subset cases")
    cli.add_argument("--freestanding-compiler", type=Path, help="DUR Next binary for Linux x86_64 no-CRT proof")
    cli.add_argument("--suite", choices=("2.1.4-dev", "2.1.5-dev"), default="2.1.4-dev")
    opt = cli.parse_args(argv)
    target = "DUR Next " + opt.suite
    if not (opt.compiler or opt.vm or opt.deterministic_compiler or opt.freestanding_compiler):
        cli.error("specify at least one compiler or VM evidence lane")
    try:
        cases = []
        env = os.environ.copy()
        env["CARGO_NET_OFFLINE"] = "true"
        env["LC_ALL"] = "C"
        for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur214-platform-") as name:
            root = Path(name)
            if opt.compiler:
                c_toolchain(platform.system(), platform.machine())
                tool = opt.compiler.resolve(strict=True)
                spec214.check_runtime(spec214.invoke([tool, "--version"], root, env, 10), target, None)
                cases += [
                    ("ABI-C-SCALAR", "verified-external-c-caller", tool, supported_abi),
                    ("ABI-C-SCALAR", "unsupported-float-interface", tool, unsupported_abi),
                ]
            if opt.vm:
                tool = opt.vm.resolve(strict=True)
                cases += [
                    ("VM-STRUCTURE", "build-verify-run", tool, compiled_vm),
                    ("VM-STRUCTURE", "reject-trailing-byte", tool,
                     lambda p, t, e: malformed_vm(p, t, e, "canonical")),
                    ("VM-STRUCTURE", "reject-uninitialized-register", tool,
                     lambda p, t, e: malformed_vm(p, t, e, "register")),
                    ("VM-TRAP", "runtime-trap-after-successful-verification", tool, trap_vm),
                    ("VM-LOOP-FUEL", "dur2-loop-canonical-and-bounded", tool, loop_success),
                    ("VM-LOOP-FUEL", "dur2-exact-return-fuel", tool, loop_fuel_boundary),
                    ("VM-LOOP-FUEL", "dur2-infinite-loop-exhausts-fuel", tool, loop_nonterminating),
                    ("VM-LOOP-FUEL", "dur2-uninitialized-slot-on-one-incoming-path", tool, loop_uninitialized_slot),
                    ("VM-FLOW", "reject-flow-without-else", tool, lambda p, t, e:
                     flow_source_error(p, t, e, "int main() { if (0) { return 1; } }", ("unexpected token",))),
                    ("VM-FLOW", "reject-invalid-untaken-branch", tool, lambda p, t, e:
                     flow_source_error(p, t, e, "int main() { if (0) { return missing; } else { return 3; } }",
                                       ("unknown variable",))),
                    ("VM-FLOW", "reject-flow-trailing-byte", tool, lambda p, t, e:
                     flow_sources(p, t, e, FLOW_CASES[0][1], None, malformed=True)),
                ]
                for ident, code, expected in FLOW_CASES:
                    cases.append(("VM-FLOW", ident, tool,
                                  lambda p, t, e, code=code, expected=expected: flow_sources(p, t, e, code, expected)))
            if opt.deterministic_compiler:
                tool = opt.deterministic_compiler.resolve(strict=True)
                spec214.check_runtime(spec214.invoke([tool, "--version"], root, env, 10), target, None)
                for ident, code, err in DETERMINISTIC_CASES:
                    cases.append(("DETERMINISTIC-SUBSET", ident, tool,
                                  lambda p, t, e, code=code, err=err: deterministic_case(p, t, e, code, err)))
            if opt.freestanding_compiler:
                spec214.demand(platform.system() == "Linux" and platform.machine() == "x86_64",
                               "freestanding no-CRT proof is scoped to Linux x86_64 hosts")
                tool = opt.freestanding_compiler.resolve(strict=True)
                spec214.check_runtime(spec214.invoke([tool, "--version"], root, env, 10), target, None)
                cases += [
                    ("SYS-FREESTANDING", "elf-no-crt-host-smoke", tool, freestanding_object),
                    ("SYS-FREESTANDING", "reject-hosted-target", tool, lambda p, t, e:
                     freestanding_reject(p, t, e, FREESTANDING_SOURCE, "x86_64-unknown-linux-gnu",
                                         ("unsupported", "only", "x86_64-unknown-none"))),
                    ("SYS-FREESTANDING", "reject-float-interface", tool, lambda p, t, e:
                     freestanding_reject(p, t, e, "float64 identity(float64 f) { return f; }", FREESTANDING_TARGET,
                                         ("not support", "unsupported", "int/int64 and bool"))),
                ]
            rows = []
            for rule, ident, tool, run in cases:
                p = root / ident
                p.mkdir()
                rows.append(spec214.record(rule, ident, "platform-cli", lambda: run(p, tool, env)))
        n = sum(row["passed"] for row in rows)
        data = {"valid": True, "complete": False, "cases": len(rows), "passed": n, "results": rows}
        code = int(n != len(rows))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as err:
        data, code = {"valid": False, "complete": False, "error": str(err)}, 2
    print(json.dumps(data))
    return code


if __name__ == "__main__":
    sys.exit(main())
