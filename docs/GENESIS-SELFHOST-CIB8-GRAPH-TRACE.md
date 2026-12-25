# CIB8 metered graph history
A separate trace adapter reads existing CIB8/CIA8/CIF8 inputs. It records
actual charged instruction snapshots: global fuel count, stage, target,
callee PC/op/operand, live typed operand stack and local bindings, and graph
parameter/prior result slots. A successful stage adds one result snapshot
without charging an extra bytecode instruction; the next stage sees the same
typed graph slots. A trap is included as the last charged instruction; fuel
exhaustion creates no executed instruction or result snapshot for the blocked
instruction. Unselected branches and later stages after a trap/exhaustion are
never recorded or executed. The stored events are rendered forward and in
exact reverse order without re-execution. Terminal text is unchanged from
the metered adapter. At most 240 charged events plus three stage-result
snapshots, bounded stack/locals/graph slots. Malformed input is rejected before
history creation. This is a deterministic static history report, not a
general reverse debugger or a native process rewind. Plain CIB8/CIF8 remain
unchanged.
