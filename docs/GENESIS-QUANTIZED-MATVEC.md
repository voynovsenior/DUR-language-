# Experimental CPU signed-int8 matrix-vector math

`quantized_matvec.raw` accepts row-major weight bytes for R×C (1≤R≤16, 1≤C≤64) and C activation bytes. Every byte encodes a two's-complement signed int8 (-128..127). Both arrays must have exact lengths. Output R signed i64 dot products, in row order. Every term has absolute value ≤16,384, every sum ≤1,048,576 in absolute value, so raw arithmetic cannot overflow i64. No silent saturation or float conversion. The CPU implementation uses DUR source loops, not SIMD/GPU or native tensor kernels.

`scaled` computes each raw dot × nonnegative i64 numerator ÷ positive i64 denominator, truncating toward zero. It checks signed i64 intermediate multiplication using the existing tensor helper before division; if the intermediate is out of range it refuses even if a hypothetical wider intermediate would fit after division. A zero numerator is valid, negative numerator or nonpositive denominator is error101, shape mismatch is100, intermediate overflow is11. A failure returns no partial vector. Scales are explicit rational factors; users may combine weight/activation scales externally. No int8 output clamping, arbitrary dimension, float or GPU claims; no model inference, training or speedup claim.

Read-only demo `quantized.dqm` wire DQM1 ASCII, mode byte (1 raw, 2 scaled), rows byte, cols byte, numerator and denominator signed LE i64, row-major weights bytes, activation bytes. Raw mode requires numerator=denominator=1. Malformed mode/framing error102. Output `OK R` then R decimal i64 values followed by native main's 0, or ERR code; missing capability/file -1/-2. Independent Python bigint oracle tests mixed signs, dimensions, all selected int8 edges, exact minimum/maximum int64 boundaries, scaling/truncation, invalid dimensions, malformed inputs and authority. No input file writes by native program.

```sh
python3 tools/genesis/qa/quantized_matvec_oracle.py path/to/dur-next
```
