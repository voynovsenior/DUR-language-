# Genesis Phase32 — bounded experimental qualification

Phase30 corrected exact 81d9c6997f43adcd4f8eb6149e29bf2e66a7dc71
[dedicated](https://github.com/voynovsenior/DUR-language-/actions/runs/51609932997)
and [full frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51609932907)
passed, 778 tests, zero failures, five separately gated.
Phase31 exact a9e1e293e98336d441b03fd5d92cf18d282e1211
[dedicated](https://github.com/voynovsenior/DUR-language-/actions/runs/51611173340)
and [full frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51611172966)
passed, 788 tests, zero failures, five separately gated. Both primary dev
and Windows preview refs advanced sequentially without force. Exact Phase31
Windows Studio [native preview artifact](https://github.com/voynovsenior/DUR-language-/actions/runs/51611172964/artifacts/17778093096)
passed; outer archive SHA ccea12a9117ff796c94dbe44fe0732f8d4d6dbd44f59d74121b8fa843cd3f938.
Mac job still queued as of this checkpoint. No main/2.1.5 modification,
notarization, native M5 installation, or stable release claim.

## Actual Phase32 local candidate

Exact debug compiler pins (official Rust 1.100.1 / locked dependencies):
- dur-genesis 14cfc2222b0f55a150bd3f34740130d108ac66aa1053393f875780301c5b6356
- dur e949dfad0e5e635ffd3c649f880722d4a7cfeb12fbd97a938bce1dd032072035
- dur-next 8dd19075d7029b2c82aaabf1990b667478defd18901b4ce8b25d8846f7ac3d64
- previous Genesis 8c09904f124c8d69580fb2b3b30ff2a7d169e5bc3bc7710978d2e8921b047cb9

209 focused Rust tests and 2 library tests passed, zero failures;
five gated external compiler/native tests explicitly executed, all passed.
All-target strict Clippy passed. Nested immutable tuples (depth 3, 32
leaves) isolated 20/20; actual VM/C17-O2/Rust-O returned 42; an unused
first nested div0 still trapped before later overflow (VM pc2 fuel3, native
exit1/no stdout). Prior flat tuple canonical bytes exact. Rust immutable
local i64 witnesses 11/11, 32 new native debug/release observations,
30 prior exact source+wire pairs; Go witnesses 12/12, actual Go 1.27.5
original/VM/reexport Go and C all returned 42, previous wire exact.
Both C-like generated source and IR retain executed Bind/Local and
arithmetic instructions, not constant-folded witness statements.

Independent QA exact Phase32: nested tuple 4,364 positive observations
(1,044 × 4 VM paths, 47 × 4 native C/Rust/Go/CPython); equal-size mutant
696 deliberate differences, no unexpected, 12,618 named groups including
8,352 exact fuel/trace and 2,088 trace completeness, 22 refusals. Local
witnesses Go/Rust 3,584 positive actual original/native reexport/VM
observations, 976 expected mutant changes, no unexpected; additional 40
chain native/VM observations, 1,692 retained op assertions, 385 refusal
controls, 2,257 named groups. Combined new positives 7,948 plus 40 chain.
Nested Bool independent L4 exhaustive 8-value proof, mutant FAILED with
witness, 24 actual VM controls; six narrow i64 L4 UNKNOWN controls and two
trap-reordering/loss counterexamples. Adapted prior acceptance28
5,104 positives/956 expected mutant, 10,559 named checks plus exact prior
wire/VM; Rust 1,712 positives/616 expected mutant, 313 named checks;
old runs explicitly skip reexport lanes which new suites execute.
All unexpected discrepancies zero. Oracle four tests passed.

Sentinel 127/127 actual full suite, no skips, actual LLVM19.1.7.
L4 explicitly opt-in closed total constants v3, 828 actual closed
expression VM comparisons; exact arithmetic proof argument, no erasing
faults or nonliteral subtrees. Independent reviewer found no scope issue.
L5 actual cross-generated LLVM19 arm64-macos Mach-O object SHA
69e7229ede0112f6fb86c917b46ac2dc6d35d281459c74894ef1a31e6d0ecde9,
11 selected signed i64 exact machine templates, 1,696 one-bit instruction
mutations and 15,488 truncated object prefixes refused. Source replay
binds exact canonical output from supplied trusted compiler. Only selected
leaf machine meaning under documented AAPCS64 assumptions, not general
IR8/source/linked/native hardware or certificate. See proof notes.

Studio exact source/embedded pins: 100/100 Node and 5/5 package tests,
real sandboxed Electron45.8.2 Linux x64 marker ok:genesis-dpm-preview
SHA aa294646a9675afbe28f5e3bbb97662c7047565924709fa330efe2f3521339a5.
Actual DPM V2/V3 every file's read-only preview exact bytes, different
module mutation blocks previous receipt for unchanged main, no write or
editor change. V1/V2 staged 2/2 and V3 ordered inventory and 1/1 test.
Linux preview 209 checks, Windows host-harness 240 on Linux (not Windows),
26 package tests. Local-only synthetic metadata fixture archive 72
members, 208 exact extracted smoke checks including all 11 L5 leaves
and 11 mutations plus L4 v3 success/constant-trap refusal. Not distributed.
New stage CI pending.

## DUROS independent work

User changed architecture to standalone Linux-first own userspace and
adapted Linux kernel with cryptographically hashed integrity, APK support
only via separate isolated compatibility layer. DUROS 0.1.19 was built
from authenticated Linux 6.12.117 distribution source using custom
x86_64 config (network/modules disabled), exact bzImage SHA
df0d1cc74ce0531c692fb7abbaf24f8f9bdbe61e55f2ef7d2058030b0464cca7.
Actual QEMU TCG boots: own static C PID1 verifies two SHA256 files and
manifest pin before READY, modified payload and modified/rehashed manifest
safe halt. Three original distribution kernel and three custom kernel
gates passed, all power down exit0; repeated boots not double-counted.
120 previous host groups and 6 new boot host tests; 0.1.19 source checkpoint
reproducible, 138 regular files and raw serial logs. No Android/AOSP/BusyBox
as base, no physical A51 or ARM64 port confirmed. Separate later A51
source/config preflight: Linux 6.12.117 inspected 25 files, 7 DTB targets,
no matching A51/9611 source hints in inspected scope; exact Samsung OEM
tree/firmware and hardware unverified. APK optional binderfs/namespaces
config only; no APK execution claim. Native ARM64 generic virt emulator
build planned/underway separately, no phone flash or unlock.
