# ADR 0099: bounded nested scalar-only Copy records in native IR

Ordinary native IR extends the flat layout of ADR 0094 to acyclic
nesting of scalar-only Copy records. A layout field carries its complete
type, either int, bool, float64 or a nominal child record ID. Both depth
(8 record levels) and transitive scalar storage (256 leaves per record)
are checked as the bottom-up layouts are built, in addition to the 1–32
direct field bound. Forward-only definitions are not required: the layout
builder follows field dependencies with bounded recursion and emits
children before parents. No import or declaration order changes symbol
identity. A field projection returns the exact declared child type; it
does not flatten the nominal boundary.

Construction still evaluates every named initializer in its written
order, at each nesting level, and the verifier checks its complete
field permutation and all types. Record arguments and results can
still cross the existing checked AST/verified IR emitter boundary. Projected writes and fixed scalar array fields are covered by ADRs 0104
and 0109. The original slice does not add structural equality, wrappers,
references or affine owners. Unsupported layouts
and over-budget functions keep the checked AST.

The existing 512-cell renderer admission cap now counts transitive
scalar leaves for all nested record locals, incoming block operands,
literals, local reads and call results. It also counts each live graph
projection that materializes a child record. The verifier records that
projection width exactly on its first visit to the block; later visits
must have the same input stack types and do not charge the copy twice.
This is a structural bound on explicit rendered values, not a byte,
RSS, stack-frame size or execution-time promise. Runtime ticks, explicit
deterministic admission, C ABI, freestanding, VM and wire formats are
unchanged. This does not close stable IR or resource gates.
