# ADR 0002: portable experimental compiler
DUR0 is an experimental register bytecode, not the consensus DVM or native ABI. Little-endian i64 literals and u32 backward register references; each instruction appends one register. Opcodes 1 literal, 2 copy, 3 negation, ASCII arithmetic operators, 0 end. Final register is result. Checked arithmetic; no host calls; bounded input and instruction count. CLI dur builds and runs bytecode; legacy durc retained. No claim of full language support. Artifacts are CI binaries, not signed installers.

The DUR0 wire encoding is unchanged. The bounded decoder now verifies the
entire instruction stream into an opaque, typed register program before
execution; `dur verify FILE.durb` runs only that pass. See the
[executable-subset format and limits](../specification/DUR0-legacy-bytecode.md).
