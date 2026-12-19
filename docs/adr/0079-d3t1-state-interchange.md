# ADR 0079: D3T1 text interchange for DUR3 state

`dur export-dur3-state-text INPUT.d3s NEW.d3t` and
`dur import-dur3-state-text INPUT.d3t NEW.d3s` convert between the existing
canonical D3S1 snapshot and its lossless canonical text representation.
D3T1 is an interchange format for operators and tools, not a bytecode
version or a format accepted directly by the VM.

The byte grammar is `D3T1 LF count LF` then exactly `count` occurrences
of `slot LF`, with no bytes after the last LF. All bytes are ASCII. LF is
byte 10; there is no BOM, CR, blank separator, comment, or optional whitespace.
Count is a decimal integer 0 through 256, spelled `0` or `[1-9][0-9]{0,2}`.
A slot is `0` or `-?[1-9][0-9]{0,18}`, with the signed i64 range enforced
after lexical validation. In particular neither `+1` nor `-0` is canonical.
Count zero is exactly `D3T1\n0\n`.

The size limit is 5,385 bytes, attained by 256 copies of i64::MIN.
Malformed inputs are rejected before creating an output. Diagnostics carry
a zero-based byte offset at the malformed line (invalid header/oversize:
0, line-count discrepancy: first missing or extra line). On success, the
CLI prints `OK` and publishes one complete new regular file through the
same no-overwrite staging path as the binary snapshot command. On failure it
exits nonzero and prints no success token. Read/write obey the local
filesystem behavior documented for D3S1. The input is never edited.

A binary-to-text-to-binary round trip preserves every admissible D3S1 byte.
A text-to-binary-to-text round trip preserves every admissible D3T1 byte.
VM instruction semantics, fuel, outcomes and old binary CLI commands are
unchanged. Cross-build tests check an old and new portable VM replaying the
same imported D3S1 snapshot, not an old VM accepting D3T1 directly. No
authentication, distributed agreement, or stable release is claimed.
