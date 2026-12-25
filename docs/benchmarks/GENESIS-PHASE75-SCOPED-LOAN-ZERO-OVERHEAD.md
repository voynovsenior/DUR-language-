# Phase75 scoped loan artifact equivalence

This is a small empirical zero-extra-code check, not a universal proof or runtime timing.
Exact Phase75 compiler `25e5673ceb2d9c14bb3dff2f62d08ed804b3ecba2fb651f2bbc11cfab54feefa`
and pinned LLVM 19.1.7.

Four pairs of checked scalar source functions were compiled in separate files:
exclusive scoped loan vs direct update, shared reborrow vs scalar snapshot,
nested local owner vs direct scoped update, and sequential exclusive/shared
loans vs direct scalar operations.

Across x86_64 Linux, AArch64 Linux and AArch64 macOS, each pair produced
**byte-identical emitted LLVM IR and compiled object** (12 target-pair
comparisons). Both actual Linux x86_64 native functions and both source VM
routes were independently compared with checked Python integer semantics
over 81 edge pairs each: 648 actual native and 648 VM observations, zero
discrepancies, including no-store output on overflow. AArch64 objects were
cross-compiled, not executed. These four bounded scalar cases demonstrate
zero additional emitted code for the tested loan abstraction, not a general
performance result or proof of arbitrary lifetime, alias or machine correctness.

Raw [JSON](phase75-scoped-loan-zero-overhead.json) contains tool/object digests
and object sizes. Reproduce:

```sh
python3 tools/genesis/bench/scoped_loan_zero_overhead.py \
  --dur target/debug/dur-genesis --llc /usr/lib/llvm-19/bin/llc \
  --report /tmp/scoped-loan-zero-overhead.json
```
