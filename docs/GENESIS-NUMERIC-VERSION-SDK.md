# Numeric version SDK

The DUR module `examples/genesis/version/numeric_version.dur` implements a reusable pure parser and comparator for canonical numeric package versions. It matches the grammar of the existing local DPM numeric triples: exactly three unsigned decimal components, each bounded to 0..4294967295, separated by periods. Leading zeros, signs, empty fields, Unicode digits, whitespace, prerelease and build metadata are not accepted. This is intentionally a numeric subset, not a full SemVer implementation.

`compare(Bytes left, Bytes right)` returns `Result<int,int>` with -1, 0, or 1, using numeric rather than text comparison. `parse(Bytes)` returns an IntVec of exactly three fields. Error 190 is invalid syntax, 191 is component overflow. Syntax takes precedence within each input, with left input evaluated before right. Both are pure, bounded to 32 bytes per version, with no I/O. The demo reads one local input using a scoped storage capability, compares two versions separated by the ASCII vertical bar, and prints a result. Its frame error is 192.

Reproduce actual native checks using `python3 tools/genesis/qa/numeric_version_oracle.py PATH_TO_DUR_NEXT`.
