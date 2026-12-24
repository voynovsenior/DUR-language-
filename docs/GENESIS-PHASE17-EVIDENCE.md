# Genesis phase17 — IR7 checked signed shift evidence

Exact parent `667503f6f511a2c2351a70401e981314d3cdee51` full frontend **669/669**, zero failures/ignored [CI](https://github.com/voynovsenior/DUR-language-/actions/runs/51575285751), dedicated DPM [CI](https://github.com/voynovsenior/DUR-language-/actions/runs/51575285878). Primary and Windows preview fast-forwarded to verified parent. New candidate native Linux debug SHA256 `161c32d71c09127fccc4fb4b7c72e9e862936a245b295fb093ff97c605a796ef`.

| Qualification | Observed |
|---|---|
| Focused Rust + strict Clippy | 95/95, zero failures/ignored; lint passed |
| Core mathematical oracle | 2380 signed edge/count cases, correct values/traps/fuel/PC |
| Independent acceptance | 1358/1358 final candidate; 45 generated native programs, incl default-edition Rust and C UBSan; 32 old wire/DPM observations |
| Morph | 96 actual C/Rust/Python outputs; 32 recoveries, 64 exact C/Rust metadata imports; ordinary foreign shifts refused |
| Trinity IR7 | 1772 vectors × 8 actual routes = 14176/14176, 3 structural roundtrips; altered arithmetic→logical right mutant 1792 intended mismatches, none unexpected |
| Prior Trinity IR6 regression | 11000/11000 plus Python source-only 6083/6083, 3+1 structural |
| Native LLVM x86-64 ABI | 89251 observations (58469 values, 30782 intended traps, no store on failure); ARM64 macOS and Linux relocatables cross-generated, not native Mac execution; 18/18 old LLVM target texts byte-identical |
| Sentinel boundary | 64/64 groups; IR7 source replay explicitly remains UNVERIFIED |
| Prior DPM black-box and Studio | 134/134 existing DPM checks; 9/9 Node tests, 5 preview packing tests; actual Linux Electron45.8.2 headless packaged-resource UI smoke `ok:genesis-ir7` exit0 with sandbox on |
| Timeline and packaging | 8/8 Time Machine tests, 26 packaging tests, 106 local preview checks, 85 extracted checks from local-only placeholder-commit ZIP, 131 Windows harness checks on Linux (not Windows proof) |

An independent test initially detected missing `TryFrom` prelude in default-edition rustc. Corrected only the new IR7 output and reran exact final candidate and direct tests, not a harness workaround. Existing C/Rust/Python/IR1–6 bytes unchanged in tested cases. Source-only ordinary foreign shifts are deliberately unsupported; no general IR7 machine proof or full system language release. [Semantic contract](adr/0244-genesis-ir7-checked-signed-shifts.md).

Exact Electron headless run used embedded `dur` SHA `50c724266febe81810edbcd29eec50b50c9a2ddd76924a193966c111328d4f8a` and the final compiler SHA above, official Electron 45.8.2 Linux ZIP digest `fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3`. Actual renderer/IPC, legacy Run 42, IR6 VM 7, IR7 VM 22, C/Rust/Python Live Morph and invalid-buffer refusal; not a visible desktop, not native Mac/Windows verification. New separate Studio CI requires `ok:genesis-ir7`. Prior verified DPM Windows portable archive [run](https://github.com/voynovsenior/DUR-language-/actions/runs/51577366637/artifacts/17764568696) passed 125 native checks repeated on extracted ZIP, including actual locked project. Mac remains pending.
