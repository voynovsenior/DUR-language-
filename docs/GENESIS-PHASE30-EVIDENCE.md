# Genesis Phase30 — bounded experimental qualification

Parent exact `bddf2dad3ff1900a7515bec61c2e70908458b334` Phase29. Full
[frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51604316804)
passed. Dedicated run first attempt failed downloading pinned Go SDK
(curl 92 HTTP/2 stream closed; compiler checks before that passed). Exact
[dedicated gate](https://github.com/voynovsenior/DUR-language-/actions/runs/51604316810)
rerun pending; primary/Windows preview remain accepted phase28 until gates
pass. Phase30 workflow uses HTTP/1.1 and retries transient errors, still
requires exact official Go archive checksum. No test threshold weakened.
Stage28 Windows-native CLI artifact [preview](https://github.com/voynovsenior/DUR-language-/actions/runs/51603584169/artifacts/17775137615);
Stage27 last verified native Studio Mac/Windows (21 extracted checks each).
No signed/notarized installer or user's M5 install claim.

## Exact Phase30 actual cloud Linux qualification

Pinned official Rust1.100.1, 11 locked dependency archives, Go1.27.5,
LLVM19.1.7 SHA verified. Debug compiler SHA256:

- dur-genesis `71d57a5fb0b795cc199349932505cd42bf4211f6565ae24791b0f3c6768e87df`
- dur `5225df94f2b4dd2d2f51724137f0937ea181bfa24d032828df6e0c3b514fef48`
- dur-next `34490bb0004ac5775e460685eef561d7790664b16c63577a222e1c3c238fcb72`
- Parent Genesis `b9f334d12b2d2fd176063179da621d58e6e34230ce36be227d3776bcd12482c5`

191 focused Rust tests pass, zero failures, five explicit external actual
separately executed gates, two lib tests, strict Clippy. DPM typed V3 four
new groups (18/18 with old), explicit flat 1+1..7 file declarations, exact
raw manifest/file SHA and canonical IR lock, independently parsed complete
units before combined checker, stale aux refusal, no clobber, symlink/path/
limit controls. Actual final CLI cross-file run42 fuel4, test1/1 fuel6;
old typed v2 manifest/lock bytes identical. Independent exact candidate DPM3
audit 281/281 path/order/size/alias/symlink/stale/no-clobber/concurrency checks.
No full module system or OS sandbox; case-insensitive physical path spelling,
parent aliases, hardlinks and concurrent swaps are outside file identity scope.

C signed int64_t/Bool strict importer 7/7 including C11 UBSan, independent
748/748 actual final native/CLI checks: signed comparisons, bitwise, checked
static arithmetic, 341 outputs,25 traces, refuse dynamic UB/promotions,
3 old Bool/portable int main source/IR bytes equal. Rust explicit i64/Bool
importer 7/7, actual native rustc debug checked and release unchecked 88
outcomes each=176 total, 15 prior source+IR exact; dynamically potentially
wrapping arithmetic refused. Both new portable examples return42.

Independent acceptance27 exact final: C and Rust each 1387×4 native-original/
VM source/IR/recovered +54×4 actual C/Rust/Go/CPython reexports=5764, total
11,528 positive observations, zero unexpected. Mutant same11,528 tests,
272 expected changes per language=544 expected, zero unexpected. 215 named
checks including 91 signed import refusals,21 exact previous import/wire/VM/
Morph bytes, DPM51 checks incl26 refusals, exact ordered lock and v2 bytes,
canonical recovery/no clobber; oracle4/4. Adapted acceptance26 prior Go on
exact final 13,352 native-original/VM/IR/recovery positive, mutant13,352 with
424 intended changes and zero unexpected; 95 named checks, 7 prior mixed Go
bytes+20 other compatibility,52 refusal. Reexport lane omitted explicitly
there (new acceptance27 reexports actual). Acceptance22 exact current test
adapted precisely old Rust integer-not and signed comparison as positive
VM/native, all other refusals retained, extra67/67 and Rust138/138.

Sentinel L4 pure typed signed i64 neutral proof, 115/115 Sentinel groups
actual compiler and LLVM19 no skips (new 4 groups, preserves old semantics).
Independent acceptance27_l4 exact final 12 verified source pairs +2 wire
pairs, 4 UNKNOWN pairs with concrete counterexamples, 1,380 finite actual
VM observations vs mathematical quotient/trap oracle; proof scoped to
selected pure returned i64/first arithmetic trap, not source/compiler,
whole program/native/ABI/fuel/location. Source replay exact immutable bytes.

Studio actual IR8 function range navigation; exact 88/88 Node no skip, 5/5
package gates, fresh official Electron45.8.2 Linux x64 sandboxed main/renderer
IPC marker ok:genesis-ir8-spans SHA256
`257481f0fa0b1447e382e620f93fa7ee93a00fa3c683ca743abbb532bb004b20`.
Actual Cyrillic+emoji before expressions, UTF8 byte labels/UTF16 selections,
LLVM/edit/invalid/closed stale disabled, unchanged document/tabs, all prior
gates. No physical multi-source editor map or native proof.

Portable Linux202, Windows host-harness233 on Linux (not native Win), local
synthetic-commit package60 members/176 extracted checks, not distributed.
Package11, broader tools93 pass+6 explicitly omitted optional gates.
Independent DUROS 0.1.16 host signed historical rollback review with current
policy floor and independently bound old/current targets, safe deterministic
read-only dry run; actual rollback/install/state changes remain forbidden.
114/114 host groups, six new real Ed25519/DURpkg tests, three native prior
compiler pin checks. No actual OS boot, APK/device operation.
