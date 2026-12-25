# Typed Genesis IR8: two explicit static scalar methods
The previous one-method trait profile now permits one or two pure static
value methods in a single trait. Each direct Bool/i64 implementation must
supply the complete exact method set, independent of declaration order.
Explicit cross-method calls lower to their own deterministic receiver/method
symbol; actual ordinary validation still rejects signature mistakes, effects,
missing/duplicate methods, cycles and unsupported declarations. Each
concrete method must be explicitly selected somewhere in the admitted
program. The existing scalar IR8 wire and old single-method symbols are
unchanged. No additional dispatch model, defaults, inheritance, associated
types, borrowed or inferred receiver, generic trait combinations or full
trait implementation is claimed.
