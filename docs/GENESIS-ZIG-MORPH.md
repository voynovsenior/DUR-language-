# Zig typed Morph export (experimental)

The supported typed IR8 scalar profile can be exported to editable Zig:

```sh
dur-genesis typed convert program.dur --to zig --out program.zig
zig build-exe program.zig -O ReleaseFast -femit-bin=program
./program
```

Qualification pins official Zig 0.14.1 (Linux x86_64). The generated
file is both a standalone executable source and an importable Zig module:

```zig
const d = @import("program.zig");
const std = @import("std");

pub fn main() !void {
    const n: i64 = try d.dur_fn_add(@as(i64, 2), @as(i64, 3));
    try std.io.getStdOut().writer().print("{d}\n", .{n});
}
```

Public dur_fn_ functions are exact-type generic wrappers, which use
@TypeOf at compile time. i64 parameters accept only i64, not other
integer widths, bool, or untyped comptime integer literals. Explicit
in-range @as(i64,...) is required for literals. Bool accepts only bool.
Wrong arity is rejected by the Zig compiler. Internal primitive
implementations are not exported. The public return types are
DurError!i64 and DurError!bool, with stable tags Overflow,
DivisionByZero, and InvalidShift. Imported callers use try/catch and
inspect the error tag. The standalone entry prints the decimal DUR
main result or emits "DUR: arithmetic trap" only to stderr and exits 1.

Checked add/sub/mul use Zig's explicit overflow builtins rather than
build-mode-dependent arithmetic. Negation is checked subtraction.
Division and remainder guard zero and MIN/-1 and use @divTrunc/@rem.
Shifts guard 0..63 before converting the count, perform signed left shift
in representable i128 and check the i64 result before narrowing; signed
right shift is arithmetic. Bitwise operations and Bool retain their
native exact types. Generated code preserves eager operation order,
checked unused bindings and selected terminal/lazy branches, in both
Debug and ReleaseFast. The module does not claim general Zig import,
metadata-backed recovery, host or VM fuel enforcement, or machine proof.

The qualification uses actual compiled Zig programs and separate typed
consumers, strict compile-fail cases, both Debug/ReleaseFast, independent
signed integer oracle and VM with dense shift and near-boundary product
vectors, and compares all prior supported output/wire bytes exactly.

## Reproduce the compiler pin

The official Linux x86_64 Zig 0.14.1 archive from the upstream download
index is available at:

https://ziglang.org/download/0.14.1/zig-x86_64-linux-0.14.1.tar.xz

Upstream index: https://ziglang.org/download/index.json

Archive bytes: 49086504
SHA-256: 24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c
Extracted zig executable SHA-256:
9df4f1d2eaa7c6ee7649d0e13853ad40deed5d94e643e9ff2a2bab52ffd9feee

The actual gate checks this executable digest and version and uses an
explicit local/global cache. The upstream archive retains its original
licensing and is not embedded in DUR. Finite tests are not mathematical
proof.
