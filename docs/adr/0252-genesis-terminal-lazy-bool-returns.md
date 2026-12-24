# ADR 0252 — terminal short-circuit Boolean results (IR8)

The existing IR8 terminal condition tree already has strict Boolean
branch operands, explicit terminal returns and bounded depth/operations.
A checked Bool function's terminal return may now contain a lazy root
AND/OR tree (including logical NOT over that tree). Lower using exactly
the existing terminal condition continuation algorithm: branch on each
admitted leaf; recurse into the appropriate right side only when required;
return canonical Bool true/false at leaves. Left-to-right evaluation and
first reached trap are preserved, skipped computations are not charged
fuel or shown in the trace. Explicit branch/return operations still cost
fuel as before. No new IR version or opcode, no change to previously
admitted source lowering.

Lazy trees elsewhere keep failing closed: root locals, call operands,
equality operands and Int returns. No general CFG/phi, loops or mutation.
Tree depth, 4096 instruction/module wire/op limits and acyclic call
constraints apply after lowering. Recovery may produce terminal
if/else form with identical canonical instruction structure.
