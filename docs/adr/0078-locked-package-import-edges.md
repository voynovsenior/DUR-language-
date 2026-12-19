# ADR 0078: admit imports against the exact locked package graph

Workspace format 3 retains format 2's declarations, pinned objects and graph
resolution. In addition, `check`, `run`, `build` and `build-pinned` require
scoped mode and enforce **direct declared dependencies at each source import**.
Existing format 1/2 lock bytes and flat linking are unchanged. Changing only
the format number invalidates the lock; review the migration and explicitly
run `lock`. To compile a migrated program, opt in with `module app scoped;`
and use qualified names and `pub` exports for calls across source files.

The app's modules remain at workspace-relative module paths such as `local.util`;
a dependency's modules use `vendor.<package>.<module>`. A source file may
import another module within its own package, or one in a package it names
as a direct dependency. A package's transitive dependency is not automatically
visible to its callers. For example, with `app → calc → base`, `app` can
import `vendor.calc.lib`, and `calc` can import `vendor.base.lib`; directly
importing `vendor.base.lib` in `app` is an error unless `app` declares it as
well. One dependency cannot import and thereby re-export another package's
module identity. An exported function may of course call its own helpers, or
call dependencies admitted by its own graph edges.

Import paths are lowercase portable identifiers under this policy, with the
existing device/path bounds. The compiler checks the actual parsed import
before reading the target module, even when it already loaded that module for
a different requester. It then applies existing scoped declaration and symbol
privacy checks, including explicit direct imports and protected private names.
It does not infer a dependency from source contents. It does not change module
symbol syntax or allow aliases, unseen files, network resolution, build scripts
or separate-object compilation.

The workspace tool deterministically stages the bounded ASCII file
`dur.imports.v1` from the exact checked lock next to the exact source snapshot.
Its first line is `DUR-IMPORTS-1`, the second is the root package name, then one
bytewise-sorted line per package: its name followed by zero or more unique
bytewise-sorted direct dependency names separated by one ASCII space. Every
line ends in LF. This file is derived, not an additional user-supplied manifest
or lock input, and is recreated after unpacking a workspace bundle. The
compiler honors it in a source project root when it is present, checking file
shape, package names, unique order, a known root, acyclicity and reachability.
The policy file may not be a symlink or reparse point. This is a stable source
directory contract, not an OS filesystem sandbox or a signature. A raw compiler
run on unrelated input without that file is not verifying a workspace lock.

The wrapper probes `dur-next --workspace-import-policy-v1`, which must return
`dur-workspace-imports-v1`, before compilation so an older compiler cannot
silently ignore the policy file. With `build-pinned`, it probes the private
copy of the pinned executable. As before, `lock`, `verify` and `bundle`
verify input bytes and do not compile source code.
