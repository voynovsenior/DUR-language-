# ADR 0134: reuse locked host dependencies in a native build batch

`dur-next build-batch [--profile debug|speed|size] SOURCE OUTPUT ...`
accepts one through 64 pairs. All outputs have the usual no-overwrite
rule, including the usual `.exe` extension on Windows. The tool checks
the destination list before compiling. Items run in order; an item that
fails does not publish an executable, later items are not attempted, and
previously published executables stay intact.

Every item is checked and emitted independently. A compiler-owned temporary
directory for this invocation contains one Cargo target directory for its
single optimization profile. Each hosted program uses its own generated
package/target name and locked, compiler-owned dependency manifest, so
dependency artifacts can be reused without sharing a program artifact.
Pure programs still go through direct Rust compilation. Cargo does not
run from a user's source directory. No cache is persistent by design
and the compiler does not trust a project-supplied cache.

This is batch dependency reuse, not general incremental DUR
type-checking and not a byte-identity claim between a standalone and
batch executable. Use standalone builds for stable-release evidence.

Use `python3 tools/perf/host_batch215.py --compiler ./target/release/dur-next`
after fetching the locked dependencies to compare two standalone builds
against one batch. The benchmark checks both executable results. Its
scope is one workload on the tested host, not a whole-compiler baseline.
