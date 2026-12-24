# ADR 0238 — Genesis IR4 terminal conditional trees

Status: experimental. No change to DUR 2.x execution or Genesis IR1–3 wire format.

## Decision

Admit pure scalar signed i64 functions with bounded nested terminal `if/else` statements. A function may use immutable locals in its initial prefix only. Each conditional has one terminal statement in both arms: either a signed comparison conditional or a return expression. No loops, joins, fall-through, branch-local bindings, mutable state, arbitrary control flow or recursion. At most 16 decisions may occur along a path.

Keep the existing instruction set. Encode each tree node as condition operands + signed comparison + `brfalse <absolute else-start>` + complete true subtree + complete false subtree; each leaf is an expression followed by `ret`. The initial immutable prefix has no branch. The verifier requires exact noncrossing subtree partitions, empty operand stack on branch and one i64 on `ret`, no dangling code, and existing function/operand/call/wire limits. A module uses canonical `DURIR 4 i64-checked` iff any function has at least two branch instructions; IR1–3 serialized output remains byte-identical. An IR4 header cannot be used to relabel an IR3 module.

Conditional evaluations and selected leaf arithmetic retain checked i64 semantics and first-error priority. The nonselected subtree never executes. Existing VM charges one fuel per executed instruction and records bounded snapshots; Shield's conservative resource bound includes every branch even if they are mutually exclusive. Outputs C, Rust, Python, LLVM and editable DUR recovery follow the same tree. Foreign source import remains strict, metadata-free and limited to the admitted intersection. C UB is not equivalent to DUR trap; Rust only explicitly checked arithmetic. No claim about native linked executable proof: Sentinel leaves IR4 unverified.

## Evidence required

Canonical IR1–3 regression, source/wire rejection tests, nested branch and depth limits, lazy overflow and fuel/trace, actual target execution, source reconstruction and independent comparisons; ARM64 cross-object generation is not native M5.
