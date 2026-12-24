# Typed Genesis IR8 LLVM backend preview

The separate selected typed command
`dur-genesis typed llvm INPUT --target x86_64-linux|arm64-linux|arm64-macos`
emits actual LLVM text for canonical DURIR 8 i64-bool-checked. Historical
`dur-genesis llvm` and dur3_* symbols are not changed.

## Typed ABI (dur8_*)

Each symbol returns an i32 status. Integer inputs are signed i64.
Boolean inputs are C uint8_t (LLVM i8 zeroext), required to be exactly
0 or 1. The entry guard rejects each other byte before conversion to
internal i1. Language Bool is not integer truthiness. Ordered comparisons
are signed integer comparisons; bool equality and inequality operate
on i1, and logical NOT uses xor i1, true.

The final out pointer refers to valid writable aligned storage of the
**declared return type**: C int64_t (8-byte alignment) for Int, or
uint8_t (1-byte alignment) for Bool. Bool results are zero-extended
to exactly one canonical byte 0 or 1. Status 0 means the selected
result was stored. Status 1 means an invalid bool byte or a checked
arithmetic fault, and the caller's output is not written. Invalid
count, division by zero and overflow are all collapsed to this native
status; the typed reference VM can report distinctions. Call sites
propagate nonzero status, allocate correctly typed return temporary
storage, and convert only canonical bool results from i8 into i1.

Example signatures (from fixture-ir8.dur):

```c
int32_t dur8_flip(uint8_t a, uint8_t *out);
int32_t dur8_select_num(uint8_t take, int64_t a, int64_t b, int64_t *out);
int32_t dur8_signed_less(int64_t a, int64_t b, uint8_t *out);
```

As in the old ABI, valid caller memory is assumed; this is not a proof
of memory safety for arbitrary callers or a machine-code certificate.

## Qualification

```sh
python3 tools/genesis/llvm/smoke_ir8.py --dur target/debug/dur-genesis \
  --llvm-bin /path/to/llvm/bin
```

The test explicitly calls the typed CLI, uses LLVM opt to check IR
well-formedness, generates three native relocatable object formats via
llc, and on a supported host compares the linked ABI against independent
Boolean/integer oracles. It checks all possible unary Boolean byte
inputs (including invalid 2..255), additional mixed inputs, one-byte
versus eight-byte stores, unchanged output and adjacent sentinels on
failure, typed calls/locals/branches, checked arithmetic and lazy
conditions. Cross objects do not prove execution on the targeted OS or
physical Apple Silicon. No Sentinel claim for this typed profile.
