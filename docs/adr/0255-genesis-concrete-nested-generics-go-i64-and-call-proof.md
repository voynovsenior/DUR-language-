# ADR 0255 — explicit nested generic selections, Go i64, finite Bool call proof

Experimental extension of ADR 0254. Within a scalar generic template,
explicit calls to a different template with a strictly concrete Bool or i64
tag are now admitted. The original source is fully checked before global
choice collection and deterministic names. Every clone rewrites only
explicit calls using that prevalidated map before substituting its direct
scalar annotations. The ordinary deterministic checker and normal IR8
acyclic/expanded limits still apply. Inferred calls, dependent type `<T>`
selection, self recursion, mutual cycles, incompatible values, undefined
names and existing limits all fail closed; this is not general generics.
Previous programs retain exact canonical wire. No change to IR8 format.

Typed Go source-only import admits explicitly typed Bool/int64 functions,
immutable annotated local declarations, signed comparisons, same-type
Boolean/int equality, signed bitwise `&`, `|`, `^`, unary `^`, and `&^` with
true Go precedence. Unary signed operations and +/-/* only when each
arithmetic intermediate is statically known and representable. Go's signed
wrap behavior is not mapped to checked DUR arithmetic: dynamic overflow-
prone arithmetic, shifts, division/remainder and unsupported types/implicit
conversions are refused. Go fragment `func main() int64` is not a native
host entry; trusted tests rename it solely in their driver. Imported input
is never executed. Prior Bool source and IR wire remain exact.

Independent Sentinel L4 profile v4 enumerates every tuple of up to 8 Bool
arguments for a selected pure Bool function with a fully validated, acyclic
and completely reachable Bool call subgraph (max16 functions plus zero
main, 256 operations/function, 4096 all-syntax expanded operations). Fresh
stack/local slots per direct call, no arbitrary native code; equivalent
return values only. See proof-l4-ir8-bool.md. Prior valid profiles unchanged.

Studio allows explicit Save As of the current immutable bounded inspection
result, only via main process native dialog and opaque receipt. Stale or
invalid snapshot, cancellation, wrong exact suffix, existing destination,
unsupported atomic no-clobber publication all refuse. Staged exclusive file
is flushed and atomically linked to new destination; no overwrite, editor
change, execution or hidden fallback. Native file dialogs are not a grant
for arbitrary filesystem operations.
