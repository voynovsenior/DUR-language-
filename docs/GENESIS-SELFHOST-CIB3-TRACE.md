# CIB3 bounded trace / reverse replay
The separate scoped trace adapter reads the same CIB3 wire and executes the same
verified VM loop. It records a snapshot before every actual executed opcode:
zero-based event, PC, opcode, operand, live typed operand stack and typed local
bindings (type 1 = i64, type 2 = Bool; Bool values 0 or 1). The VM emits the same
terminal result/trap and renders the recorded events in both forward and reverse
order. Branch jumps omit unselected instructions entirely. It does not rerun
or invert arithmetic to replay, does not restore arbitrary native processes,
and exposes a bounded sequential text history rather than an interactive UI.
No more than 76 events, 32 operand values and 8 immutable locals per snapshot.
Malformed wire is rejected by the existing verifier before any event.
The original plain execution adapter and CIB2/CIB3 wire layouts are unchanged.
