# Genesis IR6 native comparative microbenchmark

Measured on the shared Linux x86-64 cloud host, not the user's MacBook M5. This is a **single pure bitwise function** over three signed i64 parameters, compiled separately from the identical C caller. It compares release Genesis (LLVM object emission, IR verification, llc -O2) with GCC C++17 -O2, Rust 1.100.1 -C opt-level=2, and Zig 0.15.2 ReleaseFast. All functions use the same return-status/output-pointer ABI, all links use the same C compiler, no LTO. No language-wide speed claim. Host contention and toolchain differences affect timings.

Five measured repetitions of five million calls per language; one unmeasured warmup each. All runs reproduced the independent fixed input-stream checksum `13761246923647951776`. Five compile/link repetitions. Zig archive SHA256 verified against its official version index (`02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239`). The exact release Genesis executable SHA-256 is `fc9ab8452d6ffb72da8e3841f884f61ac7e2bee67cd5ae81c26d917d3ead5c28`; native Linux, not a released installer. The object and executable sizes include toolchain-specific metadata. Timed runtime includes input generation/checksum and external ABI call overhead. Direct-child/descendant `wait4` high-water RSS is a platform metric, not combined pipeline peak; the small runtime RSS values reached the same measurement granularity and cannot establish a memory-efficiency ranking.

| Toolchain | Median compile ms | Median ns/call (whole caller loop) | Object bytes | Peak compilation RSS bytes |
|---|---:|---:|---:|---:|
| DUR Genesis LLVM 19.1.7 | 86.588 | 5.388 | 1,016 | 36,278,272 |
| C++ GCC 14.2.0 | 29.486 | 6.712 | 1,104 | 15,204,352 |
| Rust 1.100.1 | 26.383 | 6.467 | 984 | 83,075,072 |
| Zig 0.15.2 | 86.452 | 6.120 | 23,416 | 95,428,608 |

Do not treat these noisy overlapping samples as evidence that DUR is faster than Rust/C++/Zig overall. The measurements establish that a real native ABI-compatible object was produced and executes the same computation. [Raw observations](GENESIS-IR6-BITWISE-LINUX-X64.json).

```sh
cargo build --locked --release --bin dur-genesis
python3 tools/genesis/bench/bitwise_compare.py --dur target/release/dur-genesis \
    --llvm-bin /path/to/llvm-19/bin --zig /path/to/zig --iterations 5000000 --repeats 5
```
