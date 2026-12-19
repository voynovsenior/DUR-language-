# ADR 0140: explicit drop of an affine native value

Statement `drop(expression);` consumes one admitted affine value at
that program point. An existing binding or field needs the ordinary
explicit move expression; temporaries can be dropped directly. The
borrow checker uses its existing moved and overlap states, including
partial field restoration and an immutable historical Bytes snapshot.
Copy values and references do not use this statement.

Native Rust lowering consumes the checked value with core::mem::drop.
Moving an owning wrapper does not free arena bytes, and later scope
exit cannot destroy the already moved value a second time. This
does not add user-defined destructors, release an immutable arena
snapshot, or change trap/unwinding behavior. The observation test
instruments a separate exported build to count wrapper construction
and destruction over explicit drops, break, and normal return.
