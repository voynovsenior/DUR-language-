# ADR 0064: bounded compile-time scalar dataflow verification

The development deterministic native profile limits the scalar IR verifier's
fixed-point work to **1,048,576 units per linked program**, not per function or
source file. Exactly the limit is admitted if all other checks pass. Exhaustion
is an admission error before emission; the tool never skips verification. This
is distinct from runtime ticks, DUR2/DUR3 fuel and the ordinary native profile.

One fixed-size u64 word covers 64 definite-initialization slots (the last word
is zero-padded). Verification consumes the following units, before the work:

- Function setup: one per block, initialization word, and parameter.
- Each block visit including revisits: one, plus the incoming operand stack
  length, initialization word count, and instruction count.
- A call additionally charges its parameter count for signature checking.
- Each outgoing edge, including an already-seen edge: one, plus the outgoing
  stack length and initialization word count for comparing/copying state.

The FIFO worklist holds a block number at most once at any instant. First
discovery saves a copied incoming stack and word mask; later merges intersect
masks and require identical stack shapes. A strict loss of initialization
re-enqueues the target if it is not already pending. With the setup and edge
charges, state copies, edge joins and repeated instruction/call scans are
linear in the work budget. Queue/visited metadata is linear in the block count;
saved stacks and masks together have at most the budget's worth of elements.
The subsequent metering-cycle check takes a separate linear pass over the
already verified graph. These are structural bounds, not RSS, elapsed-time or
whole-compiler guarantees. Source parsing, IR lowering, code generation and
host toolchains are outside this bound. This is not stable-gate attestation.
