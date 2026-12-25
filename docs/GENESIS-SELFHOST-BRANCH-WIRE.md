# CIB3: bounded terminal branch bytecode
The DUR-written encoder and decoder carry Phase47's typed immutable bindings and
one terminal if/else. These files are a self-hosting frontend experiment, not a
self-hosted full compiler. CIB1 and CIB2 remain separate. The header is four
ASCII bytes CIB3 and a one-byte instruction count (2..76). Opcodes 1..15 and
their operands retain CIB2 layouts. IF_BOOL=16, ELSE=17, END_IF=18 have no
wire operands. A completed branch must be immediately followed by RETURN.
Both alternatives must have the same type; only the selected alternative is
evaluated, including its checked arithmetic traps. Invalid wire, stale magic,
truncation and trailing bytes are rejected. The decoder validates the whole
typed instruction stream before invoking the inspector; no untrusted wire
executes native code. Files have fixed logical names source.dur and program.cib3.
