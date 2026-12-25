# Editable locked typed Go project export (experimental)

```sh
dur-genesis typed project convert my-project --to go --lock-sha256 HEX --into my-project-go
dur-genesis typed project verify-morph my-project --to go --lock-sha256 HEX --target-dir my-project-go
```

This extends the same independently pinned, locked/built `DURPROJECT 2` / `DURPROJECT 3` flat declaration-unit conversion and exact read-only verifier previously supported for C11/Rust. Existing C/Rust project artifacts, verifier receipts and all single-file exporter bytes remain unchanged. The Go project uses a real dependency-free `go.mod` (`go 1.22`), shared checked runtime `dur_runtime.go`, standalone `dur_entry.go`, one editable `unit_NN_<source_stem>_durunit.go` per original declaration unit and optional `unit_generated_durunit.go` for lowering helpers. All functions live in the same Go `main` package so cross-file declarations/calls remain resolvable without artificial import cycles. The fixed `_durunit.go` suffix prevents Go from silently excluding a unit whose original source basename was `windows`, `arm64`, `test`, or another platform/test suffix. Generated helpers are separate, and the original source version is retained in provenance (Go module versions are not declared in go.mod).

Build in the emitted directory using installed Go (1.22 or later; actual native qualification uses Go 1.27.5):

```sh
GOENV=off GOFLAGS= GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0 go build -mod=readonly -buildvcs=false -o dur-program .
./dur-program
```

There are no third-party imports/dependencies or toolchain downloads; VCS stamping is explicitly disabled, so the build does not depend on an enclosing Git repository. Exact checked i64/Bool functions and the original standalone print/trap ABI use the existing typed Go emitter fragments. Go's standard-library fmt/os imports are explicit per file; no foreign scripts run during conversion. `morph.json` records original source/lock/IR hashes, virtual source spans, concrete function/unit mapping and exact output digests; source IR/lock/manifest sidecars are unchanged. Exact verification recomputes every expected file byte and requires clean complete directory membership, including go.mod and metadata. Verify before build or use an unchanged copy: added build products are correctly rejected, as are code edits even if metadata is forged to match them. No original source comments/raw text included, no arbitrary dependency migration, no proof, no project execution or writes by verification. Native project Trinity remains C/Rust only; Go is not silently claimed as a supported native project Trinity target.

Actual qualification uses real offline Go builds, independent finite Python oracle, original checked VM, generated same-package units with default and disabled project-level optimizations, deliberate source/target edits, source basenames with Go platform/test suffixes, exact previous C/Rust project exports/verifier and all scalar exporters, and fail-closed provenance/path controls. See `tools/genesis/qa/acceptance68_go_project_morph.py`.
