"""Independent, bounded source-to-DUR3 CLI vectors; no compiler or VM imports."""
import os
import re
import struct
import subprocess

import consensus214 as codec

SOURCE_IDS = (
    "tx-source-two-step-replay", "tx-source-fuel-rollback", "tx-source-overflow",
    "tx-source-staged-write-then-trap", "tx-source-arity-mismatch", "tx-source-profile-isolation",
    "tx-source-max-arity", "tx-source-invalid-param-type", "tx-source-immutable-param",
    "tx-source-too-many-params", "tx-source-no-scratch-locals",
)
PROFILE = "dur3-transaction-v1"
ACC = "int main(mut int balance, int delta) { balance = balance + delta; return balance; }\n"
ACC_WIRE = ("44555233" "02000000" "0700000000" "0701000000" "2b0000000001000000"
            "080000000002000000" "0700000000" "0604000000" "00")
DIV = "int main(mut int balance, int divisor) { balance = 12; return balance / divisor; }\n"
DIV_WIRE = ("44555233" "02000000" "010c00000000000000" "080000000000000000"
            "0700000000" "0701000000" "2f0200000003000000" "0604000000" "00")
HIGH_WIRE = "445552330001000007ff000000060000000000"
MAX = 2**63 - 1
MIN = -(2**63)


def many(count):
    return "int main(" + ", ".join(f"int s{i}" for i in range(count)) + ") { return s255; }\n"


def state(slots):
    if slots is None:
        return None
    return (b"D3S1" + struct.pack("<I", len(slots)) + b"".join(struct.pack("<q", n) for n in slots)).hex()


def committed(fuel, value):
    return {"profile": PROFILE, "outcome": "committed", "value": value, "fuel_used": fuel}


def trap(code, pc, offset, spent):
    return {"profile": PROFILE, "outcome": "rolled_back", "trap": code, "pc": pc, "offset": offset, "fuel_used": spent}


def execution(before, after, fuel, result, rejection=None):
    return {"fuel": fuel, "expected": {
        "exit": int(rejection is not None), "rejection": rejection, "result": result,
        "input_hex_after": state(before), "output_hex_after": state(after),
    }}


def compile_vector(name, source, wire, *, steps=(), previous=None, diagnostic=None, wrong_profile=False):
    expected = {"check": diagnostic or "ok", "build": diagnostic or "ok", "program_hex": wire,
                "source_preserved": True, "steps": [s["expected"] for s in steps]}
    if wrong_profile:
        expected["dur2"] = "invalid DUR2 bytecode header or size"
        expected["generic"] = "invalid bytecode header or size"
    return {"id": name, "source": source, "expected": expected,
            "steps": steps, "previous": previous, "wrong_profile": wrong_profile}


def vectors():
    # Hand-derived wire and outcomes. Step two consumes the ACTUAL first output.
    # An expected snapshot is never written in place of a preceding VM result.
    replay = (execution([MAX, -1], [MAX - 1, -1], 6, committed(6, MAX - 1)),
              execution([MAX - 1, -1], [MAX - 2, -1], 6, committed(6, MAX - 2)))
    i = SOURCE_IDS
    max_state = [0] * 255 + [MIN]
    return [
        compile_vector(i[0], ACC, ACC_WIRE, steps=replay),
        compile_vector(i[1], ACC, ACC_WIRE, steps=(
            execution([41, 1], None, 5, trap(1, 5, 41, 5)),)),
        compile_vector(i[2], ACC, ACC_WIRE, steps=(
            execution([MAX, 1], None, 6, trap(2, 2, 18, 3)),)),
        compile_vector(i[3], DIV, DIV_WIRE, previous=[91], steps=(
            execution([-8, 0], [91], 6, trap(3, 4, 36, 5)),)),
        compile_vector(i[4], ACC, ACC_WIRE, steps=(
            execution([1], None, 6, None, "invalid-state"),)),
        compile_vector(i[5], ACC, ACC_WIRE, wrong_profile=True),
        compile_vector(i[6], many(256), HIGH_WIRE, steps=(
            execution(max_state, max_state, 2, committed(2, MIN)),)),
        compile_vector(i[7], "int main(bool flag) { return 0; }\n", None, diagnostic="expected int type"),
        compile_vector(i[8], "int main(int x) { x = 1; return x; }\n", None,
                       diagnostic="assignment to immutable local"),
        compile_vector(i[9], many(257), None, diagnostic="transaction state slot limit"),
        compile_vector(i[10], "int main(int x) { int y = x; return y; }\n", None,
                       diagnostic="no local declarations in transaction profile"),
    ]


def invoke(argv, work, env, stdout=b""):
    proc = subprocess.run([str(x) for x in argv], cwd=work, env=env, capture_output=True,
                          timeout=20, check=False)
    if proc.returncode == 0 and proc.stdout == stdout and not proc.stderr:
        return "ok"
    # An absent command, unrelated failure or missing compiler must never
    # satisfy a compile-fail test. Keep host paths out of portable receipts.
    if proc.returncode == 1 and not proc.stdout and len(proc.stderr) <= 512:
        m = re.fullmatch(rb"DUR: byte [0-9]+: ([a-zA-Z0-9 -]+)\n", proc.stderr)
        if m:
            return m[1].decode("ascii")
    return "unexpected-cli-result"


def observed(case, dur, work, env, observe_tx):
    src, code = work / "contract.dur", work / "program.durb"
    raw = case["source"].encode("ascii")
    src.write_bytes(raw)
    checked = invoke([dur, "check-transaction", src], work, env, b"OK\n")
    built = invoke([dur, "build-transaction", src, code], work, env)
    wire = (codec.bounded_file(code, 100000).hex() if code.is_file() and not code.is_symlink()
            else "invalid-output" if os.path.lexists(code) else None)
    report = {"check": checked, "build": built, "program_hex": wire,
              "source_preserved": src.is_file() and not src.is_symlink()
              and codec.bounded_file(src, 65536) == raw, "steps": []}
    if not (checked == built == "ok" and code.is_file() and not code.is_symlink()):
        return report
    if case["wrong_profile"]:
        report["dur2"] = invoke([dur, "run-dur2-v1", code], work, env)
        report["generic"] = invoke([dur, "verify", code], work, env, b"OK\n")
    initial = work / "initial.d3s"
    for idx, step in enumerate(case["steps"]):
        output = work / f"after-{idx}.d3s"
        if idx == 0:
            initial.write_bytes(bytes.fromhex(step["expected"]["input_hex_after"]))
            if case["previous"] is not None:
                output.write_bytes(bytes.fromhex(state(case["previous"])))
        outcome = observe_tx(code, initial, output, step["fuel"], dur, work, env)
        report["steps"].append(outcome)
        if outcome != step["expected"]:
            break
        initial = output  # replay the actual file, without any decoding or rewriting
    return report
