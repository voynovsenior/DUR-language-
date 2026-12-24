#!/usr/bin/env python3
"""Independent L4 exhaustive proof for bounded IR8 Bool functions."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

import sentinel

PROFILE = "dur3-l4-ir8-bool-exhaustive-v1"
SCOPE = ("Selected straight-line Bool function with at most eight Boolean "
         "arguments; all positional inputs, returned Bool only. No source "
         "lowering, resource equivalence, trace, native code or whole-program proof.")
BRANCH_PROFILE = "dur3-l4-ir8-bool-tree-exhaustive-v2"
BRANCH_SCOPE = ("Selected canonical terminal Bool tree with at most eight Boolean "
                "arguments and 16 branch levels; all positional inputs, returned "
                "Bool only. No source lowering, resource equivalence, trace, "
                "native code or whole-program proof.")
LOCAL_PROFILE = "dur3-l4-ir8-bool-locals-exhaustive-v3"
LOCAL_SCOPE = ("Selected canonical terminal Bool tree with immutable root Bool "
               "locals, at most eight Boolean arguments, 256 operations and 16 "
               "branch levels; all positional inputs, returned Bool only. No source "
               "lowering, resource equivalence, trace, native code or whole-program proof.")
CALL_PROFILE = "dur3-l4-ir8-bool-calls-exhaustive-v4"
CALL_SCOPE = ("Selected pure Bool function and its complete acyclic reachable Bool "
              "call graph; at most 16 functions plus zero main, eight Bool arguments "
              "per function, 256 operations per function, 16 branch levels and "
              "4096 syntactically expanded operations. All selected positional inputs, "
              "returned Bool only. No source lowering, fuel/trace equivalence, native "
              "code or whole-program proof.")
MAX_BOOL_FUNCS = 16
MAX_EXPANDED = 4096
MAX_PARAMS = 8
MAX_OPS = 256
MAX_BRANCH_DEPTH = 16
NUMBER = re.compile(r"0|[1-9][0-9]{0,4}")
ARG = re.compile(r"arg (0|[1-9][0-9]?)")
LOCAL = re.compile(r"(bind|local) (0|[1-9][0-9]{0,2})")
BRANCH = re.compile(r"brfalse (0|[1-9][0-9]{0,2})")
CALL = re.compile(r"call (0|[1-9][0-9]?)")
require = sentinel.require


def digest(b):
    return hashlib.sha256(b).hexdigest()


def parse_module(data, selected, allow_calls):
    """Independently admit bounded pure Bool functions and a zero main."""
    require(isinstance(data, bytes) and 0 < len(data) <= sentinel.MAX_IR
            and data.endswith(b"\n"), "invalid byte length or final LF")
    require(selected != "main" and sentinel.ir5_name_ok(selected, True),
            "unsupported selected name")
    lines = data[:-1].decode("ascii").split("\n")
    require(lines[0] == "DURIR 8 i64-bool-checked", "unsupported IR8 header")
    i, last = 1, ""
    functions = {}
    while i < len(lines):
        fields = lines[i].split(" ")
        i += 1
        require(5 <= len(fields) <= 5 + MAX_PARAMS and fields[0] == "fn",
                "unsupported function signature")
        _, name, start, end, result, *params = fields
        require(name > last and (allow_calls or name in (selected, "main"))
                and len(functions) < MAX_BOOL_FUNCS + 1
                and sentinel.ir5_name_ok(name, True), "invalid function inventory")
        last = name
        require(NUMBER.fullmatch(start) and NUMBER.fullmatch(end)
                and 0 <= int(start) < int(end) <= sentinel.MAX_SOURCE,
                "invalid source span")
        names = []
        for p in params:
            pair = p.split(":")
            require(len(pair) == 2 and pair[1] == "bool"
                    and sentinel.ir5_name_ok(pair[0], False), "non-Bool parameter")
            names.append(pair[0])
        require(len(set(names)) == len(names), "duplicate parameter")
        rows = []
        while i < len(lines) and lines[i] != "end":
            require(len(rows) < MAX_OPS, "operation limit")
            rows.append(lines[i])
            i += 1
        require(i < len(lines), "unterminated function")
        i += 1
        if name == "main":
            require(result == "i64" and not params and rows == ["const 0", "ret"],
                    "requires trivial zero main")
            functions[name] = (0, [])
            continue
        require(result == "bool" and rows and rows[-1] == "ret",
                "requires Bool return and explicit terminal ret")
        ops = []
        for row in rows:
            m = ARG.fullmatch(row)
            b = BRANCH.fullmatch(row)
            local = LOCAL.fullmatch(row)
            call = CALL.fullmatch(row)
            if m:
                n = int(m[1])
                require(n < len(params), "argument outside signature")
                ops.append(("arg", n))
            elif row in ("bool true", "bool false"):
                ops.append(("lit", row == "bool true"))
            elif row in ("not", "eq", "ne", "ret"):
                ops.append((row, None))
            elif b:
                ops.append(("brfalse", int(b[1])))
            elif local:
                ops.append((local[1], int(local[2])))
            elif allow_calls and call:
                ops.append(("call", int(call[1])))
            else:
                raise sentinel.Unknown("unsupported instruction in Bool tree")
        functions[name] = (len(params), ops)
    require(selected in functions and "main" in functions, "missing selected function or main")
    names = list(functions)
    arities = {i: functions[name][0] for i,name in enumerate(names) if name != "main"}
    for name,(n,ops) in functions.items():
        if name != "main":
            validate_tree(ops, 0, len(ops), 0, arities=arities if allow_calls else None)
    selected_idx = names.index(selected)
    # Conservative structural accounting covers all syntactic branches and
    # repeated calls, rather than one test path. All non-main functions must
    # be transitively reachable, each callee's own tree already validated.
    costs,active = {},set()
    def expanded(i):
        require(i in arities and i not in active, "invalid or recursive Bool call graph")
        if i in costs:
            return costs[i]
        active.add(i)
        rows = functions[names[i]][1]
        cost = len(rows)
        for op,value in rows:
            if op == "call":
                cost += expanded(value)
                require(cost <= MAX_EXPANDED, "Bool call expansion budget exceeded")
        active.remove(i)
        costs[i] = cost
        return cost
    bound = expanded(selected_idx)
    require(set(costs) == set(arities), "unreachable Bool helper or invalid inventory")
    if not allow_calls:
        require(set(functions) == {selected, "main"}, "invalid function inventory")
    return functions,selected_idx,bound


def parse(data, selected):
    """Historical strict two-function parser; keep its public API."""
    functions,_,_ = parse_module(data, selected, False)
    return functions[selected]


def validate_tree(ops, start, end, depth, bound=0, arities=None):
    """Independently admit a depth-first terminal tree, all paths checked.

    Root immutable bindings consume exactly one Bool and introduce a fresh
    sequential slot, which is readable only after initialization. Branch arms
    inherit the number of initialized slots but cannot change it.
    Each expression starts with an empty stack and produces exactly one
    Bool at a branch or return. A branch partitions the remaining interval
    into disjoint nonempty terminal subtrees. There is no fallthrough,
    sharing, backedge, jump across a subtree, or residual stack.
    """
    stack_depth = 0
    for pc in range(start, end):
        op, value = ops[pc]
        if op in ("arg", "lit"):
            stack_depth += 1
        elif op == "local":
            require(value < bound, "read of unbound local slot")
            stack_depth += 1
        elif op == "bind":
            require(depth == 0 and value == bound and stack_depth == 1,
                    "invalid immutable root binding or Bool stack")
            bound += 1
            stack_depth = 0
        elif op == "call":
            require(arities is not None and value in arities, "invalid Bool call target")
            arity = arities[value]
            require(stack_depth >= arity, "Bool call operand stack underflow")
            stack_depth = stack_depth - arity + 1
        elif op == "not":
            require(stack_depth >= 1, "operand stack underflow")
        elif op in ("eq", "ne"):
            require(stack_depth >= 2, "operand stack underflow")
            stack_depth -= 1
        elif op == "ret":
            require(pc > start and pc+1 == end and stack_depth == 1,
                    "invalid terminal return or Bool stack")
            return
        elif op == "brfalse":
            require(depth < MAX_BRANCH_DEPTH and pc > start
                    and pc+1 < value < end and stack_depth == 1,
                    "invalid branch tree, depth or Bool stack")
            validate_tree(ops, pc+1, value, depth+1, bound, arities)
            validate_tree(ops, value, end, depth+1, bound, arities)
            return
        else:
            raise sentinel.Unknown("unsupported instruction in Bool tree")
    raise sentinel.Unknown("missing terminal return")


def evaluate(ops, args, module=None):
    stack = []
    locals_ = []
    pc = 0
    # Successful structural validation proves forward progress and finite
    # execution for every input. An explicit bound also fails closed if
    # the interpreter is ever called with an invalid internal program.
    for _ in range(len(ops)):
        op, value = ops[pc]
        if op == "arg":
            stack.append(args[value])
        elif op == "lit":
            stack.append(value)
        elif op == "local":
            stack.append(locals_[value])
        elif op == "bind":
            require(value == len(locals_) and len(stack) == 1,
                    "unexpected invalid immutable binding")
            locals_.append(stack.pop())
        elif op == "call":
            require(module is not None, "unexpected Bool call without module")
            arity,body = module[value]
            require(len(stack) >= arity, "unexpected Bool call stack underflow")
            argv = tuple(stack[-arity:]) if arity else ()
            if arity:
                del stack[-arity:]
            stack.append(evaluate(body, argv, module))
        elif op == "not":
            stack.append(not stack.pop())
        elif op in ("eq", "ne"):
            right, left = stack.pop(), stack.pop()
            stack.append(left == right if op == "eq" else left != right)
        elif op == "brfalse":
            pc = pc+1 if stack.pop() else value
            continue
        elif op == "ret":
            return stack[0]
        else:
            raise sentinel.Unknown("unexpected validated instruction")
        pc += 1
    raise sentinel.Unknown("evaluation exceeded structural bound")


def compare(before, after, selected):
    report = {"profile": PROFILE, "scope": SCOPE, "function": selected,
              "status": "UNSUPPORTED"}
    try:
        require(isinstance(before, bytes) and isinstance(after, bytes)
                and len(before) <= sentinel.MAX_IR and len(after) <= sentinel.MAX_IR,
                "invalid inputs")
        report.update(before_ir_sha256=digest(before), after_ir_sha256=digest(after))
        lf, li, lb = parse_module(before, selected, True)
        rf, ri, rb = parse_module(after, selected, True)
        n,lhs = lf[selected]
        m,rhs = rf[selected]
        require(n == m, "different positional input domains")
        lm,rm = list(lf.values()),list(rf.values())
        calls = len(lf) > 2 or len(rf) > 2
        if calls:
            report.update(profile=CALL_PROFILE, scope=CALL_SCOPE,
                          before_functions=len(lf)-1, after_functions=len(rf)-1,
                          before_expanded_operations=lb, after_expanded_operations=rb)
        elif any(op in ("bind", "local") for op, _ in lhs+rhs):
            report.update(profile=LOCAL_PROFILE, scope=LOCAL_SCOPE)
        elif any(op == "brfalse" for op, _ in lhs+rhs):
            report.update(profile=BRANCH_PROFILE, scope=BRANCH_SCOPE)
        report.update(arity=n, domain_size=2**n, before_operations=len(lhs),
                      after_operations=len(rhs), checked_inputs=0)
        left_table, right_table = bytearray(), bytearray()
        for args in itertools.product((False, True), repeat=n):
            a, b = evaluate(lhs, args, lm), evaluate(rhs, args, rm)
            report["checked_inputs"] += 1
            if a != b:
                report.update(status="FAILED", counterexample={"args": list(args),
                              "before": a, "after": b})
                return report
            left_table.append(int(a))
            right_table.append(int(b))
        report.update(status="VERIFIED", proof_kind="exhaustive-finite-bool-domain",
                      truth_table_sha256=digest(bytes(left_table)),
                      candidate_truth_table_sha256=digest(bytes(right_table)))
    except (ValueError, TypeError) as error:
        report["reason"] = str(error)
    return report


def compare_files(before, after, selected):
    try:
        return compare(sentinel.read_bounded(before, sentinel.MAX_IR, "before IR"),
                       sentinel.read_bounded(after, sentinel.MAX_IR, "after IR"),
                       selected)
    except (OSError, ValueError) as error:
        return {"profile": PROFILE, "scope": SCOPE, "function": selected,
                "status": "UNKNOWN", "reason": str(error)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("function")
    a = p.parse_args()
    result = compare_files(a.before, a.after, a.function)
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["status"] == "VERIFIED" else 2)
