# Sentinel L5 — two-input bitwise compositions (experimental)

Profiles `dur3-l5-ir8-bitwise-composition-macho-arm64-v1` and
`dur3-l5-ir8-bitwise-composition-elf-x86_64-v1` admit exactly seven
canonical IR8 stack expressions of two signed i64 arguments:

* (a & b) ^ b
* (a | b) ^ a
* (~a) & b
* (~a) | b
* ~(a ^ b)
* ~(a | b)
* ~(a & b)

No branches, calls, locals, shifts, arithmetic, arbitrary expression
trees or arbitrary machine code. Trivial main is required in inventory
but is not a selected leaf. All other functions must follow admitted shapes.

For each selected function, require exact emitted machine bytes and complete
symbol interval, separate strict metadata and relocation checks, with no
text relocation. ARM64 templates use BIC, ORN, EON, ORR, EOR, AND, MVN as
applicable, status zero, STR X8,[X2] and RET. x86-64 uses NOT, AND, OR,
XOR and exactly one store from RDI or RSI to [RDX], status EAX zero, RET.
The optimization of (a & b) ^ b into (~a) & b is not entrusted solely
to the expected template mapping.

After exact-byte admission an independent interpreter evaluates source
stack operations and separately decodes selected machine instructions
into four-row Boolean truth tables at (a,b)=(0,0),(0,1),(1,0),(1,1).
Each supported instruction acts identically and independently on each
of 64 bit positions (no carries, permutation or width change). Equality
of four truth-table rows therefore covers all two-input 64-bit patterns,
under the exact machine instruction model. The interpreter also requires
one result store, zero status and a terminal return. This is a finite
per-bit equivalence proof specific to admitted bitwise functions and
the modeled operations, not a general machine-code verifier. A deliberate
wrong expected-template mapping and matching wrong bytes are separately
rejected by the truth-table proof. Ordinary tests alone are not this proof.

ABI assumptions: valid return address/stack, aligned writable 8-byte
result pointer disjoint from code and live stack. Nonselected symbol
semantics, alignment gaps, linked code, unwind semantics, source
correctness, arbitrary memory/address validity, interrupts, fuel/trace,
native ARM execution and whole-program correctness are outside scope.
No general certificate. Alternative layouts not covered by exact
admitted templates fail closed.

Direct CLI:

    python3 tools/genesis/sentinel/sentinel_typed_bitwise_composition.py input.durir output.o f --target x86_64-linux

Integrated report profiles:
`x86-i64-bitwise-composition` and `arm64-i64-bitwise-composition`.
Report VERIFIED remains scoped, certified=false and certificate=null.
The machine receipt includes the explicit four Boolean output rows.

Actual LLVM19 fixture and both real regeneration paths checked; all 1,664
selected instruction bit mutations, every truncated prefix, malformed
IR and cross-target objects refused. 56 selected per-bit truth-table rows
(7 functions × 2 targets × 4 input combinations) checked against
independent Boolean oracle. Actual native Linux x64 and original VM
compared independently on 1,183 signed input pairs (including endpoints
and alternating bit patterns). Only exact trusted fixture objects are
executed by native test.
