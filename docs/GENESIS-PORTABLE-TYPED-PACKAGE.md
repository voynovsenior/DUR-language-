# Experimental DURPKG 1: pinned, portable typed project envelope

Existing DURPROJECT 2 / 3, DURLOCK 2 / 3, IR8 and previous DPM commands
retain their original formats. The package is a single uncompressed binary
envelope supported by the explicit Genesis typed CLI, not an operating-system
installer or registry.

```
dur-genesis typed project lock my-project
dur-genesis typed project build my-project
dur-genesis typed project pack my-project --lock-sha256 <LOCK_SHA256> --budget 100
# independently convey the resulting package SHA-256 (outside the package)
dur-genesis typed package verify my-project/project.durpkg --sha256 <PACKAGE_SHA256> --budget 100
mkdir reviewed-ir
dur-genesis typed package import my-project/project.durpkg --sha256 <PACKAGE_SHA256> --budget 100 --into reviewed-ir
dur-genesis typed run reviewed-ir/project.durir
```

All pins are exactly 64 lowercase hex characters; budget is canonical decimal
1..65536. Pack reads the reviewed upstream lock, re-admits the exact raw source
snapshot, checks the external lock pin and existing canonical IR artifact and
requires the typed Shield static bound to fit the budget. It publishes only
a new **project.durpkg** (no overwrite). The resulting package SHA is returned
in a JSON report. Obtain or authenticate this expected package digest from an
independent trusted channel; a freshly computed pin from a suspect download
does not authenticate its sender.

Verify reads a bounded regular .durpkg file, checks expected exact package
SHA-256 before parsing, derives the order and number of fields from the
canonical typed manifest, re-admits all source units in memory, requires
embedded lock and IR byte-identical to regenerated canonical forms, and checks
the typed Shield budget. It executes nothing and writes nothing. Import repeats
**all** checks and only publishes generated canonical **project.durir** into an
explicit existing ordinary directory, using the existing no-clobber publisher.
No package-controlled paths are extracted and no source, script, native
binary, symbolic link, dependency or installer is executed. Running that IR
requires a separate explicit typed run invocation. Report profile
`genesis-typed-package-v1` identifies action, project, version, manifest
format, source count, package/lock/IR hashes, fuel budget and conservative
resource bounds; `executed:false` always.

## Canonical framing

Magic exact ASCII `DURPKG 1\n`, then fields each prefixed by unsigned 32-bit
big-endian byte length. No compression, optional fields, padding, offsets,
timestamps, arbitrary path records, or trailing bytes. Fields in exact order:

1. Canonical existing typed manifest (max 1,024 bytes).
2. Raw entry unit followed by declared module units in manifest order
   (1..8 total, aggregate 65,536 bytes including virtual separating LFs).
3. Exact canonical regenerated lock (max 2,048 bytes).
4. Exact canonical regenerated IR8 (max 262,144 bytes).

The package bound is 330,805 bytes, including magic and at most 11 field
lengths. The receiver uses tighter per-field limits, including exact
regenerated lock/IR byte lengths. UTF-8, declaration-unit, source and
manifest validation are the same typed frontend routines as regular DPM.
The package format is versioned independently of IR and the manifest. The same
admitted inputs reproduce identical package bytes (the supplied budget is a
verification constraint, not embedded mutable metadata). No interpretation is
provided for arbitrary archives or older unsigned package files.

## Security scope

Content-addressed, not signed. Trust in the separately obtained hash remains
the caller's responsibility. The filesystem scope is the same as DPM:
bounded regular files, non-symlink/reparse final input and output directory,
explicit local paths, no overwrite, cooperating working directory; no claim
of safety under adversarial concurrent file/ancestor replacement. This is
not an OS sandbox, source authentication, native machine proof, dependency
resolver or package manager registry. It does not claim a later manual
`typed run` will enforce the same budget unless the caller supplies it.
