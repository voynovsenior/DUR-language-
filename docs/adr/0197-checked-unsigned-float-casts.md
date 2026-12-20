# ADR 0197: checked unsigned64 and floating point conversions

The ordinary language allows explicit checked casts between uint64 and
either binary32 or binary64. A float converted to uint64 discards its
fraction toward zero, then requires the result to be in the half-open
range [0, 2^64). That admits negative zero and negative fractional inputs
whose truncated integer is zero. Negative integers, nonfinite values
and 2^64 or greater produce OutOfRange. A uint64 converted to float
must survive the requested binary format exactly; rounding to another
integer, including rounding up to 2^64, produces OutOfRange.

The frontend and verified IR share admission. Checked AST and IR Rust
renderers share the implementation, whose reverse check uses wider
unsigned128 to avoid a saturated uint64 misclassifying uint64::MAX.
No implicit conversion, floating scope in deterministic mode, or new
operation in a foreign ABI is admitted.
