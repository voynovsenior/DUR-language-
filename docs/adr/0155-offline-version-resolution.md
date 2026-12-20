# ADR 0155 — Bounded version resolution from a pinned offline index

Status: 2.1.5 development; not a stable conformance claim.

Opt in with `tools/workspace/dur_resolve.py ROOT --requirements FILE
--index FILE --index-pin sha256:…`. Input files are trusted local files.
The index digest must match the explicitly supplied expected pin. Its
package rows map stable Semantic Versions to exact pins of existing
`dur-source-v1` objects in the root's local source cache. The requirements
file provides root name/version/path/source inventory and direct version
requirements. Direct forms are exact `1.2.3` / `=1.2.3`,
compatible `^1.2.3`, or one interval `>=1.2.3 <2.0.0`.
Transitive bundled dependencies retain their existing exact meaning.

Choose packages deterministically by package name and descending numeric
version, backtracking on conflicting constraints or cycles. The complete
solution cannot select two versions of one package. Limit package names,
versions, search states and total inspected cache bytes, and reject
corrupted selected artifacts instead of relaxing integrity requirements.
Then pass the generated format-3 config through existing source inventory,
authorization, limits and lock checks. The command prints only the
resolved JSON to standard output as UTF-8 bytes without a BOM, using LF
line endings, regardless of terminal encoding. Byte-preserving redirection
thus produces a file readable by the workspace CLI without transcoding.
The root source list is an unordered inventory, like the source list in a
portable workspace bundle. Validate the original inventory first (duplicate
paths remain errors), then emit its ASCII paths in ascending lexical order.
Input ordering does not alter the resolved config or the lock, and the entry
point still comes from `dur.project`. Review it before replacing any existing
config. No network access, package execution, filesystem installation or
lockfile overwrite occurs during resolution.

This is not a network registry, a full Semantic Version constraint
language, multiple-version module linkage or complete package acceptance.
