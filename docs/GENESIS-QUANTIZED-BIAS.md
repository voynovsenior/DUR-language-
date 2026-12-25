# Experimental quantized CPU matvec with bias, ReLU and int8 output

This module layers on the unchanged Phase52 integer matvec; it accepts one exact signed i64 bias (raw accumulator units) per output row. R=1..16 and C=1..64, exact int8 input dimensions. Per row: dot (exact bounded i64), checked `dot+bias`, checked multiplication by nonnegative i64 numerator, division by positive i64 denominator (round toward zero). Any overflow error11, even if a hypothetical wider intermediate, zero multiplier, or final clamp would fit. No partial output. Error100 shape, 101 scale, 102 framing. `biased_i64` returns signed i64 vector with explicitly selected optional ReLU (`max(0,value)`). `biased_int8` is a separate explicit entry point: after checked arithmetic and optional ReLU, clamp to [-128,127] and encode canonical two's-complement byte. This saturation never conceals intermediate overflow. No implicit scale, float rounding, zero-point, SIMD/GPU, inference or training claim.

Read-only DQB1 native demo: magic ASCII DQB1; mode byte 1 identity/i64, 2 ReLU/i64, 3 signed int8 clamp, 4 ReLU plus signed int8 clamp; row and column bytes; numerator and denominator signed LE i64; exact row-major signed int8 weight bytes then activation bytes then R signed LE i64 biases. Length 23+R×C+C+8R. Output `I64 R` and each signed decimal row, or `I8 ` and exact lowercase hex R bytes, or ERR code; missing capability/file -1/-2. Native code never writes the fixture. Separate pure client checks bias length and int8 boundary bytes. Independent Python bigint oracle tests shapes, negative values, rounding, saturation, i64 extremes, bias/product overflow and explicit authority.

```sh
python3 tools/genesis/qa/quantized_bias_oracle.py path/to/dur-next
```
