#!/usr/bin/env python3
"""Exercise bidirectional DUR0/DUR2/DUR3 interchange between two real builds."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from protocol215 import run
from spec_matrix import need, parse


def state(balance, delta):
    return struct.pack("<4sIqq", b"D3S1", 2, balance, delta)


def verify(previous, candidate):
    tools = tuple(p.resolve(strict=True) for p in (previous, candidate))
    need(tools[0] != tools[1], "supply two separately built executables")
    examples = Path(__file__).resolve().parents[2] / "examples"
    env = {k: v for k, v in os.environ.items() if k.upper() not in {
        "PATH", "CARGO", "RUSTC", "RUSTUP_HOME", "CARGO_HOME",
        "DUR_STORAGE_ROOT", "DUR_NET_ADDR",
    }}
    with tempfile.TemporaryDirectory(prefix="dur215-wire-migration-") as tmp:
        root = Path(tmp)
        empty = root / "empty path"
        empty.mkdir()
        env["PATH"] = str(empty)

        def call(binary, *args):
            return run(binary, list(args), root, env)

        suites = [call(binary, "--suite-version") for binary in tools]
        states, programs = [], []
        for i, binary in enumerate(tools):
            files = [root / f"{i}-{version}.durb" for version in (0, 2, 3)]
            for command, source, output in zip(
                ("build", "build-loop", "build-transaction"),
                ("legacy_scalar214.dur", "portable_loop.dur", "dur3_source214/contract.dur"),
                files,
                strict=True,
            ):
                need(call(binary, command, examples / source, output) == "",
                     f"unexpected output from {command}")
            initial = root / f"{i}.d3s"
            need(call(binary, "make-dur3-state", initial, "40", "2") == "OK"
                 and initial.read_bytes() == state(40, 2), "state encoding changed")
            programs.append(files)
            states.append(initial)

        for i, binary in enumerate(tools):
            plain, loop, contract = programs[1 - i]
            initial = states[1 - i]
            need(call(binary, "verify", plain) == "OK" and call(binary, "run", plain) == "42",
                 "DUR0 cross-build replay changed")
            need(parse(call(binary, "run-dur2-v1", loop, "--fuel", "239")) == {
                "profile": "dur2-integer-v1", "outcome": "returned", "value": 42, "fuel_used": 239,
            }, "DUR2 cross-build result or fuel changed")
            need(parse(call(binary, "inspect-dur3-state", initial)) == {
                "profile": "dur3-transaction-v1", "slots": ["40", "2"],
            }, "DUR3 cross-build inspect changed")
            out = root / f"committed-{i}.d3s"
            outcome_receipt = call(binary, "run-dur3-v1", contract, initial, out)
            outcome = parse(outcome_receipt)
            need(outcome["profile"] == "dur3-transaction-v1" and outcome["outcome"] == "committed"
                 and outcome["value"] == 42 and out.read_bytes() == state(42, 2),
                 "DUR3 cross-build commit changed")
            rolled = root / f"rollback-{i}.d3s"
            rollback_receipt = call(binary, "run-dur3-v1", contract, initial, rolled, "--fuel", "1")
            failure = parse(rollback_receipt)
            need(failure["profile"] == "dur3-transaction-v1" and failure["outcome"] == "rolled_back"
                 and failure["trap"] == 1 and failure["fuel_used"] == 1 and not rolled.exists()
                 and initial.read_bytes() == state(40, 2), "DUR3 cross-build rollback changed")
        # Independently form the text and binary goldens. Only the candidate
        # understands D3T1; the published D3S1 from that import must work in both.
        text = root / "initial.d3t"
        text.write_bytes(b"D3T1\n2\n40\n2\n")
        imported = root / "imported.d3s"
        need(call(tools[1], "import-dur3-state-text", text, imported) == "OK"
             and imported.read_bytes() == state(40, 2), "D3T1 import changed canonical D3S1")
        receipts, failures, outputs = [], [], []
        for i, binary in enumerate(tools):
            out = root / f"converted-commit-{i}.d3s"
            bad = root / f"converted-rollback-{i}.d3s"
            receipts.append(call(binary, "run-dur3-v1", programs[0][2], imported, out))
            failures.append(call(binary, "run-dur3-v1", programs[0][2], imported, bad, "--fuel", "1"))
            need(not bad.exists() and out.read_bytes() == state(42, 2), "D3T1-derived replay changed state")
            outputs.append(out)
        need(receipts[0] == receipts[1] and receipts[0] == outcome_receipt
             and failures[0] == failures[1] and failures[0] == rollback_receipt
             and imported.read_bytes() == state(40, 2) and text.read_bytes() == b"D3T1\n2\n40\n2\n",
             "D3T1-derived replay changed commit, rollback, or caller snapshot")
        exported = root / "from-baseline.d3t"
        need(call(tools[1], "export-dur3-state-text", outputs[0], exported) == "OK"
             and exported.read_bytes() == b"D3T1\n2\n42\n2\n", "export of baseline D3S1 changed")
        # Compare atomic composition to two successful sequential invocations
        # through the previous VM. D3B1 itself is a candidate-only interface.
        oracle_out = root / "baseline-sequential.d3s"
        expected_second = parse(call(tools[0], "run-dur3-v1", programs[0][2], outputs[0], oracle_out))
        expected_first = parse(receipts[0])
        batch = root / "independent.d3b"
        code = programs[0][2].read_bytes()
        step = struct.pack("<II", 20, len(code)) + code
        wire = b"D3B1" + struct.pack("<I", 2) + step + step
        batch.write_bytes(wire)
        generated_batch = root / "generated.d3b"
        need(call(tools[1], "make-dur3-batch", generated_batch, "20", programs[0][2],
                  "20", programs[0][2]) == "OK" and generated_batch.read_bytes() == wire,
             "candidate D3B1 encoder differs from the independent framing")
        applied = root / "batch-committed.d3s"
        got = parse(call(tools[1], "run-dur3-batch", batch, imported, applied))
        need(got == {"profile": "dur3-batch-v1", "outcome": "committed", "steps": 2,
                     "value": str(expected_second["value"]),
                     "fuel_used": expected_first["fuel_used"] + expected_second["fuel_used"]}
             and applied.read_bytes() == oracle_out.read_bytes() == state(44, 2),
             "atomic D3B1 batch differs from previous VM sequential successful execution")
        rollback = root / "batch-rollback.d3b"
        rollback.write_bytes(b"D3B1" + struct.pack("<I", 2) + step
                             + struct.pack("<II", 1, len(code)) + code)
        rejected = root / "batch-must-not-exist.d3s"
        got = parse(call(tools[1], "run-dur3-batch", rollback, imported, rejected))
        failure = parse(failures[0])
        need(got == {"profile": "dur3-batch-v1", "outcome": "rolled_back", "step": 1,
                     "trap": failure["trap"], "pc": failure["pc"], "offset": failure["offset"],
                     "fuel_used": expected_first["fuel_used"] + failure["fuel_used"]}
             and not rejected.exists() and imported.read_bytes() == state(40, 2),
             "atomic D3B1 trap exposed staged state or changed canonical metadata")
        # The candidate's comparison source must still compile to the old
        # transaction wire. Python signed comparison, not another candidate
        # compiler invocation, supplies the expected result for each snapshot.
        compare_source = root / "relations.dur"
        compare_source.write_text(
            "int main(mut int mark, int a, int b) { "
            "mark = mark + 1; if (a < b) { return 1; } else { return 0; } }",
            encoding="utf-8")
        compare_program = root / "relations.durb"
        need(call(tools[1], "build-transaction", compare_source, compare_program) == ""
             and compare_program.read_bytes().startswith(b"DUR3"), "candidate comparison is not DUR3")
        compare_inputs = ((-(1 << 63), (1 << 63) - 1), ((1 << 63) - 1, -(1 << 63)),
                          (-1, 0), (0, 0), (1, 0))
        for index, (left, right) in enumerate(compare_inputs):
            initial = root / f"relations-{index}.d3s"
            input_bytes = struct.pack("<4sIqqq", b"D3S1", 3, 10, left, right)
            initial.write_bytes(input_bytes)
            receipts = []
            for vm_index, vm in enumerate(tools):
                after = root / f"relations-{index}-{vm_index}.d3s"
                on_trap = root / f"relations-trap-{index}-{vm_index}.d3s"
                result = call(vm, "run-dur3-v1", compare_program, initial, after)
                trap = call(vm, "run-dur3-v1", compare_program, initial, on_trap, "--fuel", "4")
                parsed = parse(result)
                need(parsed["outcome"] == "committed" and parsed["value"] == int(left < right)
                     and after.read_bytes() == struct.pack("<4sIqqq", b"D3S1", 3, 11, left, right),
                     "comparison outcome disagrees with signed oracle")
                need(parse(trap) == {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                     "trap": 1, "pc": 4, "offset": 40, "fuel_used": 4}
                     and not on_trap.exists() and initial.read_bytes() == input_bytes,
                     "fuel exhaustion after staged write changed snapshot or trap")
                receipts.append((result, trap))
            need(receipts[0] == receipts[1], "baseline and candidate comparison replay disagree")
        # This repository's pinned cross-host migration baseline predates
        # relational source syntax. It can still execute the shared wire.
        old_logic = root / "old-boolean.dur"
        old_logic.write_text(
            "int main(mut int mark, int a) { if (a) { mark = mark + 1; } "
            "while (mark) { mark = mark - 1; } return mark; }", encoding="utf-8")
        old_code = []
        for vm_index, vm in enumerate(tools):
            wire_file = root / f"prior-condition-{vm_index}.durb"
            need(call(vm, "build-transaction", old_logic, wire_file) == "", "prior branch source rejected")
            old_code.append(wire_file.read_bytes())
        need(old_code[0] == old_code[1], "prior integer-predicate source changed emitted bytes")
        relational_source = root / "old-relations.dur"
        relational_source.write_text(
            "int main(mut int mark, int a) { if (a) { mark = mark + 1; } "
            "while (mark > 0) { mark = mark - 1; } return mark; }", encoding="utf-8")
        relational_wire = root / "old-relations.durb"
        # This golden digest was independently produced by the first
        # relational compiler's tested dev commit 358075746769c09a5a8c9de64c9825df03336f58.
        need(call(tools[1], "build-transaction", relational_source, relational_wire) == ""
             and sha256(relational_wire.read_bytes()).hexdigest() ==
             "a30af835498efbdcf79301441d63b572ea614fb96f17638892a3b9fe6ff87bf4",
             "prior relational source changed emitted bytes")

        logic = root / "short-circuit.dur"
        logic.write_text(
            "int main(mut int mark, int gate) { mark = mark + 1; "
            "if (gate && 1/0) { return 11; } return mark; }", encoding="utf-8")
        logic_wire = root / "short-circuit.durb"
        need(call(tools[1], "build-transaction", logic, logic_wire) == ""
             and logic_wire.read_bytes().startswith(b"DUR3"), "short-circuit bytecode is not DUR3")
        for gate in (0, 1):
            initial = root / f"short-{gate}.d3s"
            input_bytes = state(41, gate)
            initial.write_bytes(input_bytes)
            observed = []
            for vm_index, vm in enumerate(tools):
                after = root / f"short-{gate}-{vm_index}.d3s"
                case = call(vm, "run-dur3-v1", logic_wire, initial, after)
                observed.append(case)
                if gate:
                    need(parse(case) == {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                         "trap": 3, "pc": 8, "offset": 72, "fuel_used": 9}
                         and not after.exists(), "evaluated short-circuit operand failed to roll back")
                else:
                    need(parse(case) == {"profile": "dur3-transaction-v1", "outcome": "committed",
                                         "value": 42, "fuel_used": 8} and after.read_bytes() == state(42, 0),
                         "skipped short-circuit operand trapped or consumed fuel")
                need(initial.read_bytes() == input_bytes, "short-circuit mutated caller input")
            need(observed[0] == observed[1], "baseline and candidate short-circuit replay disagree")
        # Pure scalar helpers must inline into the old VM rather than
        # growing the state schema or inventing a function-call opcode.
        helper_source = root / "helpers.dur"
        helper_source.write_text(
            "pure int double(int n) { return n+n; } "
            "pure int bias() { return 3; } "
            "int main(mut int balance, int delta) { balance = balance + double(delta); "
            "return double(balance) + bias(); }", encoding="utf-8")
        helper_wire = root / "helpers.durb"
        need(call(tools[1], "build-transaction", helper_source, helper_wire) == ""
             and helper_wire.read_bytes()[:8] == b"DUR3\x02\0\0\0",
             "helper source added slots or changed the portable magic")
        prior_protocol = parse(call(tools[0], "--protocol-json"))
        prior_features = prior_protocol.get("interfaces", {})
        need(isinstance(prior_features, dict), "invalid previous portable discovery")
        if prior_features.get("dur3_source_helpers") == 1:
            prior_helper = root / "prior-helper.durb"
            need(call(tools[0], "build-transaction", helper_source, prior_helper) == ""
                 and prior_helper.read_bytes() == helper_wire.read_bytes(),
                 "prior standalone helper source changed emitted bytes")
        for index, (balance, delta) in enumerate(((20, 1), (-11, 3), (0, -9))):
            initial = root / f"helpers-{index}.d3s"
            input_bytes = state(balance, delta)
            initial.write_bytes(input_bytes)
            receipts = []
            for vm_index, vm in enumerate(tools):
                after = root / f"helpers-{index}-{vm_index}.d3s"
                no_output = root / f"helpers-fuel-{index}-{vm_index}.d3s"
                success = call(vm, "run-dur3-v1", helper_wire, initial, after)
                failure = call(vm, "run-dur3-v1", helper_wire, initial, no_output, "--fuel", "5")
                end = balance + 2 * delta
                need(parse(success) == {"profile": "dur3-transaction-v1", "outcome": "committed",
                                        "value": 2 * end + 3, "fuel_used": 10}
                     and after.read_bytes() == state(end, delta), "inlined helper differs from independent oracle")
                need(parse(failure) == {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                        "trap": 1, "pc": 5, "offset": 45, "fuel_used": 5}
                     and not no_output.exists() and initial.read_bytes() == input_bytes,
                     "fuel exhaustion after inlined-helper write published state")
                receipts.append((success, failure))
            need(receipts[0] == receipts[1], "baseline and candidate inlined-helper replay disagree")
        # Register-only locals preserve old wire and state arity. Independently
        # model the local value, final state and exact meter across both VMs.
        local_source = root / "locals.dur"
        local_source.write_text(
            "pure int double(int n) { return n+n; } "
            "int main(mut int balance, int delta) { let int amount=double(delta); "
            "balance=balance+amount; return amount+amount; }", encoding="utf-8")
        local_wire = root / "locals.durb"
        need(call(tools[1], "build-transaction", local_source, local_wire) == ""
             and local_wire.read_bytes()[:8] == b"DUR3\x02\0\0\0",
             "ephemeral local source changed the snapshot arity or VM wire")
        for index, (balance, delta) in enumerate(((20, 1), (-11, 3), (0, -9))):
            initial = root / f"locals-{index}.d3s"
            input_bytes = state(balance, delta)
            initial.write_bytes(input_bytes)
            receipts = []
            for vm_index, vm in enumerate(tools):
                after = root / f"locals-{index}-{vm_index}.d3s"
                no_output = root / f"locals-fuel-{index}-{vm_index}.d3s"
                success = call(vm, "run-dur3-v1", local_wire, initial, after)
                failure = call(vm, "run-dur3-v1", local_wire, initial, no_output, "--fuel", "5")
                amount = 2 * delta
                need(parse(success) == {"profile": "dur3-transaction-v1", "outcome": "committed",
                                        "value": amount * 2, "fuel_used": 7}
                     and after.read_bytes() == state(balance + amount, delta),
                     "ephemeral local differs from the independent meter/state oracle")
                need(parse(failure) == {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                        "trap": 1, "pc": 5, "offset": 45, "fuel_used": 5}
                     and not no_output.exists() and initial.read_bytes() == input_bytes,
                     "rollback after an ephemeral-local write exposed state")
                receipts.append((success, failure))
            need(receipts[0] == receipts[1], "baseline and candidate ephemeral-local replay disagree")

        contextual = root / "old-let-identifier.dur"
        contextual.write_text("int main(mut int let){ let=let+1; return let; }", encoding="utf-8")
        prior_bytes = []
        for vm_index, vm in enumerate(tools):
            old = root / f"old-let-identifier-{vm_index}.durb"
            need(call(vm, "build-transaction", contextual, old) == "", "old contextual identifier rejected")
            prior_bytes.append(old.read_bytes())
        need(prior_bytes[0] == prior_bytes[1], "old contextual identifier changed wire bytes")
        # Both builds still accept and run the same program and concatenated
        # wire. The new candidate API publishes only the independently built
        # prefix state and rejects even a transient store in the suffix.
        def one_slot(value):
            return struct.pack("<4sIq", b"D3S1", 1, value)

        args_case_count = 0
        for index, (balance, delta) in enumerate(((20, 1), (-11, 3), (0, -9))):
            state_in = root / f"split-state-{index}.d3s"
            args_in = root / f"split-args-{index}.d3s"
            pair_in = root / f"split-pair-{index}.d3s"
            state_in.write_bytes(one_slot(balance))
            args_in.write_bytes(one_slot(delta))
            pair_in.write_bytes(state(balance, delta))
            separate_out = root / f"split-out-{index}.d3s"
            separate_trap = root / f"split-trap-{index}.d3s"
            committed = parse(call(tools[1], "run-dur3-args-v1", local_wire, state_in, args_in, separate_out))
            rolled = parse(call(tools[1], "run-dur3-args-v1", local_wire, state_in, args_in,
                                separate_trap, "--fuel", "5"))
            for vm_index, vm in enumerate(tools):
                after = root / f"split-legacy-{index}-{vm_index}.d3s"
                no_output = root / f"split-legacy-trap-{index}-{vm_index}.d3s"
                legacy = parse(call(vm, "run-dur3-v1", local_wire, pair_in, after))
                failure = parse(call(vm, "run-dur3-v1", local_wire, pair_in, no_output, "--fuel", "5"))
                need(committed == {"profile": "dur3-args-v1", "outcome": "committed",
                                   "value": str(legacy["value"]), "fuel_used": legacy["fuel_used"]}
                     and after.read_bytes() == state(balance + 2 * delta, delta)
                     and separate_out.read_bytes() == one_slot(balance + 2 * delta),
                     "read-only argument commit disagrees with prior VM or arithmetic oracle")
                need(rolled == {**failure, "profile": "dur3-args-v1"}
                     and not no_output.exists() and not separate_trap.exists()
                     and state_in.read_bytes() == one_slot(balance) and args_in.read_bytes() == one_slot(delta)
                     and pair_in.read_bytes() == state(balance, delta), "read-only argument rollback changed input")
            args_case_count += 1
        attempt = root / "write-argument.dur"
        attempt.write_text("int main(int s,mut int a){a=a;return s;}", encoding="utf-8")
        program = root / "write-argument.durb"
        need(call(tools[0], "build-transaction", attempt, program) == "", "baseline argument bypass fixture failed")
        rejected = root / "must-not-write-arg.d3s"
        p = subprocess.run([tools[1], "run-dur3-args-v1", program, state_in, args_in, rejected, "--fuel", "0"],
                           cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
        need(p.returncode == 1 and not p.stdout and not rejected.exists()
             and p.stderr.strip() == b"DUR: read-only DUR3 argument slot 1 written at instruction 1, byte 13",
             "candidate admitted an identity store to a read-only argument before execution")
        args_case_count += 1
        # The same D3B1 bytes still replay using a full snapshot on VMs
        # that advertise batch support. The pinned earlier VM lacks this
        # command; its independent single-step replay above remains the
        # state, trap, and metering oracle. The new API publishes no arguments.
        split_state = root / "batch-split-state.d3s"
        split_args = root / "batch-split-args.d3s"
        split_out = root / "batch-split-out.d3s"
        split_trap = root / "batch-split-trap.d3s"
        split_state.write_bytes(one_slot(40))
        split_args.write_bytes(one_slot(2))
        separate_batch = parse(call(tools[1], "run-dur3-batch-args-v1", batch, split_state, split_args, split_out))
        separate_batch_trap = parse(call(tools[1], "run-dur3-batch-args-v1", rollback, split_state, split_args, split_trap))
        need(separate_batch == {"profile": "dur3-batch-args-v1", "outcome": "committed", "steps": 2,
                                "value": str(expected_second["value"]),
                                "fuel_used": expected_first["fuel_used"] + expected_second["fuel_used"]}
             and split_out.read_bytes() == one_slot(44),
             "readonly batch commit disagrees with the independent earlier-VM oracle")
        earlier_trap = parse(failures[0])
        need(separate_batch_trap == {"profile": "dur3-batch-args-v1", "outcome": "rolled_back", "step": 1,
                                     "trap": earlier_trap["trap"], "pc": earlier_trap["pc"],
                                     "offset": earlier_trap["offset"],
                                     "fuel_used": expected_first["fuel_used"] + earlier_trap["fuel_used"]}
             and not split_trap.exists() and split_state.read_bytes() == one_slot(40)
             and split_args.read_bytes() == one_slot(2),
             "readonly batch rollback disagrees with the independent earlier-VM oracle")
        for vm_index, vm in enumerate(tools):
            info = parse(call(vm, "--protocol-json"))
            need(info.get("protocol") == "dur-cli" and isinstance(info.get("interfaces"), dict),
                 "unrecognized VM protocol discovery")
            batch_feature = info["interfaces"].get("dur3_batch")
            if vm_index == 0 and batch_feature is None:
                continue
            need(type(batch_feature) is int and batch_feature == 1, "unsupported VM batch protocol")
            full_out = root / f"prior-batch-split-{vm_index}.d3s"
            full_trap = root / f"prior-batch-split-trap-{vm_index}.d3s"
            previous_batch = parse(call(vm, "run-dur3-batch", batch, imported, full_out))
            previous_trap = parse(call(vm, "run-dur3-batch", rollback, imported, full_trap))
            need(separate_batch == {**previous_batch, "profile": "dur3-batch-args-v1"}
                 and full_out.read_bytes() == state(44, 2) and split_out.read_bytes() == one_slot(44),
                 "readonly batch commit disagrees with prior VM or independent state")
            need(separate_batch_trap == {**previous_trap, "profile": "dur3-batch-args-v1"}
                 and not split_trap.exists() and not full_trap.exists()
                 and split_state.read_bytes() == one_slot(40) and split_args.read_bytes() == one_slot(2),
                 "readonly batch rollback disagrees with prior VM or exposed writes")

        rejected_batch = root / "batch-identity-write.d3b"
        touched = program.read_bytes()
        rejected_batch.write_bytes(b"D3B1" + struct.pack("<I", 2)
                                   + struct.pack("<II", 0, len(code)) + code
                                   + struct.pack("<II", 10, len(touched)) + touched)
        blocked = root / "batch-must-not-publish.d3s"
        p = subprocess.run([tools[1], "run-dur3-batch-args-v1", rejected_batch, split_state, split_args, blocked],
                           cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
        need(p.returncode == 1 and not p.stdout and not blocked.exists()
             and p.stderr.strip() == b"DUR: D3B1 step 1: read-only DUR3 argument slot 1 written at instruction 1, byte 13",
             "later readonly batch write bypassed static preflight when a prior step would trap")
        # Regardless of which old frontend is present, old and new portable
        # VMs must run the same chain wire and match independent i64/fuel vectors.
        chain_source = root / "acyclic-chain.dur"
        chain_source.write_text(
            "pure int margin(int x){return triple(x)+1;} pure int triple(int x){return x*3;} "
            "int main(mut int balance,int delta){balance=balance+margin(delta);return balance;}",
            encoding="utf-8")
        chain_wire = root / "acyclic-chain.durb"
        need(call(tools[1], "build-transaction", chain_source, chain_wire) == ""
             and chain_wire.read_bytes()[:8] == b"DUR3\x02\0\0\0",
             "helper chain changed bytecode framing or transaction arity")
        for index, (balance, delta) in enumerate(((35, 2), (-11, 3), (0, -9))):
            initial = root / f"acyclic-{index}.d3s"
            seed = state(balance, delta)
            initial.write_bytes(seed)
            seen = []
            for vm_index, vm in enumerate(tools):
                after = root / f"acyclic-out-{index}-{vm_index}.d3s"
                no_output = root / f"acyclic-trap-{index}-{vm_index}.d3s"
                success = call(vm, "run-dur3-v1", chain_wire, initial, after)
                failure = call(vm, "run-dur3-v1", chain_wire, initial, no_output, "--fuel", "8")
                end = balance + 3 * delta + 1
                need(parse(success) == {"profile": "dur3-transaction-v1", "outcome": "committed",
                                        "value": end, "fuel_used": 10}
                     and after.read_bytes() == state(end, delta), "acyclic helper commit disagrees with integer oracle")
                need(parse(failure) == {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                        "trap": 1, "pc": 8, "offset": 72, "fuel_used": 8}
                     and not no_output.exists() and initial.read_bytes() == seed,
                     "acyclic helper exhausted after a staged write without atomic rollback")
                seen.append((success, failure))
            need(seen[0] == seen[1], "baseline and candidate acyclic-helper replay disagree")
        # Older compilers may not parse this new typed local, but all VMs
        # must agree on its wire, exactly metered short circuit, and rollback.
        bool_source = root / "typed-bool.dur"
        bool_source.write_text(
            "int main(mut int mark,int delta){mark=mark+1;let bool guard=delta<0;"
            "let bool alias=guard;if(alias&&1/0){return 1;}return mark;}", encoding="utf-8")
        bool_wire = root / "typed-bool.durb"
        need(call(tools[1], "build-transaction", bool_source, bool_wire) == ""
             and bool_wire.read_bytes()[:8] == b"DUR3\x02\0\0\0",
             "typed Boolean local changed framing or transaction arity")
        for index, value in enumerate((-(1 << 63), -1, 0, (1 << 63) - 1)):
            initial = root / f"bool-seed-{index}.d3s"
            seed = state(41, value)
            initial.write_bytes(seed)
            seen = []
            for vm_index, vm in enumerate(tools):
                after = root / f"bool-out-{index}-{vm_index}.d3s"
                result = call(vm, "run-dur3-v1", bool_wire, initial, after)
                seen.append(result)
                if value < 0:
                    need(parse(result) == {"profile": "dur3-transaction-v1", "outcome": "rolled_back",
                                           "trap": 3, "pc": 53, "offset": 469, "fuel_used": 54}
                         and not after.exists(), "true guard failed to roll back the evaluated operand")
                else:
                    need(parse(result) == {"profile": "dur3-transaction-v1", "outcome": "committed",
                                           "value": 42, "fuel_used": 53}
                         and after.read_bytes() == state(42, value),
                         "false guard evaluated or metered its skipped operand")
                need(initial.read_bytes() == seed, "typed Boolean local altered input snapshot")
            need(seen[0] == seen[1], "baseline and candidate typed Boolean replay disagree")

        if prior_features.get("dur3_source_conditions") == 1:
            prior_logic = root / "previous-bool-literals.dur"
            prior_logic.write_text(
                "int main(int a){if(true && !(a == 0)){return 1;}return 0;}", encoding="utf-8")
            prior_logic_wires = []
            for vm_index, vm in enumerate(tools):
                compiled = root / f"previous-bool-literals-{vm_index}.durb"
                need(call(vm, "build-transaction", prior_logic, compiled) == "",
                     "prior Boolean literal condition rejected")
                prior_logic_wires.append(compiled.read_bytes())
            need(prior_logic_wires[0] == prior_logic_wires[1], "prior Boolean literal condition changed bytes")
    return {"schema": 1, "suites": suites, "directions": ["previous-to-candidate", "candidate-to-previous"],
            "formats": ["DUR0", "DUR2", "DUR3", "D3S1"],
            "candidate_interchange": ["D3T1", "D3B1"], "dur3_relation_cases": len(compare_inputs),
            "dur3_logic_cases": 2, "dur3_helper_cases": 3, "dur3_local_cases": 3, "dur3_argument_cases": args_case_count, "dur3_batch_argument_cases": 3, "dur3_helper_chain_cases": 3, "dur3_bool_local_cases": 4, "stable_release_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.previous, args.candidate), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as err:
        parser.exit(1, f"wire migration failed: {err}\n")


if __name__ == "__main__":
    main()
