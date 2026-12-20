# ADR 0020: scoped function modules

[ADR 0021](0021-scoped-data-types.md) extends scoped projects to structs and
enums. The function rules and opt-in syntax below still apply.

The draft calls for dotted module paths, private declarations and explicit
public exports. This increment scopes ordinary function declarations and
calls. Existing projects retain the original flat linking behavior unless
the entry file opts in.

```dur
// main.dur
module app scoped;
import lib.math;

int main() { return lib.math.answer(); }
```

```dur
// lib/math.dur
module lib.math;

pub int answer() { return helper(); }
int helper() { return 42; }
```

Run `dur-next check main.dur` or `dur-next run main.dur`. A package
command follows the same rules using the manifest entry.

* Only the entry file may add `scoped`. Every imported file must declare
  its exact dotted path, without `scoped`. A plain `module app;` or
  an entry with no module declaration still selects legacy flat linking.
* In scoped mode, `pub` exports only the named function. An unprefixed
  function is private. An explicit `private` on a scoped function means the
  same as omitting visibility. One `pure` and one visibility modifier may
  appear in either order; repeated or conflicting modifiers are errors.
  Flat modules still reject explicit visibility. A local call uses the bare
  name; a cross-file call must use the exact directly imported module path and a public
  function, such as `lib.math.answer()`. Imports do not re-export their
  dependencies. No aliases, wildcard or relative imports are added.
* Scoped function names may repeat in different files; duplicate function
  names in the same file and duplicate module identities are errors.
  Unqualified function calls still cannot use the name of a visible lexical
  binding. The entry point `main` is defined only in the entry module and
  cannot be exported or called. Built-in calls remain available where
  the ordinary front end allows them.
* Source-level visibility is checked for all function bodies before any
  code generation, including unreachable code and unused helpers.
  Generated symbol names do not form aliases and cannot be called by
  spelling those names in source. The lowering prefix is reserved.
* This slice does not scope user-defined structs, enums, traits or impls:
  it rejects those declarations in a scoped project rather than
  falling back to flat type visibility. Their existing flat behavior is
  unchanged. It does not expose a C export ABI for scoped projects;
  `build-c` rejects them rather than exporting private functions.

Imported paths and source bounds still use the existing project loader.
Module visibility is not an operating-system sandbox or a binary secrecy
mechanism. The function bodies remain in the compiled program as needed.
