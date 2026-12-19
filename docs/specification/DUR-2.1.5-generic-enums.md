# DUR 2.1.5: concrete generic enums in the native profile

This is a partial language inventory, not a frozen full release profile.
These rules specify the bounded feature in [ADR 0053](../adr/0053-concrete-generic-enums.md)
and [ADR 0014](../adr/0014-tagged-enums-and-exhaustive-match.md).
Neither the specialized internal symbol spelling nor the Rust enum layout is a
language-level ABI. Expected diagnostic strings in the executable fixtures pin
the current CLI response, not a source-level name or serialization format.

### `DUR-GENUM-TEMPLATE`

An enum template declares one or two distinct unbounded type parameters. Every
parameter must occur directly in at least one variant payload, even in an unused
template. Payload slots may instead name concrete int/int64, bool or float64
scalars. Nested payloads and references are not supported. Variant names are
unique within a template; they may repeat across different templates.

### `DUR-GENUM-BOUNDARY`

A project accepts at most 32 enum templates, each with 1–32 variants and 0–8
positional payload slots per variant. The maxima are inclusive. An invalid
template is rejected even when the program does not instantiate it.

### `DUR-GENUM-IDENTITY`

An instance is identified by its resolved defining enum declaration and ordered
tuple of explicitly supplied scalar types. int and int64 are aliases; bool
and float64 are distinct. A value cannot be assigned across different
declarations or distinct instances by structural equality. Exported templates
use the same module-qualified identity in the defining and importing modules.

### `DUR-GENUM-CONSTRUCTOR`

A constructor names its concrete instance and a declared variant. It must
supply exactly that variant's arguments with their specialized positional
types. Constructor arguments evaluate once, from left to right. The unit form takes zero arguments. A selected variant retains its
own tag and positional payload through function arguments, returns and local
Copy bindings. The constructor does not select variants by payload type.

### `DUR-GENUM-MATCH`

A match evaluates its scrutinee once, selects by tag (not arm order), and
never falls through to another arm. Every variant of the very same instance
must occur once, including unused variants. A pattern must bind exactly the
number of payload slots declared by its variant.

### `DUR-GENUM-BINDINGS`

Payloads are bound in declaration order. Binding names must be distinct
within one arm, are immutable there, and do not escape the arm's block.
Different arms may reuse the same binding names.

Run `python3 tools/release/native_draft215.py --tranche generic-enums --compiler /path/to/dur-next`.
The tracked cases exercise the source and package CLI, including native
debug and speed executions. They are not a claim about user-defined owned
payloads, lifetime-generic values, deterministic wire/ABI representation, or
release acceptance.
