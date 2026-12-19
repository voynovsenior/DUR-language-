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


def supported_abi(root, tool, env):
    src = root / "functions.dur"
    src.write_text(C_SOURCE, encoding="utf-8")
    out = root / "c-result"
    spec214.success(spec214.invoke([tool, "build-c", src, "spec", out], root, env, 180), "build-c")
    header = out / "dur_abi_v1_spec.h"
    archive = out / "libdur_abi_v1_spec.a"
    spec214.demand(header.is_file() and archive.is_file(), "build-c did not provide the documented files")
    caller = root / "caller.c"
    caller.write_text(C_CALLER, encoding="utf-8")
    exe = root / "caller"
    spec214.success(spec214.invoke(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                                   "-I", out, caller, archive, "-ldl", "-lpthread", "-lm",
                                   "-lrt", "-lutil", "-o", exe], root, env), "compile/link C caller")
    spec214.check_runtime(spec214.invoke([exe], root, env, 10), "C ABI contracts verified", None)


def unsupported_abi(root, tool, env):
    src = root / "floats.dur"
    src.write_text("float64 identity(float64 n) { return n; }\n", encoding="utf-8")
    out = root / "excluded"
    must_fail(spec214.invoke([tool, "build-c", src, "excluded", out], root, env, 20),
              ("does not support exports other than int/int64 and bool",), "C ABI type")
    spec214.demand(not out.exists(), "rejected build unexpectedly published artifacts")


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
    cli.add_argument("--compiler", type=Path, help="DUR Next binary for Linux x64 C ABI cases")
    cli.add_argument("--vm", type=Path, help="legacy DUR binary for portable bytecode cases")
    cli.add_argument("--deterministic-compiler", type=Path, help="DUR Next binary for opt-in deterministic subset cases")
    opt = cli.parse_args(argv)
    if not (opt.compiler or opt.vm or opt.deterministic_compiler):
        cli.error("specify --compiler, --vm and/or --deterministic-compiler")
    try:
        cases = []
        env = os.environ.copy()
        env["CARGO_NET_OFFLINE"] = "true"
        for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur214-platform-") as name:
            root = Path(name)
            if opt.compiler:
                spec214.demand(platform.system() == "Linux" and platform.machine() == "x86_64",
                               "C ABI evidence lane is scoped to GNU/Linux x86_64")
                tool = opt.compiler.resolve(strict=True)
                spec214.check_runtime(spec214.invoke([tool, "--version"], root, env, 10), spec214.TARGET, None)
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
                ]
            if opt.deterministic_compiler:
                tool = opt.deterministic_compiler.resolve(strict=True)
                spec214.check_runtime(spec214.invoke([tool, "--version"], root, env, 10), spec214.TARGET, None)
                for ident, code, err in DETERMINISTIC_CASES:
                    cases.append(("DETERMINISTIC-SUBSET", ident, tool,
                                  lambda p, t, e, code=code, err=err: deterministic_case(p, t, e, code, err)))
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
