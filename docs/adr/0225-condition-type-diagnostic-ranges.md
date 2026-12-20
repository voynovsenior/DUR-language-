# ADR 0225: original condition ranges on type errors

The ordinary checker highlights the actual written condition of an
`if`, `else if` or `while` when its type is not `bool`. The two
parentheses delimiting the condition and adjacent trivia do not form
part of the range; parentheses belonging to the expression itself do.
A Boolean `match` lowered to a branch carries the original scrutinee
range. The compiler does not invent a range for a synthesized range
loop guard.

An error inside the expression retains its more specific range. All
messages, codes, successful programs and evaluation order are
unchanged. Byte ranges are relative to the UTF-8 snapshot of the
containing file, including imported editor buffers.
