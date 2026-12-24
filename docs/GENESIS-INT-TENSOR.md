# Experimental DUR AI CPU tensor primitives written in DUR

`examples/genesis/tensor/tensor.dur` is a real DUR Next source module implementing
pure checked signed-i64 vector dot, sum reduction, and rank-two row-major
matrix multiplication. This is a bounded CPU integer kernel, **not** a neural
network training stack, SIMD/GPU backend, floating-point implementation, ONNX
runtime, automatic differentiation, or completed standard library.

Public API:
- `checked_add(a,b)`, `checked_multiply(a,b)`: Result<int,int>, using explicit
  signed range checks before operations. Handles MIN, MAX, zero, sign
  combinations and MIN × -1 without attempting an overflowing operation.
- `reduce_sum(IntVec data)`, `dot(IntVec left, IntVec right)`: 1..64 values
  (equal length for dot); left fold starts at zero.
- `matmul(IntVec left,int rows,int inner,IntVec right,int cols)`: each dimension
  1..8, exactly rows*inner and inner*cols input values; output rows*cols immutable
  vector in row-major order. At most 512 multiply-adds. Shape checked before
  indexing; each intermediate multiply/add checked, not just final value.
  Overflow rejects entire computation, no partial result exposure. Error
  10 = invalid shape, 11 = overflow. Empty tensors unsupported. Even if
  cancellation would fit the final result, intermediate overflow rejects.
  Pure API uses existing native runtime IntVec bounded handles; single small
  invocation, not an unbounded allocation/reclamation promise.

`main.dur` is a separate fixed-key local read-capability adapter; it reads
`tensor.dta` from the operator-selected local storage root, verifies exact
framing before slicing, and prints result. No input execution, network,
arbitrary paths, or input writes. Native stdout is OK count then one signed
decimal integer per line, or ERR code; the last 0 is the main result and
not a tensor value. Missing read authority/file returns main -1/-2.

## DTA1 canonical binary fixture

Magic bytes DTA1, op byte 1 dot /2 sum /3 matmul, three unsigned byte dimensions
r,k,c. Dot/sum use r count 1..64, k=c=0. Dot has r left followed by r right
values; sum r values. Matmul uses r,k,c each 1..8; values are row-major left
r*k then right k*c. Each value signed little-endian i64. Exact total length
8+8*value count, no trailing bytes, max 1032. This adapter wire is experimental,
not a public model or tensor serialization standard.

## Actual independent native acceptance

```sh
python3 tools/genesis/qa/tensor_oracle.py path/to/dur-next
```

The script compiles actual DUR module/adapter and separate pure API test using
the current Rust-bootstrap compiler and pinned host dependencies. It runs
dynamic fixture inputs and compares actual native output with independent
Python arbitrary-precision arithmetic, checking every intermediate for signed
i64 overflow. It reports exact source/compiler/native hashes, valid and
negative cases, and missing authority/file checks. The pure API check includes
mismatched vectors/matrices, empty reduction, overflow and result 42.
The historical/Genesis compiler code is unchanged by these source examples.

For the extended acceptance run, add `--boundary-sweep` to the oracle command.
It adds every legal R/K/C shape (512) and signed multiplication cases just
inside and outside the i64 product boundary. Python optimized mode is rejected
because it disables oracle assertions. These checks cover only this CPU subset.
