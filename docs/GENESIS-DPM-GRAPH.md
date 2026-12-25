# DPM offline pinned external dependency graph resolution

`DURPKG 1` packages are complete admitted programs; they do not have native package dependencies or exported library symbols. The bounded resolver accepts **separate independently trusted graph metadata**, never infers imports, links packages, executes them, changes package formats, installs software, or uses a remote registry.

Canonical ASCII graph manifest (LF, final LF required):

```
DURGRAPH 1
catalog CATALOG_SHA256
node PACKAGE_SHA256
require DEPENDENCY_NAME =1.2.3
require OTHER_NAME >=1.0.0,<2.0.0
node ANOTHER_PACKAGE_SHA256
```

Exactly one `node` block for every admitted catalog pin, ordered by strictly ascending lowercase hex pin, including explicit leaves (zero `require` rows). Within each block, `require` rows sorted by strictly increasing portable name, no duplicates. Bounds: at most 32 catalog nodes (Phase77), 16,384 manifest bytes, 64 outgoing requirement rows overall, at most 8 per node, at most 8 selected package names across root and transitive closure. Names and version requirements use Phase77 strict `=M.m.p` or `>=LOWER,<UPPER` numeric `u32` triples, explicit length limits. A graph may contain unresolved or cyclic alternative package choices; selected reachable closure must satisfy every declared requirement and be acyclic.

```
dur typed project deps-resolve-graph DIR --lock-sha256 LOCK --registry REGISTRY --catalog-sha256 CATALOG --graph FILE --graph-sha256 GRAPH --budget N --require ROOT '>=1.0.0,<2.0.0'
```

Requires independently trusted project lock, exact canonical admitted registry catalog and graph manifest SHA-256, with graph binding to that exact catalog. Catalog package bytes and identities are admitted before resolution, including conflict rejection. Graph pin authenticates declared metadata only relative to the caller's trust; neither catalog nor graph is a signature. All source/registry/graph inputs read-only. Trust metadata must be obtained separately, not fabricated from an attacker-controlled source. Up to 8 distinct direct root names are order-independent.

Actual bounded backtracking: choose next unresolved package name lexically, try candidate versions in descending numeric order, recompute all root and selected transitive constraints for each branch. A later constraint can force earlier choices lower; abandoned branches do not retain constraints. At most one version per package name. Reject selected cycles; may backtrack to acyclic alternative. First complete acyclic solution under this deterministic traversal is returned (no claim of global maximal all-version assignment). Search bounded at 4,096 states; hitting limit reports `resolution unknown`, not no solution. Exhausted search without valid bounded acyclic closure reports no acyclic solution within eight names. Dependency-first execution-independent topological order calculated with lexical tie-break, not code execution.

Output `DURGRAPHLOCK 1` is read-only explanatory plan: project-lock, catalog, graph pins; canonical root requirements; exact selected package name/version/pin rows sorted by name; actual selected edges (owner/name/spec) sorted by owner then name; dependency-first `order NAME` rows. It is intentionally not a `DURDEPS 1` direct lock and not consumed by package activation/linking. Explicit external graph resolution is not package-native metadata, full unbounded SAT or general semver support. No network, automatic installation, signatures, vulnerability audit, linked packages, active project/registry writes, or concurrent registry freeze claims.

Independent Python immutable-branch solver and actual native CLI tests cover transitive constraints, diamond intersection, conflict backtracking, cycle refusal/acyclic fallback, missing package, 8-name closure limit, complete pinned graph membership/order, duplicate edges, malformed/oversized manifest, stale catalog/project/graph pins, symlink rejection, and real exponential 4,096-state search exhaustion without false unsat. Fixture snapshots unchanged.

```sh
python3 tools/genesis/qa/dpm_resolve_graph_oracle.py --dur path/to/dur --genesis path/to/dur-genesis --reference path/to/prior/dur-genesis
```
