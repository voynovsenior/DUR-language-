# DPM typed local dependency intent edits

These commands extend the existing `deps-plan`/`deps-lock` canonical `DURDEPS 1` input. They require a current independently trusted `dur.lock` SHA-256 and a current independently trusted active `dur.deps` SHA-256, local registry, and bounded admission budget. Both the original and proposed direct package sets are validated by the same strict canonical parser, exact portable package identity/version/pin, independently pinned package bytes, package admission and aggregate limits (up to 8, 4 MiB per set). No version ranges, remote registry, latest selection, transitive resolving, linking, execution, signature or vulnerability-auditing claim.

```
dur typed project deps-edit-plan DIR --lock-sha256 LOCK --deps-sha256 OLD --registry REGISTRY --budget 100 --add NAME VERSION PACKAGE_SHA
# same options, --remove NAME EXACT_OLD_VERSION EXACT_OLD_SHA
# or --update NAME EXACT_OLD_VERSION EXACT_OLD_SHA EXACT_NEW_VERSION EXACT_NEW_SHA

dur typed project deps-edit-lock DIR --lock-sha256 LOCK --deps-sha256 OLD --registry REGISTRY --budget 100 --update NAME EXACT_OLD_VERSION EXACT_OLD_SHA EXACT_NEW_VERSION EXACT_NEW_SHA
```

Exactly one edit operation is admitted. Add requires absence of the name; remove requires the old tuple's exact name/version/pin; update requires the same name and exact old tuple, a distinct new version and pin (direction is explicitly chosen by caller, not semver selection). The entire old set must still be valid, including a package being removed; missing/corrupt old package causes refusal rather than implicitly changing trust. New proposed identities must also match immutable registry package bodies. No-op edits, duplicate names/pins, missing files, stale project/source, mismatched pins, noncanonical syntax and excessive counts/budgets fail closed.

Plan prints only canonical new `DURDEPS 1` bytes and writes nothing. Lock stages `dur.deps.next` using the existing same-directory atomic create/no-replace publication helper after re-reading active project and deps inputs. An existing regular file, symlink or directory at target causes refusal; no active project file or registry change. JSON includes previous and proposed dependency-list pins and flags `active_dependencies_changed:false`, `linked:false`, `resolved_transitively:false`, `executed:false`, `signature_verified:false`. No automatic application/replacement: candidate remains separate. It can be reviewed and explicitly installed by a caller in a separate operation. As with current DPM profiles, use a caller-controlled local directory; no concurrent-mutator transaction or OS sandbox claim. Hard-link-capable filesystem is required for allowed publication; no-clobber remains enforced if a competing destination appears. Read-only planning may use overlapping project and registry directory trees without writing. Publication rejects a project root equal to or nested inside the registry root, including canonical ancestor aliases (and Unix same-directory device/inode ancestry). A registry nested under the project root does not block creating its sibling `dur.deps.next`; the registry subtree is unchanged. Prior audit accepts proposed canonical bytes when explicitly installed into a separately prepared project. Failure does not silently edit or publish the active list.

Independent Python native CLI oracle constructs old and new exact registry fixtures using the previous compiler, compares plan bytes and no-write snapshots, tests publication from both binaries, verifies staged candidate through previous audit on an independent reviewed project, and refuses malformed operations, stale pins/active source, wrong versions/pins, corrupt/missing source package, symlink and preexisting destination. Fixtures are confined to temporary directories.

```sh
python3 tools/genesis/qa/dpm_deps_edit_oracle.py --dur path/to/dur --genesis path/to/dur-genesis --reference path/to/prior/dur-genesis
```
