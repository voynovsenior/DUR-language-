# Native Trinity explicit JavaScript vector comparison (experimental)

The actual Rust compiler CLI compares selected pure typed IR8 VM outcomes
with actual generated JavaScript ESM under explicitly pinned trusted
local Node:

```sh
dur typed trinity program.dur --to javascript --vectors cases.durvectors \
  --node /trusted/absolute/node --node-sha256 HEX
```

The same command works through dur-genesis. The canonical ASCII vector
file uses one LF-terminated row per named function followed by zero to
16 space-separated scalar arguments. Values are signed canonical decimal
i64 or lowercase true/false; 1..64 rows; no blank lines, tabs or CR.

```text
DURVECTORS 1
sum 9223372036854775807 1
gate true 0
main
```

The command snapshots regular non-symlink source and vectors, admits
.dur or exact canonical .durir, checks each VM invocation with 65,536
fuel and generates JavaScript from that admitted module. It runs only
a fresh module and fixed driver, no supplied foreign code. The Node
executable is copied to an exclusive private scratch directory while
hashing its bounded bytes; the pin must match before execution. The
child has cleared environment and null stdin, no shell, a ten-second
direct-process deadline and bounded stdout/stderr (128 KiB each).
Pipe readers cannot block the CLI after their two-second receive
deadline. Direct child kill is not process-tree sandboxing. The trusted
host's libraries and runtime dependencies are not attested by this pin.
Host-specific Node installation relocation may fail closed. Only
Unix-like hosts are admitted here, with Linux acceptance performed.

A JSON report on stdout includes byte hashes and typed per-row
observations, plus mismatches, status and explicit proof:false.
MATCHED_TESTS exits 0, FAILED exits 1 with observed divergences,
UNSUPPORTED exits 2 on invalid input, backend/runtime failure, unknown
VM outcome or bounds. Both primitive Bool/i64 and checked arithmetic
trap categories compare exactly; wrong generated output cannot be
silently counted as a match. No original files are written; --out is
not supported. This is finite behavioral testing, not mathematical
equivalence, machine certification, OS isolation or general transpiler
correctness. Read-only data path prechecks and scratch assume an
operator-controlled filesystem, not hostile concurrent path replacement.

The previous stdlib Python JSON-vector driver remains available and
separate. Run the new actual CLI qualification with:

```sh
python3 tools/genesis/qa/acceptance57_trinity_native.py --genesis path/to/dur-genesis \
  --dur path/to/dur --node /absolute/node --report evidence.json
DUR_TRINITY_TEST_NODE=/absolute/node DUR_TRINITY_TEST_NODE_SHA256=HEX \
  cargo test --locked --bin dur-genesis actual_node_mutation_control -- --ignored
```

The deliberate mutation seam exists only in Rust test code; it is not
a public command or a way to execute arbitrary foreign source.
