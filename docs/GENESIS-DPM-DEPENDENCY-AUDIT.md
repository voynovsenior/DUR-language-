# Typed DPM independently pinned local package input audit

`dur typed project audit DIR --lock-sha256 HEX --deps-sha256 HEX --registry DIR --budget N` (also `dur-genesis`) is a read-only audit of a closed explicit list of independently pinned local package inputs. It re-admits the exact V2/V3 project, verifies the existing canonical lock and external pin, reads bounded regular `dur.deps`, verifies its independent external SHA-256 pin, and requires the list to bind that same project lock. `dur.deps` is deliberately separate from historical V2/V3 project lock formats, which remain unchanged. Caller must obtain and protect both pins independently; the local files alone confer no authenticity. The command never writes, executes, loads as code, resolves or links any dependency. No transitive graph, version solving, remote registry, publisher signature or vulnerability database audit claim. This is stronger than unpinned local registry inventory only for the explicit packages declared by the separately pinned list; no claim that these packages are imported or required by project's code.

Canonical ASCII `dur.deps` (≤4096 bytes):

```
DURDEPS 1
project-lock <64 lowercase hex locked project SHA256>
package dep-a 1.2.3 <64 lowercase hex package SHA256>
package dep-b 2.0.0 <64 lowercase hex package SHA256>
```

Zero through eight package rows, exact one ASCII space between fields, final LF, canonical portable package names in strictly ascending order, one version per name, canonical numeric x.y.z versions, unique SHA pins. Registry explicit ordinary existing directory; each package read only from exact `<sha>.durpkg` ordinary bounded file, with existing strict canonical package admission, independently pinned digest, embedded source/lock/IR re-admission, exact name/version match to the list and per-package fuel plan within budget. Aggregate read bound 4 MiB. Any bad input refuses whole command, no partial receipt or staging files. Existing DPM path policy/race caveat applies. Successful JSON receipt `genesis-typed-local-dependency-audit-v1` lists each verified package digest, lock/IR SHA, bytes and resource-plan maxima, total/package count, and explicit false flags for linking, transitive resolution, signature/security vulnerability audit, execution and writes. Unlisted registry files are ignored.

Independent black-box acceptance creates actual V2/V3 baseline packages using the previous native compiler, independently compares each audit row to previous single-package verification/resource evidence, checks empty and max-eight lists, both CLI routes, malformed/oversize/duplicate/noncanonical rows, wrong pins/project binding/package identity, stale source, tampered/repinned/missing/nonregular/symlink packages, wrong budget and --out refusal, snapshots directory content/mode/mtime before and after each invocation.

```sh
python3 tools/genesis/qa/dpm_audit_oracle.py --dur path/to/dur --genesis path/to/dur-genesis --reference path/to/prior/dur-genesis
```
