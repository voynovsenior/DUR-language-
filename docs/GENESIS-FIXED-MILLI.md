# Experimental DUR fixed-point math module

`examples/genesis/fixed_milli/fixed_milli.dur` implements pure checked signed
fixed-point operations on integer ticks. One unit = 1000 ticks, with raw
domain -1,000,000,000 through +1,000,000,000 (±1,000,000 units).
The bounded domain is intentional, keeping every i64 intermediate exact
without float, arbitrary precision, or custom representation.

- from_integer(units) multiplies a valid whole-unit value by 1000.
- add/sub operate on raw ticks; mul returns trunc(a*b/1000); div returns
  trunc(a*1000/b), with truncation toward zero for all signs.
- Error 60 means an operand is outside its input domain; 61 means the
  computed raw result is outside the domain; 62 means division by zero.
  Input domain checks always precede the zero-divisor check.
- Products are at most 10^18, add/sub at most 2*10^9, division numerator
  at most 10^12, all safe within signed i64. Division never uses MIN/-1.
  Multiplication/division discard sub-tick fractions toward zero exactly;
  this is not round-to-nearest, and repeated operations need not preserve
  precision or associativity. A quantized zero is permitted.

This is a small reusable fixed-point subset, not a financial rounding
standard, general decimal arithmetic, or a full math library.

The sample local adapter reads only `fixed.dfm` through read capability
and never writes. DFM1 ASCII magic, one operation byte (1 conversion,
2 add, 3 sub, 4 mul, 5 div), signed LE i64 a and b, exactly 21 bytes.
Conversion requires b=0. Bad framing/op returns error 63.
Output is OK raw-ticks or ERR code then native main's 0; absent
capability/file returns main -1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/fixed_milli_oracle.py path/to/dur-next
```
Actual native results are compared against Python Fraction exact rational
arithmetic and integer truncation, including domain extrema, sign
combinations, both sides of the output bound, invalid inputs, divide-by-zero,
malformed fixtures, a separate pure client and absent capability/file.
Input bytes are checked unchanged on every run.
