# Experimental pinned Rust library source-project import

`dur-genesis typed project import-source DIR --from rust --manifest-sha256 HEX --into NEW_DIR` accepts a deliberately bounded **real Rust library source project** of 2–8 flat declaration units. It is not arbitrary Cargo migration, Rust binary decompilation, a Rust compiler, or dependency execution. Source is never executed by the importer.

The exact bounded ASCII `rust.import` is independently pinned by SHA-256:

```text
RUSTSOURCEPROJECT 1
name imported-rust
version 0.1.0
crate durproject
entry lib.rs <SHA256>
module alpha.rs <SHA256>
module beta.rs <SHA256>
```

The canonical entry filename is lib.rs; modules are lexically sorted unique lowercase alphanumeric .rs basenames. Every source member is an explicitly listed and independently hashed regular file; undeclared members, paths, symlinks, malformed pins and stale bytes are rejected. The entry must begin with the exact canonical local include list, for example:

```rust
include!("alpha.rs");
include!("beta.rs");
pub fn main() -> i64 { return sum(); }
```

Each module defines only explicit `pub fn` signatures, using the existing checked Rust i64/Bool scalar source subset. The entry contains the sole nullary main() -> i64 (ordinary library function, not an executable Rust entrypoint). All functions' signatures are first checked across independently tokenized units; Rust's valid forward and backward calls across included files are retained, but duplicate definitions, unresolved/incorrectly typed calls, recursive cycles and conflicting local/function names are rejected by the normal checked project frontend. Dynamic arithmetic and unchecked wrap semantics remain outside the checked witness profile. No arbitrary macros, additional includes, Cargo files, imports, external code, hidden source members or dependency resolution.

Successful import publishes a new editable DURPROJECT3 with one .dur file per source unit, checked canonical lock and project.durir. The receipt contains source manifest, per-source and per-output SHA-256, result manifest/lock/IR hashes, exact-membership and source-only markers. Existing output or output inside the input source is refused. Go and Rust use canonical resolved source/output parents consistently, with static physical ancestry validation and a prepublication check. Malformed input cannot publish partial output under ordinary single-writer operation. This does not claim safety against concurrent hostile filesystem changes. No sandbox or mathematical proof is claimed.

Qualification builds original Rust projects as actual rustc rlibs and links separate executable harnesses in checked-debug and optimized unchecked modes. VM and native C11/Rust/Go project exports are compared on finite vectors alongside source mutation, exact old import/IR/export/Go-project bytes, no-write controls, native malformed controls and genuine Rust overflow/wrapping behavior.
