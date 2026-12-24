# Genesis: independent IR4 release checks

The Python driver uses only public CLI commands, not the Rust frontend or
validator as an oracle. Its fixed expected instruction list includes seven
absolute branch/return boundaries, a root binding and a separately charged
caller. Source and serialized inputs must report the same exact path, including
the operation that trapped; an unselected overflow must never execute.

```sh
cargo build --bin dur-genesis
python3 tools/genesis/qa/acceptance7.py target/debug/dur-genesis \
  --reference /path/to/previous/dur-genesis
GENESIS_SENTINEL_DUR="$PWD/target/debug/dur-genesis" \
  python3 -m unittest discover -s tools/genesis/sentinel -p 'test*.py'
```

The optional reference is a separately built older compiler, e.g.
`418325e78f1ca7393d944e287d18412ebb8b7296`. With it, this suite compares
all three old canonical profiles byte-for-byte, in addition to the checked-in
golden IR1/3 fixtures. Without it, the three cross-binary comparisons are
skipped. Wire and source each exercise the 16-versus-17 depth boundary.
Malformed trees may not create output files; a valid translation may not
replace an existing output.

Shield reports a static upper bound, not an exact path estimate: the fixture
costs at most 31 (28 operations in the callee and three in its caller); the
default path actually charges 17. Time Machine checks navigate captured
snapshots across a branch discontinuity, not reversed native execution.
Sentinel separately tests a canonical, genuinely compiler-replayed IR4 program
against an older verified leaf that returns the very same value. Neither a
matching observable result nor matching source lowering confers machine-code
certification. These tests run on the host and do not establish native M5
execution, OS isolation or proof of arbitrary-program equivalence.
