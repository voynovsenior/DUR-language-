# ADR 0111: explicit read-only invocation arguments for DUR3

`dur run-dur3-args-v1 PROGRAM.durb STATE_IN.d3s ARGS_IN.d3s NEW_STATE.d3s [--fuel N]`
uses the existing verified DUR3 program and two canonical D3S1 input files.
It does not add a bytecode or snapshot format. The first file contains the
persistent state prefix. The second contains a read-only argument suffix.
The two counts must sum to the program's exact slot count (at most 256).
Either count may be zero. In source, put persistent parameters first,
with `mut` only where needed, then unmarked integer arguments. The
caller chooses the boundary; a raw DUR3 program does not declare it.

Before any instruction executes, the ordinary verifier checks the entire
program and the argument ABI checks **every** verified store target. A
store to an argument slot rejects the request even if it is behind an
untaken branch, even if its value would be unchanged, and even with
zero fuel. The first such instruction in increasing wire order is
reported with zero-based concatenated slot index, instruction number,
and embedded-program byte offset. A malformed request is an error,
not a metered rollback outcome.

Execution starts with concatenated prefix and suffix values on a private
copy. Only the persistent prefix is returned and published on success.
The caller's two input files stay unchanged. A runtime trap drops all
staged writes and publishes nothing. Outputs use ordinary DUR3's synced,
same-directory no-overwrite publication. Existing DUR3/D3S1/D3B1 APIs,
instructions, tariffs and rollback behavior are unchanged. The new
static input checks neither consume nor refund VM fuel.

The CLI reports exactly one compact newline-terminated JSON outcome for
an admitted execution, with this field order (the return value is always
a decimal string). A request or publication error exits nonzero and
writes no outcome.

```json
{"profile":"dur3-args-v1","outcome":"committed","value":"42","fuel_used":6}
{"profile":"dur3-args-v1","outcome":"rolled_back","trap":1,"pc":5,"offset":41,"fuel_used":5}
```

The suffix is nonpersistent, **not confidential**: the program can read
it and deliberately expose values via the return value or state updates.
This added caller contract does not authenticate inputs, link arguments
into batch replay, or certify distributed consensus or a stable release.
