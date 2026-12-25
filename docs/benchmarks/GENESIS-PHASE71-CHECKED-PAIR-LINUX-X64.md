# DUR Genesis Phase71: checked native microbenchmarks (Linux x86_64)

**Scope:** two small signed-i64 kernels from the exact Phase71 binary,
SHA-256 `4e79025405c635febf5d865421dd926260c032af91b5cc106c53ddf1ce58b8a5`.
This is not a language-wide ranking, a formal proof, or a MacBook M5 measurement.
The measured platform is a shared Linux x86_64 virtual host (AMD EPYC 9V74),
process affinity CPU 0.

The four implementations expose the same `int32_t dur8_kernel(int64_t,
int64_t, int64_t, int64_t*)` ABI: return 0 and store the result, or return 1
without changing the output on checked overflow or invalid division.
Each compiled object includes a separate trivial `dur8_main` symbol.
All programs use the same separately compiled C driver and deterministic
input sequence. The independent Python integer oracle validates every
run's exact checksum and status counts, plus 1,588 untimed, individual
edge/seeded cases per language and kernel. The timed loop also checks that
the output sentinel is untouched on every trap. No LTO.

| Kernel | Returned / trapped per 2M calls | Checksum |
|---|---:|---:|
| Checked multiply, add, divide by 3 | 1,374,775 / 625,225 | 15608416874365345262 |
| Conditional checked division or subtraction | 1,093,559 / 906,441 | 5559692779415364502 |

Seven measured repeats, two million calls each, plus one warm-up per
language and kernel; compiler order and run order rotate. Compilation
timings measure the native wall time of each compiler pipeline, with linking
measured separately. Runtime includes the same C input-generation loop,
call, status, sentinel and checksum overhead for each implementation.

| Kernel / implementation | Median ns/call | Compile median ms | Link median ms | Object bytes | Executable bytes |
|---|---:|---:|---:|---:|---:|
| Mul-add-div3: C11 | 7.729 | 23.528 | 19.218 | 1216 | 16352 |
| Mul-add-div3: DUR IR8 LLVM | 8.253 | 62.786 | 17.323 | 624 | 16352 |
| Mul-add-div3: Rust | 8.474 | 22.582 | 18.502 | 1192 | 16416 |
| Mul-add-div3: Zig | 9.029 | 68.367 | 23.200 | 24360 | 27368 |
| Lazy div/sub: C11 | 9.657 | 28.276 | 19.845 | 1248 | 16352 |
| Lazy div/sub: DUR IR8 LLVM | 9.043 | 69.121 | 19.008 | 656 | 16352 |
| Lazy div/sub: Rust | 9.178 | 25.126 | 20.528 | 1240 | 16416 |
| Lazy div/sub: Zig | 9.200 | 73.588 | 22.157 | 24040 | 27240 |

Compiler versions: GCC 14.2.0, LLVM 19.1.7, rustc 1.100.1, Zig 0.14.1.
DUR frontend + LLVM opt default<O2>,verify + llc O2, C -O2,
Rust opt-level=2, Zig ReleaseFast with explicitly checked operations and
baseline CPU target; no architecture-specific host ISA flags. Zig has a
fresh per-invocation local cache and a private shared global cache.
Object/executable size is the observed raw output without stripping; section,
metadata and toolchain overhead differ. No size claim about whole projects.

Actual `wait4` ru_maxrss was recorded in the JSON report; it measures the
host-reported peak of each command, not the combined pipeline or whole
system. Execution samples reported 524,288 bytes for all four in this run.
Compilation peak per-command RSS was 36,270,080 / 36,560,896 bytes for
DUR, 14,811,136 / 15,073,280 bytes C, 98,037,760 / 99,856,384 bytes
Rust, 94,326,784 / 94,814,208 bytes Zig, respectively per kernel. Shared
host scheduling and cache effects limit ranking interpretation.

## Reproduce

From repository root, with the exact compiler, LLVM toolchain and external
native compilers available, select an allowed CPU from
`os.sched_getaffinity(0)`. Example using CPU 0:

```sh
python3 tools/genesis/bench/checked_pair_compare.py \
  --dur /path/to/phase71/dur-genesis \
  --compiler-sha256 4e79025405c635febf5d865421dd926260c032af91b5cc106c53ddf1ce58b8a5 \
  --llvm-bin /path/to/llvm-19/bin \
  --rustc /path/to/rustc --zig /path/to/zig \
  --iterations 2000000 --repeats 7 --affinity-cpu 0 \
  --report /tmp/phase71-checked-pair-linux-x64.json
```

The report contains observed individual wall times and RSS, raw runtime
samples, exact tool executable hashes and kernel source hashes. A new
benchmark run produces new timings, not guaranteed reproduction of these
medians; the checksum and status/value/no-write checks must agree.
