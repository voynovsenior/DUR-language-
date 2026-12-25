# Typed Genesis IR8: explicit pure scalar static trait dispatch
This narrow real subset accepts one trait declaring one pure static value
method (without default), one or two direct implementations for i64/Bool,
and explicitly receiver-qualified calls. Signature uses direct scalar or
Self value types, with Self first. Every implementation must be selected by
an explicit call somewhere in the admitted program; dead branches are checked.
Original ordinary trait/type/purity/ownership validation runs before any
renaming. Concrete implementation symbols become collision-checked ordinary
IR8 names `__genesis_trait_Trait_i64_method` and
`__genesis_trait_Trait_bool_method`; the unchanged deterministic checker
then validates all resulting operations and emits the same existing IR8
wire. No dynamic dispatch, defaults, inheritance, associated items, borrowed
receivers, inferred receiver syntax, generic/aggregate combinations or
general trait implementation are claimed. Existing empty marker generic
bounds are separate and unchanged.
