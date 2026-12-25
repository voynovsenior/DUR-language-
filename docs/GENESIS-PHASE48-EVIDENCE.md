# Genesis phase48 — bounded range joins, DSM1, CIB3, ELF and native installer preview

Development checkpoint, not a stable release. Parent: `ad19673a690770d2a6035718291b82a50967ace1`.

Exact Linux x86_64 local binaries, Rust 1.100.1, Go 1.27.5, LLVM 19.1.7:
- `dur-genesis` SHA256 `df36b71252cb9384914e54555ddcf3dbe227b500281263600c35f8b07eaa3bd3`
- `dur` SHA256 `0e9cc00548e7765ed0bd8650523ef0614912a2c83c125638eb44d57ba701eab5`
- `dur-next` SHA256 `7171a773c50fd9cab9e622198c734644bd41bc6a0b61d291dd9f51edee79c54c`

Core: bounded sequential literal range loops mixed with scalar conditional
joins. Authored gate 768 actual VM observations and 128 native C/Rust/Go/Python
reexports, 64 intended mutations, 17 old wires exact, two recoveries.
Independent gate 609 control +609 mutants, 259 expected changes, 27 old
wires exact, six structural recoveries; two formerly refused fixtures now
correctly admitted only within new scope, all other relevant refusals preserved.
Historical range 576+576 (52 intended), 904 fuel/trace, 42 prior bytes exact.
Historical C range 1017+1017 (720 intended), all comparison gates zero unexpected.

DUR SDK signed DSM1 manifest: checked Ed25519 against public RFC8032 vector
and 2,051 independent native cases plus three authority/pure checks. Previous
DCL1 chain 3,016+16+3 tests and identical native binary SHA.

Self-hosting: bounded CIB3 wire for typed terminal branches: 139 original
encode/decode/refusal cases plus four authority checks; prior 997+8 exact
native regression. Full self-hosting is not claimed.

Sentinel independent ELF profile now parses exact canonical CIE/FDE layouts
for even and odd symbol counts. Validates relocation fields and final padding
without loosening earlier rules. Actual 28 LLVM objects, 112 scoped functions,
112 negative live boundary mutations and 11,072 metadata bit mutations
rejected. Full 224/224 Sentinel tests with actual pinned local solver/LLVM; no
blanket machine-code or unwind correctness proof.

Compiler 288 focused tests +4 project/lib/bin +14 actual external tests, strict Clippy, pinned native
LLVM object CLI 28 checks, Linux preview 226 checks. Studio 138 Node tests,
18 portable packaging tests, actual two sandboxed bundled GUI runs including
range/joins source, live Rust export and VM -41; no Mac/Windows hardware GUI
execution claimed by local tests.

Native macOS ARM64 DMG and Windows x64 NSIS EXE paths for CLI and Studio added.
They publish workflow artifacts only after installing and running the real
native programs; existing ZIPs retained. Linux portable tests do not establish
native installer success. Mac builds are ad-hoc, Windows unsigned; neither
publisher signing nor a stable release is claimed.

[Machine-readable evidence](evidence/phase48/).
