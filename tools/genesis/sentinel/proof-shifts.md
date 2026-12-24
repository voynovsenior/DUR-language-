# Independent arithmetic argument: ARM64 direct checked signed shift leaves

Scope: baseline ARM64 Mach-O **relocatable object**, one selected ordinary
external function, direct two-argument canonical IR7
`arg 0; arg 1; shl` or `arg 0; arg 1; shr`. The admitted leaf ABI is
two signed i64 bit patterns in X0 and X1, one valid aligned writable non-code
8-byte output pointer in X2 and a valid ordinary X30 return address.
The object has an explicit instruction section/no relocation as required
by the independent ARM64 checker. No claim about source lowering, object
linking, arbitrary shift sequences, the full IR7 module, or checker
implementation correctness. The machine status 1 reports an arithmetic
fault without distinguishing invalid count from signed overflow (the
reference VM distinguishes them).

These are mathematical finite-path arguments based on the specific ARM64
instruction encodings and ABI assumptions. A different sequence, even if
equivalent, should remain unverified under this exact-template profile.

## Pinned trusted fixture and exact observed bytes

Source `fixtures/shifts.dur`:

```dur
int left_shift(int value, int count) { return value << count; }
int right_shift(int value, int count) { return value >> count; }
int main() { return 0; }
```

Compiler: exact Phase18 integrated debug binary SHA256
`ef543fcd17383827d37c0ff23c19d19ca42265b61556ca9369dc07e173e183f7`,
LLVM 19.1.7 optimized arm64-macos relocatable object, via the project's
existing `tools/genesis/llvm/build_object.py`.

| Fixture bytes | SHA-256 |
| --- | --- |
| shifts.dur | bec975af40296c963cea9ef9893a7e7f70464fb1d4abb0362b49918210185d5a |
| shifts.durir | 98c66198bec516f55ecf50764304002674a652f71f5bb2c08c6891fd023a9c7b |
| decoded shifts.macho.b64 (752 bytes) | 31b5f413bec4533ccef98c259f57a3f38fcc2f9a6b7f664441e28cb7520ecb13 |

The object parser reports selected `left_shift` offset 392, length 44,
and `right_shift` offset 452, length 36. Pinned exact words (offsets
relative to the beginning of each function, not object file offsets):

| Offset | Left shift template | Right shift template |
| ---: | --- | --- |
| 0 | f100fc3f CMP X1,#63 | f101003f CMP X1,#64 |
| 4 | 540000a8 B.HI byte 24 | 54000063 B.LO byte 16 |
| 8 | 9ac12008 LSLV X8,X0,X1 | 52800020 MOV W0,#1 |
| 12 | 9ac12909 ASRV X9,X8,X1 | d65f03c0 RET X30 |
| 16 | eb00013f CMP X9,X0 | aa0003e8 MOV X8,X0 |
| 20 | 54000060 B.EQ byte 32 | 2a1f03e0 MOV W0,WZR |
| 24 | 52800020 MOV W0,#1 | 9ac12908 ASRV X8,X8,X1 |
| 28 | d65f03c0 RET X30 | f9000048 STR X8,[X2] |
| 32 | 2a1f03e0 MOV W0,WZR | d65f03c0 RET X30 |
| 36 | f9000048 STR X8,[X2] | — |
| 40 | d65f03c0 RET X30 | — |

The disassembler uses the LSL/ASR aliases for variable-register shift
encoding LSLV/ASRV. Their architectural shift-count mask would normally
discard high count bits. The initial comparisons guarantee validity
before reaching either shift.

## Left shift: proof of signed representability for every argument

Let a and k be the original signed i64 values in X0 and X1. Register
bit patterns are considered unsigned only in the first comparison.

1. CMP X1,#63 is SUBS XZR,X1,#63: C is set on no unsigned borrow,
   and Z is set on equality. B.HI (C && !Z) is taken exactly when
   unsigned(X1)>63. All negative signed k values have unsigned patterns
   >=2^63, so they also take the failure branch. Any invalid k therefore
   jumps from byte 4 to byte 24, sets W0=1 and returns immediately,
   without executing any shift or store.
2. On the other path, 0<=k<=63. LSLV returns the low 64 bits of a*2^k.
   Let r be the signed two's-complement interpretation of those bits.
   This r is exactly some integer multiple of 2^k, including negative
   r, because its lowest k bits are all zero.
3. ASRV X9,X8,X1 sign-extends the result and gives
   q=floor(r/2^k)=r/2^k, an exact integer. Since r fits signed i64,
   q belongs to the interval [-2^(63-k), 2^(63-k)-1]. Also
   r ≡ a*2^k (mod 2^64), so q ≡ a (mod 2^(64-k)).
   That interval contains precisely 2^(64-k) consecutive integers;
   it is one complete set of signed residue representatives. Thus
   q=a if and only if a is in that interval.
4. The mathematical value a*2^k fits signed i64 if and only if a
   belongs to precisely the same interval. Therefore CMP X9,X0 sets
   Z iff the original left shift is representable; no undefined or
   masked invalid count can reach this comparison.
5. B.EQ at byte 20 targets byte 32. If Z is clear, execution falls
   through to W0=1 then RET with no store. If Z is set, the modulo
   representation r is also the exact signed result, MOV W0,WZR
   sets status 0, and STR X8,[X2] writes exactly eight result bytes
   before RET X30.

This covers k=0 (identity) and k=63 (only a=0 or -1 is representable),
as well as all interior counts and signed boundary values. The proof
does not depend on sampling or on LLVM source-level optimization
correctness.

## Right shift: proof of arithmetic floor semantics

CMP X1,#64 sets C exactly when unsigned(X1)>=64; B.LO at byte 4
uses !C to jump to byte 16 exactly for the 64 allowed count patterns.
All negative and oversized counts fall through W0=1 and RET, with
no shift or store. The success path copies original X0 to X8 before
clearing W0. ASRV X8,X8,X1 performs the exact arithmetic right shift
for valid k (k=0 identity, otherwise sign extension), equivalent to
floor(a/2^k) including negative odd a. STR through the unchanged
original X2 writes the unique result and RET returns with W0=0.

For both templates, all paths end in RET X30; there are no other
memory operations. Only caller-clobbered X0/X8/X9/NZCV may be modified;
X1, X2, SP, LR and callee-preserved registers are preserved. Requiring
the exact whole symbol interval, including branch immediates, width
and operands, result store, status register and final RET, is essential.
The proof is conditioned on a valid ordinary ABI call, the independent
object parser, exact validator and architectural model.

## Reproduction and separate execution control

```sh
dur-genesis ir fixtures/shifts.dur --out /tmp/shifts.durir
python3 /path/to/Genesis/tools/genesis/llvm/build_object.py fixtures/shifts.dur \
    --dur /path/to/dur-genesis --target arm64-macos --out /tmp/shifts.o \
    --llvm-bin /path/to/llvm/bin
llvm-objdump -d /tmp/shifts.o
```

Separately generated ARM64 Linux ELF object SHA256
`0dbbc50d493dc3b0b0207fb6d1ac272c8ab5d94d0702ab9dcd14a99ce1569613`
had the same selected instruction words. A statically linked
userspace test using `fixtures/shifts-linux-probe.s` ran under QEMU
10.0.13 on Linux, exit 0: **20 of 20** fixed direct-call numerical
cases, including all count categories, MIN/MAX, valid and
unrepresentable left shifts and sign-extended right shifts. Success
and failure output and adjacent sentinels were checked. This is
separate finite empirical execution of trusted ARM64 ELF, not native
Mach-O or physical Apple Silicon execution, and not the all-input
proof (the mathematical argument above supplies the conditional
all-input property).
