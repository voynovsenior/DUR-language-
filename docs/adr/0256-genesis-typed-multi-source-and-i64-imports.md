# ADR 0256 — explicit typed multi-source projects, C/Rust i64 and IR8 proof

Experimental typed DPM v3, separately selected by a canonical LF manifest:

```
DURPROJECT 3
name sample
version 0.1.0
profile typed
entry main.dur
module lib.dur
module test.dur
```

One entry plus 1–7 distinct, strictly sorted portable flat basenames, each
an actual bounded regular file with complete independently parsed function
declarations only; exactly one main in entry and nowhere else. Source units
are concatenated in entry/module order with one literal LF separator,
aggregate <=65536 bytes, then pass the unchanged deterministic typed checker.
This is one shared function namespace, no imports, dependency execution,
directory discovery, module visibility or separate compilation. This is a
byte-integrity lock, not OS sandboxing or file authorship: parent aliases,
case-insensitive physical spelling, regular hardlinks and concurrent path
replacement are outside the identity guarantee. Use a trusted project root. Canonical
DURLOCK 3 binds exact manifest SHA256, each exact file SHA256 in order and
canonical IR hash; <=2048 bytes. Existing lock/build no-clobber, path, bounded
regular-file and profile guards remain. Any listed file edit invalidates
check/run/build/test; unlisted files ignored. IR spans refer to virtual
concatenation, not individual physical files. Old typed new/v2 and legacy
v1 formats unchanged; author v3 manifest explicitly.

Typed C source import admits explicit int64_t with stdint.h and Bool with
stdbool.h, INT64_C and INT64_MIN/MAX, signed comparisons, pure bitwise and
static representable arithmetic only. C no arbitrary implicit promotions,
unsigned, undefined signed overflow, arbitrary headers/casts/pointers;
normal C int main remains historical portable literal. int64_t main is a
fragment entry (trusted tests rename to native driver function). Validated
on ordinary supported i64 C11 ABI; no universal exotic ABI/operand trace claim.
Typed Rust import admits explicit Bool/i64, signed bitwise, i64 ! mapped to
IR8 bitnot, signed comparisons, only statically known representable arithmetic
at every intermediate; rejects dynamic wrapping/overflow, shifts, div/rem,
casts, implicit conversions or unsupported features. Source import does not
execute arbitrary input. Prior Bool source and IR bytes remain unchanged.

Sentinel L4 pure typed signed i64 canonical IR8 neutral-identity proof v2:
only i64 signatures and explicit terminal ret, straight-line expression,
no calls/locals/branches, all-domain equivalence of returned i64 or first
arithmetic trap category under specified checked semantics. Exact ordered
normal form structural comparison; only total identity operations removed,
never a possibly trapping operand. Optional exact source replay by trusted
snapshot invokes typed ir and binds exact bytes. No machine-code or general
source proof, fuel/trace/ABI equality or whole-program certification.

Studio navigator maps actual trusted compiler's bounded canonical IR8 fn
byte spans to UTF-16 indices in the current immutable editor snapshot,
handling non-ASCII and normalized LF/CRLF. User explicitly selects a
function range; no editor modification/execution/file write. Stale, malformed
or LLVM-only output disables navigation. This is not a DPM physical multi-file
source map or proof. Prior inspection Save As and all previous gates retained.
