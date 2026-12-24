# Genesis Phase31 — bounded experimental qualification

Phase29 exact `bddf2dad3ff1900a7515bec61c2e70908458b334` accepted after
[dedicated rerun](https://github.com/voynovsenior/DUR-language-/actions/runs/51604316810)
passed and [full frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51604316804)
769 passed, zero failed, five gated separately. Both dev refs advanced.
Phase30 exact `5118daf9a0d892d25eed45404394a4e25d503466` [full frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51607577602)
778 passed, zero failed; [first dedicated](https://github.com/voynovsenior/DUR-language-/actions/runs/51607577821)
failed in the historical QA acceptance25 because prior Phase29 already supports
an explicit nested concrete generic call; fixture incorrectly required refusal.
Test-only correction `81d9c6997f43adcd4f8eb6149e29bf2e66a7dc71` directly
parented to original Phase30, identical production/compiler code. Compare
previous nested canonical wire and VM bytes exactly when prior capabilities
explicitly support, else require actual refusal; direct exact prior and current
wire SHA `204041e956de566e1a8447f20a78e4f03f87079e2ef113ce8116f77ee6710029`
matched, full adapted acceptance25 skip-native 11,208 positive and 1,316
expected mutant differences, no unexpected. Corrected exact [dedicated](https://github.com/voynovsenior/DUR-language-/actions/runs/51609932997)
plus full frontend51609932907 and Studio51609932978 pending. Phase31 parent
is corrected Phase30 commit. Primary refs remain accepted Phase29 until
both exact Phase30 correction gates pass. No main/2.1.5 modifications.
Phase30 native Windows Studio [artifact](https://github.com/voynovsenior/DUR-language-/actions/runs/51607577692/artifacts/17777302169)
passed on exact original production code; Apple Studio pending. Phase29
Windows Studio passed, corresponding Mac cancelled. No notarized or signed
installer and no user's M5 install claim.

## Phase31 actual cloud Linux qualification

Pinned official Rust1.100.1, 11 locked dependency archives, Go1.27.5,
LLVM19.1.7 SHA verified. Exact debug binaries SHA256:

- dur-genesis `8c09904f124c8d69580fb2b3b30ff2a7d169e5bc3bc7710978d2e8921b047cb9`
- dur `97c2864495c26f61d1ca1fc92d4a98b9d366cfd525f2d38141e39d535023c4c4`
- dur-next `aaa238e8e6632dfee1e4f8ad3cee629189a6d2237d1ca8370ef97397856fd47a`
- prior `71d57a5fb0b795cc199349932505cd42bf4211f6565ae24791b0f3c6768e87df`

201 focused Rust tests pass, zero failures, five explicit external actual
separately executed gates, two lib tests, strict Clippy. Immutable root tuple
1..8 scalar fields: 17/17 isolated core/generic/tuple groups, actual final VM42
fuel31 and C17-O2/Rust-O native42, first unused field divzero trap preserved
(native exits1 no output), original operand order/resource constraints; old
IR byte parity. Go static div/rem/shift 9/9 groups, isolated native/CLI
791/791 incl161 actual trusted result comparisons and73 boundary refusals;
Rust static operations 9/9 groups,29 new actual debug/release outcomes
58 total +prior176, 23 previous source/IR bytes equal; unsafe wrapping refused.
DPM typed locked inventory test2/2 v2/v3 exact hash+ordered sources, stale
aux lock/no-write verified. Actual Studio inspector of same exact data.

Acceptance28 exact final: static Go 428×4 +17×4 reexports=1780 positives;
tuple848×4 VM source/IR/handwritten scalar/recovered +47×4 native exports=3580;
total5360 positives zero discrepancy; mutant same5360 rows,996 expected
changes zero unexpected. 10,480 named assertions including6,784 exact tuple
fuel/trace,1,696 source/IR trace and completeness,160 static+15 dynamic Go
refusals,20 tuple refusals,7 prior Go exact source/wire/etc. Independent
Rust static 1780 positives and636 expected mutant changes, zero unexpected;
244 named checks including160 static/15 dynamic refusal. Combined7140
positives and1632 expected changes. Adapted prior acceptance26 exact final
13,352 positive original Go/VM observations + equal mutant424 expected;
103 named including four static now actual positive,48 refusals, prior bytes.
Adapted prior acceptance27 exact11,096 positive C/Rust/VM observations,
mutant512 expected no unexpected,232 named incl56 DPM,28 prior byte checks,
89 refusals,2 newly accepted Rust static native+VM; both older regression
runs explicitly skip reexport lanes which new acceptance executed. Oracle12/12.

Sentinel115/115 actual compiler+LLVM no skips, separate actual tuple
Bool lowering vs scalar proof v3 VERIFIED all four domain values and mutant
FAILED witness; only existing IR8 return-only proof, no tuple-source/native
proof. Studio94/94 Node no skip, package5/5, actual official Electron45.8.2
Linux x64 sandboxed main/renderer marker ok:genesis-dpm-inventory SHA
`7e5ec245633c1d7900d0f6cf7f7ef9e68fa7d202a2ded790aedac57ec2a1fe2c`.
Actual staged and independently extracted demo-only ZIP verifies v1 2/2,
v2 2/2, v3 three ordered exact hashes and test1/1; no mutation. UI actual
V2/V3 inventory digest/order, stale refusal, switch/cancel, previous feature
gates. No native full Studio ZIP claim. Linux206, Windows host-harness237
Linux only, local synthetic fixture63 members180 extracted (not distributed).

DUROS independent 0.1.17 host signed pure DURpkg→distinct signed runtime
permit→actual Shield/VM bridge. Independent package/authority/compiler/IR
pins, exact one runtime/main.durir and empty caps, verify-only or explicit
bounded controlled run. Actual return42, division_by_zero, insufficient
fuel refusal. 120/120 host groups incl six new signed package runtime
and four actual prior native compiler groups. No installation/device/OS
sandbox claim. At 18:04 user changed architecture: standalone custom Linux
kernel adaptation + own userspace and integrity hashes, APK compatibility
separate isolated runtime/framework, NOT Android-based root OS. Previous
APK is visual demo only. A separate actual Linux-first emulator feasibility
and boot prototype task has started, no physical A51 or bootloader action.
