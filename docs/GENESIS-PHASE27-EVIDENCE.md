# Phase27 — explicit typed generic specialization, Python/Go import, Studio import

Base 2c7fe10ca6cb33a6b0b944900457b6441dc43d5b. Exact Linux x64 debug
Genesis SHA81918a725209992f92b7b5edc42bb0374fe1b1d277617ceb36ceb51b6406247d,
dur 3d9e527f33370b2942f341ad92bed0b693d29358558f9defc9d7c0c911d46162,
dur-next 070e70b377c4e3e1b88c7d0a0a837b7686a9d0380e4f9d9e822861d7277fb105.
Exact previous reference 3d424851d13f2d55c8bfb8b4e8653960c3b28e102d6eef779702c75f64818cc7.
Pinned Rust1.100.1, official Go1.27.5, LLVM19.1.7.

- Explicit one-concrete Bool or i64 specialization per ordinary unbounded
  template with direct scalar parameter: original generic frontend and
  concrete deterministic re-check, no new wire format, no inferred or
  multiple instantiations. Four focused test groups; 13 additional refusals
  incl dead conflicting selection. Independent original generic native
  `dur-next emit-rust` and typed VM, native C/Rust printed42; recovered
  specialized signatures/op stream exact. No general generics/traits.
- Strict source-only Python3 and Go fragments, pure Bool and explicit
  literal signed i64 main. Python 23 fixtures,46 actual original/exported
  CPython executions,5 trace controls; Go three test groups,151 independent
  actual native/CLI checks incl 48 Bool cases and MIN,16 trace, malformed
  host syntax and exact CRLF/semicolon checks. No arbitrary foreign
  truthiness or programs; no native binary import. [ADR0253](adr/0253-genesis-typed-scalar-specialization-and-imports.md).
- Studio real explicit typed Import surface: choose source-only or exact
  generated source+independently selected IR8 sidecar and language. Main
  process bounded regular file snapshots, fixed typed command, no
  execution/editor overwrite/fallback; separate recovered text panel,
  cancellation/staleness and metadata mismatch refused. Three additional
  IPC probes. Real exact production source/embedded hashes before/after
  actual sandboxed official Linux Electron45.8.2, marker
  ok:genesis-typed-import exit0 SHA
 0958728840d416963e737a217d46bf45d80fd4c69735ea9715f550fd7c7fe7c8.
  Actual 4 source-only and 4 metadata import routes, 8 independently
  recovered VM42, mismatch and both dialog cancel, unchanged source and
  editor, legacy capabilities preserved. Node72/72 no skips.

## Independent qualification

Acceptance24: 784 positive actual observations (712 source inputs
across native original/imported source/canonical IR/recovered plus72
signed i64 boundaries); mutant712 with exactly64 expected changes,
zero unexpected. 100 clean refusals incl eight malformed byte/size
controls, exact previous C/Rust typed source and bytes14 + legacy Python3,
246 named assertions, oracle4/4. [Reproduction](../tools/genesis/qa/ACCEPTANCE24.md).
Finite comparisons, not proof.

174 focused Rust passed + five external SDK/native gates separately
executed all pass +2 private DPM lib tests; strict all-target Clippy.
Prior acceptance20 2410/2410 actual native/LLVM, Sentinel102/102 no skip;
acceptance21 411/411, acceptance22 177 group assertions with 1940 actual
positive and144 mutant, extra67/67; previous acceptance23 **skip-native
regression** 13,539 group assertions, 3,730 positive actual VM and native
foreign-original observations, mutant44 expected no unexpected, prior
native export lane deliberately omitted for this local regression
(dedicated CI runs full). Independent Rust lazy138.
Linux portable190, extracted local test ZIP163 smoke/54 members synthetic
zero commit local only; Windows harness221 on Linux not native Windows,
package26, Studio layout5. No stable/proof claims.

Prior phase25 dedicated+full CI passed (745 tests, four external gates),
phase26 dedicated+full passed (751 tests, four external gates); dev and
Windows development refs promoted through both. Native Stage26 Mac actual
extracted Studio passed62 Node and19 checks, Stage25 Mac queue cancelled.
Stage25 and Stage26 Windows Studio both failed only the real DPM UI
test accessing null report; stage27 changes the test's synchronous
canonicalization to the exact async realpath used by main/core and adds
status/error diagnostics before report access. Production guard unchanged.
Likely alias fixture mismatch, not claimed fixed until actual Windows CI.
No native stage27 app qualified yet.
