# Genesis Phase29 — bounded experimental qualification

Parent exact `d09d7b1bf06c4addbfef1e777716d5c3a9f14482` Phase28.
[Dedicated qualification](https://github.com/voynovsenior/DUR-language-/actions/runs/51601425274)
and [full frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51601425122)
both passed (764 passed, zero failed, five separately run external gates).
Both development refs advanced. Stage28 native Studio was still queued at
this checkpoint. Stage27 actual native [Mac ARM64](https://github.com/voynovsenior/DUR-language-/actions/runs/51598914890/artifacts/17774541775)
and [Windows x64](https://github.com/voynovsenior/DUR-language-/actions/runs/51598914890/artifacts/17772754025)
remain verified, 21 extracted checks each. No notarized or publisher-signed
installer and no user's M5 install claim.

## Phase29 actual cloud Linux qualification

Official pinned Rust1.100.1, 11 locked dependency archives independently
matched Cargo.lock, Go1.27.5. Exact debug compiler SHA256:

- dur-genesis `b9f334d12b2d2fd176063179da621d58e6e34230ce36be227d3776bcd12482c5`
- dur `80d5d05bd82ab8d06a36bb16a82749b9b2cd722ee901c63627a8386f8c77e5a4`
- dur-next `3799704bb2abb96ad5d6b2b5e010c82af0d03f69371baf6fbfee701d3911fc1e`
- Parent Genesis `ed38954158d037f37a861d7cf4629f48345414f50f63eb7f35f02b1700a09366`

182 focused Rust tests, zero fail, five external actual tests separately,
2 extra lib tests, strict Clippy. Nine generic groups, actual VM/C/Rust
returned42, original checker + concrete deterministic checker/cycle caps,
prior two-type IR8 wire exact. Six Go importer groups; isolated independent
748/748 actual Go1.27.5 native+CLI checks incl 341 outputs, 25 lazy trace,
bit-clear and precedence, signed boundaries, refusal of real native wrap,
prior three Bool source and IR bytes exact. Legacy unchanged.

Independent acceptance26 exact final: 3,338 vectors × 4 original native Go,
VM source/IR/recovered =13,352; 57 vectors ×4 actual reexports C/Rust/Go/
CPython=228; 13,580 positive observations, zero discrepancy. Mutant same
13,580 observations, 440 expected changed values, zero unexpected; 97 named
checks incl 49+3 clean refusals, 20 previous source/IR/VM/export bytes,
canonical recovery and no-clobber; oracle suites 8/8. Adapted acceptance25
exact final compatibility subset31/31 (dual/single/Python bytes and new
nested concrete positive source/wire/recovered result); exact final old full skip-native regression 11,208
positive observations, 1,316 expected mutant differences, no unexpected,
499 named checks. Stage29 dedicated CI runs full native regression again.
Acceptance24 previous mixed language test rerun exact, three prior Go
refusals now explicitly positive native+VM; 86 other refusals, 8 malformed,
12 newly admitted positive comparisons (including Python), and Go151/151.

Sentinel L4 pure Bool direct calls v4: fully validated acyclic reachable
Bool graph, totality by induction and exhaustive finite selected domain.
111/111 full Sentinel groups without skips including real LLVM19 Mach-O
controls; 21/21 focused Boolean proof groups on exact final, positive/mutant, 256
input parity oracle, local+branch, nullary nested, budgets and malformed/
dead branch refusals; actual compiler/12 VM oracle comparisons; four valid
old profile/counterexample report bytes identical to prior checker. No
machine/native proof, fuel equivalence or generalized memory claim.

Studio actual explicit Save As on retained immutable IR8/LLVM result;
83/83 Node (no skip), 5 package groups; real pinned Electron45.8.2 Linux x64
sandboxed BrowserWindow/IPC `ok:genesis-ir8-save` marker SHA256
`7bfb866d88c3bb28300e454fdf513ce5c4cc9d39cf9908ff48e753a0ab14a7f1`.
Exact saved bytes, stale/invalid/cancel/refuse collision, no stray temp or
editor source changes; prior Run/Morph/DPM/import/inspect all retained.
No native Phase29 Studio preview until independent CI.

Portable Linux197, Windows host-harness228 on Linux (not Windows proof),
local synthetic-commit package 58 members /170 extracted smoke, not
published; 11 package units and broader tool groups 93/99 +6 optional
skips. (Separate Sentinel actual compiler tests above.)

DUROS independent 0.1.15 signed complete ordered checkpoint ancestry audit,
2–16 bounded exact independently pinned checkpoints and n−1 permit links,
replay actual journal once; signed fork, authentic direct skip under old
index, stale pin/head/CAS, reorder/tamper/missing refused. Read-only, no
retention enforcement, device or APK changes. 108/108 actual host groups
including six new Ed25519 groups and three real prior Genesis compiler
checks pinned ed389541..., source archive 108 regular unique members.
