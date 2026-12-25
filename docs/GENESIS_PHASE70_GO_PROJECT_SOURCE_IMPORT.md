# Experimental source-only Go multi-file project import

Use `dur-genesis typed project import-source DIR --from go --manifest-sha256 HEX --into NEW_DIR` to import independently pinned actual Go source files into an editable, locked and built typed DURPROJECT3. The input directory must contain only `go.import` and the explicitly listed 2–8 Go source files. The manifest consists of canonical ASCII LF-terminated rows:

```text
GOSOURCEPROJECT 1
name demo
version 0.1.0
package durproject
entry main.go <SHA256 of main.go>
module lib.go <SHA256 of lib.go>
```

Replace placeholders with exact lowercase SHA256, then independently pin the whole manifest SHA256. Module names are sorted and unique; source basenames start with lowercase ASCII and contain only lowercase ASCII letters/digits before `.go` (portable names, no platform-dependent Go suffixes). All sources have `package durproject` and complete declarations. A non-main package allows an ordinary nullary `func main() int64` entry valid in actual Go. Modules are parsed independently in lexically sorted order, then entry; calls must target earlier admitted declarations within this order. The main entry must appear only in entry file. Cross-file token splicing, duplicate names, package mismatch, comments/build directives, imports, unresolved/forward calls, shadowing, arbitrary dependency resolution and unsupported syntax/semantics are refused. Existing source-only Go importer checked semantics are reused: explicit i64/Bool types, static checked arithmetic witnesses with no unchecked Go overflow coercion, signed bitwise, supported bounded literal ranges/joins. Original Go source is not executed or compiled during import. Input size and tokens are globally bounded (64KiB and 8192 tokens). The normal DUR frontend checks translation across all source units before publishing.

Output must be a new directory outside the source root, with an existing parent. Existing paths are never overwritten. The importer writes a `dur.project`, corresponding `.dur` source units, canonical `dur.lock`, and `project.durir`. The output is a checked DPM3 project, not the original Go file bytes/comments or an arbitrary Go project. JSON receipt `genesis-typed-go-project-source-import-v1` records source manifest/file digests and DUR manifest/lock/IR/file digests, exact source membership, source-only/locked booleans, executed/proof false. It does not claim cryptographic signature authentication or mathematical equivalence. The caller must independently obtain the expected source manifest pin; source snapshot/pin checks do not defend against a malicious authorized host/compiler.

The acceptance script tests native Go package source with actual pinned Go using generated `go test` harness in a separate temporary directory, independent i64/Bool oracle, checked VM behavior, and native C/Rust/Go project reexports via existing finite project Trinity. The input contains no dependencies and the native test builds are offline. Mutations and integrity/admission refusals are explicit; old scalar IR/export bytes remain exact. No arbitrary Go import, package-manager migration, or all-language project migration is claimed.
