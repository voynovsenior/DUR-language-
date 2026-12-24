# Native differential checks for the bounded source importers

Run from the root of the repository, using a built Genesis CLI and real
Clang with UBSan and Rust compiler:

```sh
python3 tools/genesis/import_native.py --dur target/debug/dur-genesis \
  --clang clang --rustc rustc
```

The two fixed fixtures are hand-authored scalar C and Rust fragments,
not generated DUR target source and not accompanied by DURIR metadata.
The test imports both independently via `import-source`, then calls the
resulting DUR source in the reference VM and compares all results with
Python's arbitrary-precision integers and explicit signed-i64 bounds.

A separate, trusted test wrapper executes the original fragments using
native toolchains. C and Rust are compiled at optimization levels 0 and
2; C uses Clang `-fsanitize=undefined -fno-sanitize-recover=all` and Rust
uses explicit checked operations, with compiler overflow checking turned
off in the optimized build to distinguish explicit checking from debug
defaults.

The fragment's `main` is an i64-valued function rather than a platform
program entry point. The C wrapper renames it and supplies ordinary
C `int main(int, char**)`; the Rust wrapper includes the fragment as a
module and supplies ordinary Rust `fn main()`. Neither wrapper is
passed to the importer.

**Defined C executions:** exact numeric equality is required. Overflow
cases are *not* defined C behavior and do not establish C-to-DUR
equivalence: the current test expects UBSan to identify these fixture
cases as undefined and DUR to trap under its own checked semantics.
Rust's explicit checked arithmetic and unwrap contract is compared
for successful values and overflow trap classes (not panic strings or
process exit codes, which differ intentionally).

The harness accepts tool paths, not arbitrary supplied source. The
fixed checked-in fixtures are trusted test programs, never downloaded
or taken from the user's projects. A successful bounded test matrix
is not a universal proof of source import compatibility.
