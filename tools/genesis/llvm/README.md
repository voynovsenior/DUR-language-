# Turbo: first Genesis LLVM object path

`dur-genesis llvm INPUT.dur --target arm64-macos --out example.ll` writes standalone LLVM IR. LLVM is not required on the machine that runs this command. To additionally verify the LLVM module and lower it to a real relocatable object, install the LLVM tools **opt** and **llc** (tested on 19.1.7):

```sh
python3 tools/genesis/llvm/build_object.py tools/genesis/llvm/fixture.dur \
    --dur target/debug/dur-genesis --target arm64-macos --out fixture.o
```

Use `--llvm-bin /path/to/llvm/bin` if the installation is not in PATH. Options are `arm64-macos` (Mach-O/macOS 11 deployment target), `arm64-linux` and `x86_64-linux` (ELF). This is an object generator, not an installer or platform SDK. It does not sign, link or launch the output. Existing destinations are never overwritten. Only module input accepted by the Genesis parser/IR verifier reaches LLVM; no free-form flags/shell are involved.

C ABI: a DUR `int sum(int a,int b)` becomes
`int32_t dur3_sum(int64_t a, int64_t b, int64_t *out);`. `out` must point to a valid writable, 8-byte aligned integer, even if the caller expects overflow. The caller owns its storage. On success the status is 0 and `*out` holds the answer. Checked operations branch to return 1 on overflow (including unary negation of the minimum value); failure does not store to `out`. No runtime library, IO or callbacks are needed for this profile.

```sh
python3 tools/genesis/llvm/smoke.py --dur target/debug/dur-genesis
```

Smoke verifies LLVM modules, checks three platform object headers, then links and executes the current host object (Linux x86_64/ARM64 or Darwin ARM64) against a Python arbitrary-precision oracle. Results from other targets are strictly cross-compilation, not hardware execution. LLVM's IR verifier checks well-formedness, **not** semantic equivalence, memory safety of a caller, or absence of LLVM bugs. A `.o` alone is not certified.

ARM64 Linux can also run independently of native x86-64 ABI checks, without a Linux sysroot or libc. After building `arm64-linux.o` from the supplied fixture:

```sh
llvm-mc -triple=aarch64-unknown-linux-gnu -filetype=obj tools/genesis/llvm/arm64_linux_probe.s -o probe.o
ld.lld -m aarch64linux -static -e _start probe.o arm64-linux.o -o probe-arm64-linux
qemu-aarch64 ./probe-arm64-linux
```

Exit 0 means four direct call-and-check cases passed: multiply, minimum negation overflow, an overflowing intermediate which would otherwise cancel, and a nested expression. A nonzero exit identifies the first failing case (1–4). This is Linux userspace emulation, not macOS or physical M5 execution.

## IR2: immutable local bindings and acyclic direct calls

IR2 local bindings preserve checked evaluation even if a binding is never
referenced. Locals are SSA values. Each call consumes its arguments in source
order, passes a private aligned stack slot for the result, tests the return
status and reads that slot only after success. An error in a callee returns
status 1 without initializing the caller's result pointer. The core validates
the graph and resource bounds before LLVM emission; the output is linked with
the matching generated definitions, not externally substituted symbols.

Run the additional acceptance profile:

```sh
python3 tools/genesis/llvm/smoke_ir2.py --dur target/debug/dur-genesis
```

The same ARM64 Linux freestanding process described above can use
`fixture-ir2.dur` and `arm64_linux_probe_ir2.s`, with four direct checks:
square(7) -> 49 via the main binding, nested call overflow, argument order,
and overflow in an unused initializer. Neither LLVM module verification nor
QEMU execution constitutes formal proof of this entire call graph.

## IR3: signed comparisons and lazy conditional returns

Signed equality/ordering comparisons compile to LLVM `icmp`. The branch
consumes the comparison and emits separate true/false control-flow blocks;
the unselected return arm does not execute. Common immutable bindings
remain SSA values dominating both arms. Errors during condition computation
or the chosen arm return 1, with no store to the caller's result.

Run `python3 tools/genesis/llvm/smoke_ir3.py --dur target/debug/dur-genesis`
for boundary-vector checks of all six comparison operators, condition
overflow, and lazy branch selection. Use the same freestanding procedure
with `fixture-ir3.dur` and `arm64_linux_probe_ir3.s` to check five cases
under Linux ARM64 emulation, including overflow in an unselected arm,
condition overflow, and signed negative ordering.

### Nested terminal branches (IR4)
`python3 tools/genesis/llvm/smoke_ir4.py --dur /path/to/dur-genesis --llvm-bin /path/to/llvm/bin`
verifies LLVM text, emits x86-64 ELF, AArch64 ELF and arm64 Mach-O objects, checks
their target headers, and links/runs the host object against an independent
checked-integer oracle. The fixture distinguishes nested true/false arms and
overflow in a selected leaf, in a nested condition, and in an unselected
subtree. On failure it checks the status and the unchanged output sentinel.
Cross-emission alone does not demonstrate execution on the target machine.

For a separate AArch64 Linux execution check, repeat the static `llvm-mc`,
`ld.lld`, and `qemu-aarch64` example above with the object built from
`fixture-ir4.dur` and the probe source `arm64_linux_probe_ir4.s`. Eight cases
cover all four decision-tree leaves, overflow output preservation, skipped
and evaluated nested conditions, and signed negation. Exit 0 means success.

### Signed division and remainder (IR5)

`python3 tools/genesis/llvm/smoke_ir5.py --dur /path/to/dur-genesis --llvm-bin /path/to/llvm/bin`
checks all three relocatable object targets with LLVM and compares host calls
against integer quotient/remainder oracles (truncation toward zero). Both
operators reject division by zero and INT64_MIN/-1, including remainder.
The conditional guard must prevent execution of an unselected failing arm.
Any arithmetic failure returns status 1 without writing the output.

The static AArch64 Linux example can likewise use `fixture-ir5.dur` and
`arm64_linux_probe_ir5.s`; exit 0 means all eight direct calls passed,
including signed remainder, both arithmetic traps, call propagation, and
lazy guard behavior. This is Linux userspace emulation, not an M5 test.

### Signed bitwise operations (IR6)

`python3 tools/genesis/llvm/smoke_ir6.py --dur /path/to/dur-genesis --llvm-bin /path/to/llvm/bin`
checks native host and cross-generated object code for `& | ^ ~`. The
two's-complement i64 bitwise operations are total; prior checked arithmetic
retains status 1 and leaves the output untouched on failure. The separate
`arm64_linux_probe_ir6.s` can be linked with the AArch64 Linux object of
`fixture-ir6.dur` for eight direct-call checks in userspace emulation.

### Checked signed shifts (IR7)

`python3 tools/genesis/llvm/smoke_ir7.py --dur /path/to/dur-genesis --llvm-bin /path/to/llvm/bin`
checks generated LLVM objects and native numeric ABI results. A count outside
0..63 fails before shifting. Left shift fails if the mathematical product
is outside signed i64; right shift uses signed arithmetic floor semantics.
The ABI returns status 1 and preserves the output on arithmetic failure.
The standalone oracle checks all 64 valid counts, invalid counts, signed
representability boundaries, compound arithmetic and lazy selection.
