# Experimental DUR std.math integer utilities

The pure module `examples/genesis/integer_math/integer_math.dur` implements
`checked_abs(a)`, `gcd(a,b)` and `lcm(a,b)` returning `Result<int,int>`.
All inputs are signed i64. Exact nonnegative mathematical results outside
i64 return error 30, not wrapping or saturating.

- Absolute value rejects MIN.
- GCD returns the nonnegative greatest common divisor, including gcd(0,0)=0.
  Euclid's algorithm operates on negative magnitudes, permitting MIN without
  negating it. Truncating signed remainder has magnitude less than the
  divisor; the zero divisor stops the loop and a divisor of -1 returns 1
  without executing MIN % -1. Only the final magnitude is converted to
  nonnegative, so gcd(MIN,MIN) rejects, while gcd(MIN,-1)=1.
- LCM is nonnegative, and if either argument is zero the result is 0, even
  with MIN. Otherwise positive magnitudes must fit, the positive GCD divides
  one magnitude exactly, and the bound `reduced <= MAX / y` is checked
  before multiplication. No overflowing intermediate is evaluated.

The module is written in DUR Next with no I/O, allocation, or host calls.
This is a reusable integer subset, not a complete math standard library
or a formal proof/certification claim.

The separate local demo reads a fixed `integer.dim` file with explicit
storage read capability, no writes. Fixture format DIM1 magic, op byte
1 abs / 2 gcd / 3 lcm, then two signed little-endian i64 values (21 bytes).
Abs requires second value zero. Invalid framing/op returns error 31.
Output is `OK value` or `ERR code`, then native main's 0; missing
capability/file returns main -1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/integer_math_oracle.py path/to/dur-next
```

The Python arbitrary-precision math oracle checks the compiled native
program against math.gcd/lcm and abs, signed extrema, cross-product
combinations, positive/negative consecutive Fibonacci values, bounded
random and full-width random pairs, overflow and malformed frames,
a separate native pure client and absent capability/file. Fixture bytes
are checked unchanged after every execution.
