# Native checked integer microbenchmark, Phase36 reconstructed candidate

Source kernel `p=a*b; q=p+c; return q/3` uses checked signed i64 operations.
The native C++ implementation explicitly checks multiplication and addition
overflow; Rust uses checked_mul and checked_add. All three expose the same
status+output ABI and use exactly the same separate C caller at -O2 without
LTO. On trap, output remains unchanged (caller canary). The independent
Python integer oracle computes every expected result, checked intermediate
fault, returned/trapped count and checksum. The caller deliberately mixes
full-range, small, and single-operand cases. No timing is accepted before
checksum, return count and trap count match.

Actual shared Linux x86-64 run: 1,000,000 calls × 5 measured samples (one
warm-up each), 687,062 returned, 312,938 trapped, checksum
2269440522218458443 for every implementation. Exact compiler
c018f65a206b3e88e906ed7c5441bd55049fa87f2b1b7ce549d2cf0dada2fa4f,
Debian LLVM 19.1.7, C++14.2.0, Rust1.100.1.

| Implementation | Median compile wall ms | Median whole caller ns/call | Object bytes | Executable bytes |
|---|---:|---:|---:|---:|
| C++ checked | 47.050 | 7.400 | 1128 | 16208 |
| DUR typed LLVM | 76.547 | 9.041 | 1072 | 16248 |
| Rust checked | 98.894 | 16.075 | 1016 | 16280 |

These are measurements of one small kernel with native calling, RNG,
branches and checked ABI, on a shared host with timing variability. They
are not general language rankings or M5 measurements. Compile wall time
includes DUR emit/LLVM verify/llc versus respective other compiler process,
and links are measured separately. Peak direct-child RSS, individual
samples, exact tool versions and hashes are in the adjacent JSON.
Reproduce with:

    python3 tools/genesis/bench/checked_compare.py --dur target/debug/dur-genesis \
      --llvm-bin /path/to/llvm19/bin --iterations 1000000 --repeats 5
