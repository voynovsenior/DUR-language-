# DPM independently pinned external dependency graph lock

Day-to-day persistence and rechecking for Phase78 external `DURGRAPHLOCK 1` plan. This is separate from active `DURDEPS 1` direct dependencies and from package-native dependency metadata (which `DURPKG 1` does not contain). No package linking, execution, installation, network, signatures or vulnerability-auditing claim.

```
dur typed project deps-graph-lock DIR --lock-sha256 LOCK --registry REGISTRY --catalog-sha256 CATALOG --graph FILE --graph-sha256 GRAPH --budget N --require ROOT '=1.2.3'

dur typed project deps-verify-graph-lock DIR --lock-sha256 LOCK --registry REGISTRY --catalog-sha256 CATALOG --graph FILE --graph-sha256 GRAPH --graph-lock-sha256 GRAPH_LOCK --budget N
```

Lock uses the actual bounded graph resolver (all existing limits, independent project/catalog/graph pins, explicit roots, exact admitted package identities, deterministic acyclic backtracking). It publishes one new `dur.graphlock` file with exact canonical `DURGRAPHLOCK 1` text, maximum 32 KiB. No automatic writes to active `dur.deps`, `dur.deps.next`, source, graph or registry. Existing target of any type refuses; same-directory no-clobber publication via existing staging helper. Project root cannot equal or lie below registry root (canonical ancestry/alias guard); registry nested below project is permitted if sibling output remains outside its subtree. Active source lock and graph file pin are rechecked before staging. As other DPM profiles, local caller-controlled paths, no concurrent mutator freeze or crash-atomic multi-file operation.

Verification requires an independent exact lock SHA-256, project lock pin, catalog pin, graph pin and budget. It reads only bounded regular graph lock bytes, verifies exact pin and header binding, extracts canonical sorted unique root requirements, recomputes the full canonical solver plan against current pinned inputs, and compares **all bytes**. A freshly hashed malformed, altered or noncanonical/nonselected alternative lock still fails the deterministic recheck; no ordinary test or digest is treated as a signature. A separately trusted different valid deterministic graph request may of course produce its own valid lock; supplied trust pins and root intent matter. Graph lock remains explanatory external metadata; it is not consumed by package activation/linking and does not freeze future registry contents. Verification writes nothing.

Both commands return JSON profile `genesis-typed-external-graph-lock-v1`, action `locked` or `verified`, four exact SHA256 pins, root/package/edge counts, file `dur.graphlock`, `canonical_plan_verified:true`, `active_dependencies_changed:false`, `package_native_dependencies:false`, `linked:false`, `signature_verified:false`, `executed:false`, `wrote_files` true only for newly published graph lock. No package code execution. Actual deterministic solver proof is relative to that external metadata and bounds, not mathematical proof of package behavior.

Independent Python CLI oracle constructs exact package/graph fixtures via prior compiler, checks explicit expected graph plan byte-exact against prior native solver, publication from both binaries, independent pin verification, every input/active-deps unchanged, malformed/freshly hashed forged alternative, stale pins/source/catalog/graph, no-solution, existing/symlink/oversized targets, canonical registry authority boundary and safe registry nesting. All data are synthetic temporary fixtures.

```sh
python3 tools/genesis/qa/dpm_graph_lock_oracle.py --dur path/to/dur --genesis path/to/dur-genesis --reference path/to/phase78/dur-genesis
```
