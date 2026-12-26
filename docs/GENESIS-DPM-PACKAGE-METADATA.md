# DPM canonical pinned package admission metadata

```
dur typed package metadata PACKAGE.durpkg --sha256 TRUSTED_PACKAGE --budget N

dur typed package verify-metadata PACKAGE.durpkg --sha256 TRUSTED_PACKAGE --metadata META_FILE --metadata-sha256 TRUSTED_META --budget N
```

Metadata is derived from actual admitted immutable `DURPKG 1` bytes, not a filename or untrusted sidecar's descriptive claims. The existing package SHA-256 pin, full manifest/source/lock/IR admission, exact embedded canonical IR and logical resource plan are required. No package format changes. Output is canonical ASCII `DURPKGMETA 1` with LF final, package SHA/byte length, exact name/version, manifest format/hash/byte length, lock and IR SHA/byte lengths, exact ordered source inventory (`source PORTABLE_FILE SHA256 BYTE_LENGTH`), then actual logical `max-fuel`, `max-call-depth`, `max-frame-stack`, `max-frame-locals`, `max-live-scalar-slots`. Lengths and hashes are re-read from the same in-memory admitted package framing. Source order is manifest entry then declared modules. No user-supplied prose, author, license, dependency information or free-form path is inferred. Logical VM bounds are not native timings, stack bytes, allocator limits, vulnerability assessment or proof of arbitrary behavior. The output is budget-independent for any sufficiently admitted budget, because the logical bound rather than caller budget is serialized. Metadata is bounded to 16 KiB.

`metadata` prints only exact text to stdout. The caller may separately save or review it and obtain a genuinely independent trusted metadata SHA-256. `verify-metadata` reads bounded regular package and metadata files, requires independently trusted package and metadata SHA-256 pins, then regenerates the canonical manifest from the actual admitted package and compares **all bytes**. Matching metadata digest alone is insufficient; newly rehashed forged/stale metadata fails the canonical recheck. Metadata from another valid package is not accepted. The JSON receipt profile `genesis-typed-pinned-package-metadata-v1` includes exact name/version, package/meta pins, actual byte/source counts, `canonical_metadata_verified:true`, `package_native_dependencies:false`, `linked:false`, `signature_verified:false`, `executed:false`, `wrote_files:false`. Existing direct/graph dependency commands and package formats remain unchanged. No writes, installation, remote registry, network, package execution, linking, signing, or OS sandbox claim. Trust is relative to independent pins and caller-controlled local directories, not authenticity from local self-consistency.

Independent Python CLI oracle parses actual prior package binary framing (big-endian field lengths), derives manifest/source/lock/IR hashes and byte counts independently, obtains the actual prior native logical envelope from package verify, and compares exact generated metadata plus independent-pin verification; tests format2/3 source order, distinct original source bytes, exact budget-independence, stale/cross-package/rehashed forged metadata, tampered package framing even with fresh hash, missing/oversized/nonregular/symlink inputs, and unchanged snapshots. Synthetic fixtures only.

```sh
python3 tools/genesis/qa/dpm_package_metadata_oracle.py --dur path/to/dur --genesis path/to/dur-genesis --reference path/to/prior/dur-genesis
```
