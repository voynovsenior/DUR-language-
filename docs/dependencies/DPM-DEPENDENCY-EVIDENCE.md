# Phase16 DPM: dependency inventory and lockfile evidence

Read-only review of the integrated Phase16 root Cargo.toml/Cargo.lock
against Phase15 parent 15b9ca9 and the existing runtime/host manifest and
lock. No compilation or machine-code checking is part of this audit.

## Exact findings

- The root direct dependencies change only by adding sha2 = "=0.10.9".
  ethnum remains exactly 1.5.3 with its previous complete lock entry.
  Root package name/version/edition/license and other manifest data match.
- Runtime/host already declares sha2 = "=0.10.9". Its Cargo.toml and
  Cargo.lock match the Phase15 baseline byte-for-byte; every one of the
  eleven root registry dependency entries exactly matches its existing
  runtime/host lock record (name, version, URL, checksum, dependency edges).
- The ten new entries are precisely the reachable locked sha2 closure,
  including a build dependency and target-conditional libc. All eleven
  cached .crate SHA-256 digests match their respective Cargo.lock checksums.
  All 659 regular extracted files match archived bytes; the verifier
  refuses additional local files except Cargo's .cargo-ok marker.
- Four `cargo tree --locked --offline --target TRIPLE -e normal,build`
  resolutions succeeded. x86-64 Linux and Windows MSVC each resolve 10
  registry entries; ARM64 Linux and ARM64 macOS each resolve 11, because
  cpufeatures includes libc on these ARM64 targets. This verifies
  dependency resolution only, not native compilation or execution.

| Root registry crate | Exact version | Manifest license (verbatim) | License files in verified archive |
| --- | --- | --- | --- |
| block-buffer | 0.10.4 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| cfg-if | 1.0.5 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| cpufeatures | 0.2.17 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| crypto-common | 0.1.7 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| digest | 0.10.7 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| ethnum (pre-existing) | 1.5.3 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| generic-array | 0.14.7 | MIT | LICENSE |
| libc | 0.2.191 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| sha2 | 0.10.9 | MIT OR Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |
| typenum | 1.20.1 | MIT OR Apache-2.0 | LICENSE, LICENSE-MIT, LICENSE-APACHE |
| version_check | 0.9.5 | MIT/Apache-2.0 | LICENSE-MIT, LICENSE-APACHE |

The slash spelling of version_check is preserved exactly as published in
its crate manifest, not converted to a new SPDX assertion. Inventory JSON
includes the exact SHA-256 of every license file and crate archive, lock
edges and file counts. This is source/license evidence, not legal advice,
a license compliance determination, provenance beyond the locked registry
checksums, vulnerability scanning, or proof of supply-chain safety.
Distribution should preserve applicable notices/license texts. No audit
of live advisories was requested or performed.

## Reproduction

Run from the common workspace using Python 3.11+ and the local Cargo cache:

```sh
python3 tools/genesis/qa/verify_dpm_dependencies.py \
  --repo . \
  --baseline /path/to/15b9ca9-checkout \
  --cargo-home /path/to/cargo-home
```

The verifier performs only reads and prints JSON to standard output. It
requires the **exact** baseline and Phase16 dependency shape and rejects
drift; it does not fetch artifacts. See inventory.json and cargo-tree.txt
for the recorded result (checkout path normalized). Lock and host file SHA-256:

- Root Cargo.lock: 39262356ac51d44fae58301eaa8aee1342e144eb3f6157027a448f6b0b5301d8
- runtime/host/Cargo.toml: 6c61319e3a7c043cb6ca02a1b4fc5e9ad65d8325c205d6347f45cfc95c334175
- runtime/host/Cargo.lock: 360c8e802a401366e067b54276bf177b55beba4890bc4d9bfe3efcce7db9f340

The repository includes `THIRD_PARTY_NOTICES.txt` containing the verified upstream license texts, de-duplicated only by identical SHA-256 with associated crates listed. Genesis portable package and new Studio preview packager include the notices. This does not constitute a full legal compliance certification.
