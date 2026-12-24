# Genesis Phase36 — bounded experimental qualification

Phase34 exact 75b39f657efe961bdd6e91197ea0a47ea9904096 dedicated51616680579
and full51616680417 both passed, 812 tests, zero failures, five explicit
gates. Both primary dev references advanced without force. Phase35 exact
0837c6400617b8db14ad1ea7c20302a894b3a565 full51617721100 passed821 tests,
zero failures, six explicit gates; dedicated51617721088 pending at
checkpoint. Exact Stage35 Windows Studio [native preview artifact](https://github.com/voynovsenior/DUR-language-/actions/runs/51617721004/artifacts/17780904492)
passed, outer SHA7d8c92a98af8688622ca06c35bcb34fea2932eb83a9be2405fbbd53c9ec6f1df.
Mac queued, no stable/notarized or physical M5 execution claim.

## Recovery and fresh actual qualification

The cloud execution environment reset before Phase36 was pushed.
Recovered the exact Phase35 public parent, verified the official Rust
1.100.1 components and locked dependency hashes; reproduced Phase35
compiler executable hash exactly. Restored source patches from previous
agent code and separately preserved private source checkpoints. Rust
importer binary and all seven Studio production source hashes reproduced
exactly; reconstructed chain and join implementations re-tested. New
integrated Phase36 compiler pin differs from pre-reset candidate; all
reported gates below were freshly executed on the reconstructed candidate,
not inherited from old receipts.

Exact debug Genesis c018f65a206b3e88e906ed7c5441bd55049fa87f2b1b7ce549d2cf0dada2fa4f,
dur b6a4fca09d31e8ce6e47c99130b6a20dd38677f401de7fd9993e5d67171241df,
dur-next 52963ff046831749d3678e6b44437bf6f9ebdbcbf60910bd63819d7869d33fb5.
Reference Phase35 9ba1797c661002e232c6ecc285724cc6159f43c11ec11bba9a062242e2c1cb7b.
244 focused Rust +2 lib tests passed, zero failures; six external native
import/export tests explicitly passed. Strict all-target Clippy clean.
Conditional join isolated34 groups, C/Rust/VM42, selected first trap before
continuation, old linear canonical IR exact. Rust arrays13/13 and177/177
independent re-run actual native/VM/reexports, original isolated binary
SHA5ee128ad8b6b34ed1ebc639aa3e05e1da43549aa3035d7abffdf1c15114aad5d
reproduced. Chain15/15 targeted including older ledger tests, strict Clippy,
fresh independent SHA/native C witness returned42 gas12 exact prior digest.
Separate no-money, no-network bounded single-data-cell contract replay.

All six independent actual final runs exact new pin exit0. Conditional join
2,536 positive +360 expected mutation, Rust arrays3,180 +865; combined
5,716 positive,1,225 intended mutation differences without unexpected.
Join7,448 named groups, Rust6,184; resource bounds, eager selected condition
once and one continuation, signed and Bool arrays and literal index refusals,
old exact wires. Independent chain114 named checks: exact domain-separated
binary hashes, two batches3 then64 inputs seq67 final42, gas20/30 then388/640
actual/static, deterministic replay, verification and input snapshots,
rollback on late trap/overflow, explicit external pins, no-clobber.
Prior linear3,856 +168, prior Python2,448 +676, prior package189 controls,
all no unexpected. Five oracle tests.

Sentinel156/156 actual final compiler+LLVM+native x86+local pinned Z3
(no skips). 11 nontrivial UNSAT equivalences,13 signed closed boundary
UNSAT; 8 actual SAT mutations confirmed independent integer evaluator and
trusted VM, including lazy-independent first fault order in pure
expressions. Results solver-relative, not independently checkable proof
certificates. Z3 local exact SHA 
7accc397d4ac387468b09489bdaff9d82bfac4ca6a7e339b8fbb2167edf9c1c0,
version4.13.3.0; official package archive not retrieved, not distributed.
Missing/wrong pin, timeout, malformed or unsupported always UNKNOWN.
CI actual solver gate conditional on exact library; otherwise explicitly
skipped, while local actual solver tests all ran. Prior ARM64/x86 direct
machine profiles remain unchanged.

Studio exact recovered production hashes 7/7 match original, fresh exact
candidate115/115 Node and5/5 package tests, official Electron45.8.2
Linux x64 sandboxed GUI marker ok:genesis-time-machine SHA
6604ddabaf3bd295697d5ed904e176825fcea0c5f7372dfc866ccfd9b7f0c693.
Actual before/after nested trace all snapshots independently verified
forward/back, actual trap and bounded512 truncation; source edit/close
invalidates; opening does not execute. Real new screenshots from rebuilt
exact pins, not previous screenshots. Linux preview220, Windows host-harness
251 on Linux, unit26, synthetic local extracted104 members276 checks.
No native reverse execution or Windows hardware claim.

Actual checked arithmetic native benchmark, 1,000,000 calls×5 repetitions,
all implementations exact independent checksum2269440522218458443,
687,062 returned,312,938 trapped. Median whole caller ns/call C++7.400,
DUR9.041,Rust16.075; compile wall medians47.050/76.547/98.894ms respectively.
One checked kernel on shared Linux x64; no general ranking. Raw metrics,
individual samples, RSS and object sizes with source are in
[checked benchmark](benchmarks/GENESIS-IR8-CHECKED-LINUX-X64.md).

User directs all work to Genesis; DUROS remains paused at delivered0.1.21.
