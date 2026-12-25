# Experimental native Go project Trinity

Phase69 extends the exact native project differential profile to Go. The command keeps the prior receipt schema and exit codes:

```sh
dur-genesis typed project trinity my-project --to go \
  --lock-sha256 ORIGINAL_LOCK_HEX --target-dir my-project-go \
  --vectors cases.dvt --compiler /absolute/go/bin/go --compiler-sha256 GO_HEX
```

Generate the Go project with `typed project convert` and leave the export directory entirely unchanged; build/run artifacts are not permitted in that directory. The source lock and exact target are verified before compiler launch. The runner independently regenerates only Go declaration units, checked runtime and go.mod, then replaces the exact standalone entry with a bounded trusted Go vector driver. It does not execute target edits, README commands, user scripts or arbitrary dependencies. Values use explicit int64 and bool literals. VM exact arithmetic trap categories are compared to Go's existing generic exit1 arithmetic-trap contract; matching is coarse and not mathematical equivalence.

The Go executable must be an absolute same-host regular Linux ELF64 executable with SHA-256 checked before and after compilation; host SDK, compiler subprocesses, standard library and OS are trusted, not pinned in full. Go uses a cleared environment plus fixed host PATH, scratch HOME, a separate private TMPDIR below the module (Go deliberately ignores go.mod at its exact temp root), and private GOCACHE/GOMODCACHE/GOPATH; GOENV and GOWORK off, GOFLAGS empty, GOTOOLCHAIN local, GOPROXY and GOSUMDB off, CGO disabled. `go build -mod=readonly -buildvcs=false -o native-project .` operates on the regenerated dependency-free module. No dependency or toolchain downloads are needed/allowed by this generated module and configuration; this is not an OS network sandbox against an explicitly trusted malicious compiler. The Go compiler has a 90-second deadline for a cold standard-library cache; the existing C/Rust deadline remains 45 seconds. Each native vector remains 3 seconds, with existing pipe limits, process-group deadline and exact artifact checks. All scratch files/caches are deleted after the run. `MATCHED_TESTS`, `FAILED`, `UNSUPPORTED` retain meanings and `proof:false` always. No macOS/Windows native qualification, arbitrary Go projects or formal proof is claimed.

`tools/genesis/qa/acceptance69_go_project_trinity.py` uses actual pinned Go 1.27.5 and independent arithmetic oracle, explicit source mutation, exact old output bytes, malformed vectors / lock / compiler / edited-target refusals, deliberately wrong actual native ELF and non-ELF artifact controls, pin replacement refusal, and hostile inherited Go environment to test clearing. Only ordinary actual Go builds qualify positive observations.
