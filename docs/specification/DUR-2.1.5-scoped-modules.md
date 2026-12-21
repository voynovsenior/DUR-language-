# DUR 2.1.5: local scoped functions and data

Partial rule inventory for supported behavior from
[ADR 0020](../adr/0020-scoped-function-modules.md) and
[ADR 0021](../adr/0021-scoped-data-types.md). This covers local source
resolution and native execution; it does not freeze trait resolution,
package dependencies, an ABI, or the complete stable language. Fixture
diagnostics pin the current CLI response, not the spelling of private
implementation symbols as a language contract.

### `DUR-SCOPE-MODE`

The entry opts in with `module NAME scoped;`. An imported file may not
declare `scoped`. In scoped mode every imported file must declare the
exact dotted module name used in its import. The module header appears
at most once, before imports. A plain entry module header or an absent
header selects the legacy flat namespace; it is not shorthand for
scoped mode. Source and package entry points resolve imports relative to
the selected source entry directory.

### `DUR-SCOPE-GRAPH`

A dotted local import `lib.math` resolves as `lib/math.dur`.
An acyclic diamond shares the common module, not a copy under each
importer. Cycles are errors, as are two distinct files declaring the
same scoped module identity. A matching module declaration in one path
does not satisfy an import that resolves to another path.

### `DUR-SCOPE-DIRECT`

A qualified reference must use the exact full name of a directly
imported module. Loading a module transitively or from a sibling does not
grant access. Imports add no unqualified aliases; naming an imported
public type in an exported signature does not re-export it. The import
requirement applies independently at each reference.

### `DUR-SCOPE-FUNCTION`

A function without `pub` is private to its defining module. An ordinary
call to a function in the same module uses the bare name; a call from
another module must name a public function using the module's full
path. Source visibility is checked for all function bodies, including
unused helpers and branches that never execute. Compiler-generated
symbols are not alternate source names.

### `DUR-SCOPE-NAMESPACE`

Names of functions, structs and enums are unique within a module, even
across declaration kinds. Different modules may independently use the
same name. A lexical binding shadows an unqualified function call of
the same spelling; the binding does not become callable. An initializer
resolves before its own name enters the local scope. A lexical binding
does not shadow the prefix of a qualified module reference. A deferred
owner declaration introduces its binding even before the first assignment.
Static trait method parameter bindings cannot use a type name in the
declaring module or the compiler's reserved lowering prefix, with or
without a default body.

### `DUR-SCOPE-ENTRY`

Only the entry module may define the special function `main`. That
function is never exported and never callable from source. An imported
module must not define its own `main`, regardless of whether it is used.

### `DUR-SCOPE-DATA`

A record or enum outside its defining module is accessible only if
public and directly imported. The rule applies to type annotations,
nested standard type arguments, record literals, enum constructors and
match patterns. Public record fields and public enum variants are
available through their enclosing declaration. An explicit `private struct` or
`private enum` in scoped code has the same visibility as an unmodified
declaration: it can be used inside the defining module, but cannot appear
in a public field or variant payload. A data type's nominal
identity includes its defining module, even if an equally named type
has an identical field or variant list elsewhere.

### `DUR-SCOPE-EXPOSURE`

A public function's parameter and result types cannot expose a private
type. The same restriction applies to fields of a public record and
payloads of a public enum. It traverses array, Option and Result type
arguments. Private declarations and bodies can still use their module's
private types.

Run `python3 tools/release/native_draft215.py --tranche scoped-modules --compiler /path/to/dur-next`.
The same CLI runner as the stable inventory exercises no-toolchain checks
and native programs in debug and speed profiles for both entry points.
The tranche is development evidence, not release authorization.
