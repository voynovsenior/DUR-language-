# Bounded nonterminal scalar branch loans

Typed IR8 now admits one root nonterminal if/else containing scalar local loans, followed by a common loan-free scalar continuation. Its original source type and CFG ownership checks run before any transformation. Each branch is kept as a private lexical block followed by its own copy of the common continuation; the existing selected branch helper lowering executes only one arm and then its continuation. The existing scalar scope/mutation lowering removes branch private bindings, preserves eager checked operation order and keeps updated scalar owners available to the tail.

The bounded profile permits at most 16 source statements per arm and 16 in the loan-free tail, with existing helper/capture/loan limits. No branch loan escapes, no new reference ABI, general RAII/destructors, loops, nested loan joins, arbitrary aggregate ownership, or unsafe pointer model is added. Existing terminal loans retain exact prior IR bytes.

See native/VM oracle and Rust tests for conditional arithmetic, Bool mutations, branch-local binding lifetimes and rejection of original conflicts.
