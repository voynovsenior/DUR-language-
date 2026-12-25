# Typed Morph Swift export-only (experimental)

`dur-genesis typed convert INPUT.dur --to swift --out DurProgram.swift` exports the validated checked IR8 scalar profile to editable Swift 6 source. The existing typed IR8 wire, prior importers and prior exporters are unchanged. Public functions use exact `Int64` and `Bool` types, unlabeled arguments (`try dur_fn_add(a,b)`), and throw `DurTrap` on overflow, division by zero or invalid shifts. Swift can contextually type integer literals; typed `Int`/other incompatible argument values are not silently converted. Arithmetic uses `addingReportingOverflow`, `subtractingReportingOverflow`, and `multipliedReportingOverflow`, explicit MIN/-1 and div0 guards, bounded shift count and left-shift representability check. Direct calls and eager operations are sequenced, and terminal branches execute only the selected branch.

Standalone on a Swift 6 Linux/macOS toolchain:

```sh
swiftc -parse-as-library -swift-version 6 DurProgram.swift -o dur-program
./dur-program
```

The `@main` entry prints the Int64 result, or reports `DUR: arithmetic trap` to stderr and exits 1. For a separate Swift driver, define `DUR_LIBRARY` to omit the generated entry point:

```sh
swiftc -D DUR_LIBRARY -parse-as-library -swift-version 6 DurProgram.swift Driver.swift -o driver
```

`DurTrap.rawValue` is `overflow`, `division_by_zero` or `invalid_shift`. Standalone error output uses Glibc/Darwin; this phase does not claim Windows Swift, arbitrary Swift import, Swift binary metadata import, generalized app migration, FFI proof, or machine certification. Actual initial native qualification uses official Swift 6.2.3 Debian12 x86_64 compiler/runtime on Linux, Debug (`-Onone`) and Release (`-O`), strict compiler warnings, independent Python bigint oracle, DUR VM, intentional semantic mutant, wrong-type/arity compile refusals, standalone success/trap, source/IR identity, and old exporter/wire exactness. macOS native execution is not established by Linux results.

Official tool archive: `https://download.swift.org/swift-6.2.3-release/debian12/swift-6.2.3-RELEASE/swift-6.2.3-RELEASE-debian12.tar.gz` (1,007,997,754 bytes; SHA256 `d47b7416f68e75b3b8ed538c939dc6e5a9e9a8de2d605389661d2ef31e75b772`). Detached `.sig` validated using official `https://www.swift.org/keys/all-keys.asc`, PGP `VALIDSIG 52BB7E3DE28A71BE22EC05FFEF80A866B47A981F`. This is a verified signature against the official published key, not separate trust web certification. Selected compiler/runtime components totaled 1,055,971,330 regular bytes and 1,034 members; full distribution not installed. Exact tool pins and native gate are in `tools/genesis/qa/acceptance63_swift.py`.
