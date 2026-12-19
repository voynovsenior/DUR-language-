# ADR 0060: resolve external packages from an exact, offline source pin

Workspace format 2 retains format 1 local declarations. A non-root package can
instead be declared as `{"version":"1.0.0","pin":"sha256:<64 lowercase hex>"}`.
The root stays local. A pin selects exactly the bytes at
`.dur-cache/<hex>.json` relative to the workspace root. Neither lock creation
nor verification, checking, running or bundling may search another directory,
contact a server, accept alternate bytes with the same package name/version,
or silently update the pin or the lock.

To export a package from a previously locked workspace:

```sh
mkdir -p consumer/.dur-cache
python3 tools/workspace/dur_workspace.py cache-package examples/workspace214 base consumer/.dur-cache
```

The command prints the pin. Copy it into the consumer's declaration, keep the
external package's original name and version, and explicitly run `lock`
after reviewing changes. Its own exact dependencies are read from the pinned
bytes, not a local override. Each package in the dependency closure must have
its own declaration. Ordinary graph checks, input bounds, source path rules and
manifest identity checks apply to pinned and local packages alike. No cache
contents are executed by the resolver. A package carries no build scripts.

The source object is a UTF-8/ASCII JSON object with fields `format`
("dur-source-v1"), `name`, `version`, `dependencies` (exact versions),
`manifest` (base64 of dur.project) and `sources` (path to base64 bytes).
Encoding is canonical: object keys recursively sorted by ASCII, no whitespace
except one terminal LF, padded standard base64, no alternate representations.
The 2 MiB object cap also applies before parsing. Only a source package's declared
inputs and dependency edges are exported. Cache publication is no-clobber and a
byte-identical existing object can be reused.

A format 2 lock records both external source pins and the per-file byte digests.
Portable workspace bundles preserve the pinned objects rather than converting
them to local paths. Format 1 locks and their bundles remain unchanged. The
content digest checks identity of bytes supplied by a trusted pin, not publisher
authenticity. There is no network index, version-range solver, separate object
compilation, inter-package privacy or new compiler ABI in this decision.
