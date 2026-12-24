# Phase26 — terminal lazy Boolean return and finite tree proof

Base d001eeb79fd71b69802d7d6a434baf78e4f37e61. Exact local Linux x64 debug
Genesis SHA3d424851d13f2d55c8bfb8b4e8653960c3b28e102d6eef779702c75f64818cc7,
dur 0d38f83bba10adb93aeee50d6565e36ac359d31d03f62310b213cf72244b5627,
dur-next 6af030e7b380298961af15916d4fa4196f978483362197b43c80430b1f3b76c4.
Exact prior binary SHA ae18beccd8b3e04f0b96d44b731e2de7997119a8209fb4c8ca511927de912905.

- IR8 terminal Bool return accepts root short-circuit trees, including
  logical negation. Reuses branch/ret wire, no new op/header, left-to-right
  first-trap and exact executed fuel. Local initializers/call operands/
  equality operands with lazy expressions still rejected. Core focused
  agent: 16 groups incl exact depth16 accepted/17 refused; prior twenty
  example route outputs unchanged.
- Strict restricted C11 and Rust source-only Bool fragments now support
  lazy logical root returns and terminal conditions. C 31 VM fixtures,
  62 actual C11 UBSan executions original/export and five trace cases;
  all 14 previous C source outputs/IR pairs identical. Rust five test
  groups, 138 independent native/CLI checks incl 48 native answers,
  16 trace checks and three old exact source/IR pairs.
- Independent [L4 Bool tree](../tools/genesis/sentinel/proof-l4-ir8-bool.md):
  canonical preorder, bounded depth16/ops256, both branches validated,
  pure Bool args/const/not/eq/ne/branches only, no calls/locals/integer
  arithmetic. All 2^n positional inputs for <=8 Bool args. Distinct tree
  profile; 17 old leaf report comparison dictionaries byte-identical.
  12/12 focused actual tests, 24 actual VM results match independent
  oracle; mutant witnessed inequivalence. No source, fuel, native, machine
  or whole-program proof.
- Independent actual native LLVM x64 ABI 242 checks at O0 and O2, returned
  Bool/Int, invalid byte, caller canaries/no write on trap, skipped zero
  divisor, nested Bool. Four ARM64 relocatables cross-generated only.
  [Harness](../tools/genesis/llvm/smoke_ir8_lazy.py); native C/Rust/Python/Go
  success42 and reachable div0 trap, metadata all eight reconstructions
  matched typed operation and signature structure.

## Regression
164 focused Rust passed + four external gates separately all passed, two
private DPM lib tests; strict Clippy. Prior acceptance20 2410/2410,
acceptance21 411/411, acceptance22 177 group assertions incl 12 previous
typed byte pairs, 1940 actual positive observations and 144 intentional
mutant differences; extra67/67. Sentinel102/102 (no skips).
Linux portable186, extracted local test ZIP159 checks/51 members
(synthetic commit label; no artifact distribution), Windows harness217 on
Linux, package26, Studio layout5. Exact official Linux Electron45.8.2
sandboxed real UI/IPC Node62/62, marker ok:genesis-typed-dpm exit0 hash
429f92c20c2bf0d5c70f4c29093624ae5c828295919402089b836b7229f5cedb; both
embedded binaries unchanged before/after. New lazy return bundled CLI
smoke proved main42, skipped false and selected division trap. Native exact
stage26 Mac/Windows not yet qualified. No stable certification.

## Independent acceptance23

Exact final compiler against exact previous binary: 13,549 named group
assertions, all passed. A handwritten mathematical oracle checks 1,118
vectors, 181 first arithmetic traps (89 invalid shift, 63 divide by zero,
29 overflow), exact fuel/trace and one-unit-short budget. 8,944 positive
actual observations (VM source/IR/recovered, native C/Rust/CPython/Go,
host LLVM x86-64 ABI), mutant same 8,944 observations with exactly 32
intended changed values, no unexpected discrepancies. Independent
C/Rust source-only native original/imported source/IR/recovered on 47
vectors each: 376 positive, 376 mutant with 32 intended changes, no
unexpected. 24 clean source refusals, 42 legacy and 20 typed old byte
comparisons, depth boundary. Oracle unit4/4. [Reproduction](../tools/genesis/qa/ACCEPTANCE23.md).
No general mathematical equivalence or machine-code verification implied
by these finite tests.
