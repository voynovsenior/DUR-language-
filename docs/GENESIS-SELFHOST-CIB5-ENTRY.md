# CIB5: typed pure entry invocation
Separate bounded source/codec/interpreter for `pure int main(int a,bool b) { ... }`
or Boolean return. Up to four immutable scalar parameters, eight total slots
(parameters plus bindings), same CIB4 expression and terminal branch semantics.
No recursion or calls to other functions. The compiler emits parameter slots and
a declared return type; the decoder validates both before execution. CIB5 retains
CIB4 op layouts except RETURN=15 now has a one-byte result type and new opcodes
21/22 bind i64/Bool invocation slots with one-byte consecutive index. At most
80 instructions. The separate canonical invocation wire CIA5 has four-byte magic,
one-byte count, then type-tagged argument values (1 + eight little-endian bytes
for i64; 2 + one byte 0 or 1 for Bool). Full signed i64 range is accepted from
invocation values; source decimal literal bounds are unchanged. Strict framing,
arity, type and Boolean checks precede any execution. The caller's program and
argument files are read-only and scoped. CIB1–4 remain unchanged.
