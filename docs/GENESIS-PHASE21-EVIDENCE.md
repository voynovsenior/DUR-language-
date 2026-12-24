# Phase21 — actual locked DPM tests in Studio and stronger Morph evidence

Parent b444109c728555a356f524d4919d7ded4fa385db. Compiler source unchanged:
actual exact debug dur-genesis SHA bea64a04173ea7ea1bcae30e35b83fdf4d48a50a9ccac6e283adc76c0411f131,
legacy dur d69cf1894dc7d06913b69b5b38af0d77c8a01606dedaf471662509575fb634aa.
Pinned offline Rust/Cargo 1.100.1, five official component hashes and 11 pinned
dependencies checked.

DPM panel: local native folder picker, selected canonical directory identity
retained only in main process; fixed zero-argument renderer calls and fixed
compiler argv with no shell. No automatic test execution. Pre/post directory
identity checks and dirty/version guard, single-flight test/picker; bounded
strict report JSON including failure; invalid/untrusted result fails closed,
raw compiler diagnostic not shown. UI displays per-test value/trap/fuel, no
HTML injection, stale output cleared on cancellation, close or dirty buffer.
Does not claim immunity to hostile concurrent filesystem TOCTOU or arbitrary
process isolation. CLI is trusted and the VM is bounded.

Actual Node tests 32/32, zero skips; independent actual IPC/core/renderer
harness 10/10 includes genuine locked CLI; package structure 5/5, separate
actual bundled locked demo test 2/2 no file mutation. Main generates its own
temporary pass/fail projects for smoke, no production renderer path override.

Actual official Electron45.8.2 Linux x64 archive
fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3,
fresh resource injection with exact binary hashes above. Embedded source hashes:

- main.cjs 59c9f952c80a20e97380f04067a9b3a85267eb3cdab9207207cab66518495955
- preload.cjs 91e8d8b059c9076da92a0fb8dce47400c75e8b63389f587e27e3dee1d68b13ee
- core.cjs e709b8dcd184466af47d90eba50cc88da060de202c3e796f9798c501be7310b1
- dpm_panel.js a990c71837cea9343f96e7a65b0ebbfc7fe359e3a178418048f68183fceda4eb

Actual BrowserWindow renderer and IPC, no sandbox-disabling flags. Run42,
IR6/IR7/logical/Bool Live Morph C/Rust/Python, invalid buffer, DPM pass 2/2
then fail 1/3 (nonzero+division trap), cancellation clears, panel closes,
all temporary sources/locks byte-identical with no added files. Exit0 marker
`ok:genesis-dpm` SHA
0f8eae15dffc26721eb81fa933973ba086ffba1fce22a2a51baeac4f199901f6.
No native Mac/Windows qualification for this new panel yet.

Independent foreign literal shift lane: 1144 unique mathematical integer
vectors (440 left,704 right, all counts0–63), both original native rustc and
CPython executions, imported VM, actual C/Rust/Python exports, recovered VM.
13,728/13,728 observations on exact compiler, 296/296 unsupported inputs
refused,24/24 structural recoveries and12/12 cross-language batch IR equal;
mutant2 changed inputs ×12 routes → exactly24 intended divergences, zero
unexpected. Three oracle tests. Host LLVM optional lane omitted locally
because LLVM tools not restored; no machine proof. Run:
```sh
python3 tools/genesis/trinity_foreign_literal_shift.py --dur target/debug/dur-genesis
python3 tools/genesis/trinity_foreign_literal_shift.py --dur target/debug/dur-genesis --negative-control
DUR_COMPILER_PATH="$PWD/target/debug/dur" DUR_GENESIS_PATH="$PWD/target/debug/dur-genesis" node --test studio/test/*.test.cjs
```
Finite observations not unique program counts. New exact CI pending.
