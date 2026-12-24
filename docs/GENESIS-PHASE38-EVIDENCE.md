# Genesis Phase38 — sequential joins, Go mutation, CPU tensors, total-local SMT, Find

Phase37 original `b5ca4d3f4829d662213ef024f7f4fcc311370bb2` dedicated
qualification hit a historical old Rust Bool-local refusal that was now
intentionally supported. The test-only successor
`4ccc76e1a7a3e891e0a5c7c9da37ee30345b61fc` adds explicit positive and prior
checks; CI is pending. No primary development ref was advanced prematurely.
Phase38 has this exact parent. Main and 2.1.5 are untouched.

Six Astra 6.2 agents performed independent development/qualification; root
integrated actual source and verified local examples/packages. Exact native
Linux x64 debug binaries (same official Rust 1.100.1, locked deps):

- Genesis `419b4f3689869ffed8cafde92ed777480257a79281d17f540c59dc4015b42e95`
- legacy CLI `084f299e64b944f57953a30767e67d43d23cc26f82fa32d76f17fbfb418ad6e7`
- dur-next `cd9a4ad20ef32889fdac83fd24cef1291cc917cf77f86de76e0cca5430ebcaf4`.

254 focused Rust plus 2 library tests, 7 explicitly run external native
lanes, strict all-target Clippy passed. Native signed boundary, trap order,
recovery and legacy wire gates retained. New actual examples return 42.

## Independent gates on exact final compiler

- New sequential joins and Go mutation suite: 3,735 positive observations,
  1,391 expected mutant differences out of 3,423 observations, 187 clean
  refusals. Original native Go, representative actual C/Rust/Go/CPython,
  source/wire/recovered exact behavior and fuel/trace. All six independent
  new and historical suites: 15,845 positives, 4,303 expected mutant
  differences, zero unexpected; 17/17 independent oracle tests. Exact
  reference/candidate pins unchanged after execution.
- DUR Next native checked CPU tensor module rebuilt with integrated dur-next:
  1,458 dynamic cases, including all 512 bounded matrix shapes, 1,034 good,
  91 shape/wire refusals, 333 checked-overflow refusals; 3 additional
  direct API and read-authority checks. Native binary SHA256
  `006121a55013dd76a63bb8031d434a48dc570b87d3bb76728d92effe8c623862`.
  A separately compiled index mutant was rejected (actual observed wrong
  values). CPU integer functions only, no GPU/training/ONNX claim.
- Sentinel 169/169 actual full gates, no skip, with pinned Z3 and LLVM
  19.1.7. New total-local verifier 5 actual solver-relative UNSAT and 4
  SAT mutants checked with original VM; 150 original-vs-normalized VM
  pairs, zero mismatch. No certificate, fuel/native machine proof.
- Studio 121/121 Node and 5/5 packaging suite, real sandboxed Linux GUI
  Find plus actual packaged-layout Electron smoke with both exact embedded
  compiler binaries, `ok:genesis-editor-find`. Actual screenshot generated
  from real renderer; no claimed native Windows or M5 run.
- Linux preview 224 actual checks; Windows host-harness255 on Linux
  (not Windows proof). Package unit26/26, including newly required sample
  inventory. No signed or stable installer claims.

[Semantic ADR](adr/0264-genesis-sequential-joins-go-mutation-cpu-tensor-find.md)
· [QA scope](../tools/genesis/qa/ACCEPTANCE35.md)
· [CPU tensor](GENESIS-INT-TENSOR.md)
· [Solver scope](../tools/genesis/sentinel/proof-l4-ir8-total-locals-tree.md).

DUROS stays paused until user directs otherwise. More significant core,
package, self-host parser and solver improvements remain separate candidates
and are not claimed as part of this phase.
