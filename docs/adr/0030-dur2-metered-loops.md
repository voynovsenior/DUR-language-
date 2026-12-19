# ADR 0030: explicit DUR2 portable integer loop profile

Status: bounded development profile built on ADR 0023. DUR0 and DUR1 retain their existing formats, rules and commands; backward jumps are not silently reinterpreted in DUR1.

DUR2 adds an opt-in source path: `dur check-loop SOURCE` and `dur build-loop SOURCE OUTPUT`. Source has one `int main()`, immutable `int`/ `int64` declarations, explicit `mut int` declarations, assignment to mutable locals, integer arithmetic, local blocks, `if`/optional `else`, `while`, `break`, `continue` and `return`. Conditions use the DUR1 convention: integer zero is false, any other integer is true. Both arms are checked, and every continuing source path must have an explicit return. Declarations are initialized before use; each block controls lexical visibility, definitions do not become visible inside their own initializer, and reachable source after terminal statements is not silently discarded. No comparisons, Boolean type, calls, host I/O, shared state, or recursion are in this compiler profile.

The wire is magic `44 55 52 32`, then one little-endian `u32` local slot count (0..256), a nonempty instruction stream, and a single final `00` sentinel. DUR1 instructions are retained. The register operands still reference strictly earlier instruction ordinals; only value instructions write an implicit register at their own ordinal. DUR2 adds `07 <slot:u32>` (load a local into the current register) and `08 <slot:u32> <register:u32>` (write one local, producing no register). Every register and local contains exactly one signed 64-bit integer; no reference, pointer, or tag conversion exists. Mutable wire slots are independent of source-level immutable bindings. Repeated execution overwrites an instruction's implicit result; registers and slots retain their values until overwritten, and every invocation starts with no initialized location.

Unlike DUR1, both jump instructions accept any existing instruction ordinal, including earlier ones and self. Verify the complete wire, reject structural dead code or fall-through, and prove that every read is initialized along every path from entry, including back edges. The monotone, intersection-based worklist revisits nodes when new paths remove a definite-init fact. Neither uninitialized registers/locals nor invalid targets can be read simply because a runtime condition ordinarily skips them. Full verification limits: 10,000 instructions, 100,000 wire bytes, 256 slots, and 20,000,000 charged verification word-steps.

`dur verify FILE.durb` and `dur run FILE.durb` detect the wire version; `dur run FILE.durb --fuel N` provides an explicit nonnegative budget no higher than 1,000,000. Default fuel is 10,000. Every executed instruction, including jumps and returns, costs one unit, charged before evaluation. Exhaustion is a deterministic trap. A proved-valid wire graph need not terminate by itself; fuel is the termination bound. An arithmetic or fuel trap produces no returned value, host call, persistence or mutation of any caller-owned state.

This is not a blockchain VM certification, a consensus specification, a portable implementation of all DUR Next constructs or a promise of future fuel schedule compatibility.

For example:

```sh
dur check-loop examples/portable_loop.dur
dur build-loop examples/portable_loop.dur portable_loop.durb
dur verify portable_loop.durb
dur run portable_loop.durb --fuel 239
```

This example returns `42` and consumes exactly 239 instructions. A budget of 238 traps before completing the return.
