# Trinity explicit vector differential execution (experimental)
A reusable POSIX-host Python 3 standard-library CLI compares actual
checked DUR IR8 VM behavior against actual generated JavaScript ESM
under explicitly pinned trusted local Node and compiler binaries.

```sh
python3 tools/genesis/trinity_vectors.py --input program.dur --vectors vectors.json \
  --compiler /trusted/path/dur-genesis --compiler-sha256 HEX \
  --node /trusted/path/node --node-sha256 HEX
```

Vector schema (1–64 rows, 0–16 arguments per row, canonical signed decimal
i64 strings and primitive bool only; duplicates in JSON object keys refused):

```json
{"format":"dur-trinity-vectors-v1","vectors":[{"function":"sum","args":["9223372036854775807","1"]},{"function":"main","args":[]}]}
```

The runner admits .dur source or canonical .durir, snapshots it into
private temporary storage, re-derives canonical typed IR and emits a
fresh JavaScript module. It runs each selected VM invocation with fuel
65,536, then invokes the generated exports through a fixed Node driver.
Both tools are copied from regular bounded files and their separately
provided lowercase SHA-256 pins are verified before either tool executes.
The subprocesses have no shell or inherited environment, per-child 10s
and overall 90s deadlines, bounded output and best-effort POSIX
process-group kill. The original source/vector/package files are not
written. Reports are JSON on stdout (no output path).

Exit 0 MATCHED_TESTS, 1 FAILED (actual mismatches, indexed by input row)
or 2 UNSUPPORTED (invalid input, backend/tool failure, unsupported VM
outcome or limits). Returned signed i64 and Bool and the three arithmetic
trap categories compare exactly; all selected row observations and divergence
details are in the report. No arbitrary foreign module may be
supplied. Pins identify bytes, not trust: the caller must select trusted
compiler/Node plus their host runtime dependencies. This is not a
sandbox, a Windows port, native machine proof, universal equivalence,
or proof of absence of bugs. Deliberate direct descendants escaping a
process group are outside the trusted-tool threat model.
