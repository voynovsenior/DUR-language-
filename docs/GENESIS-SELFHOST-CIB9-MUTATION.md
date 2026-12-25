# CIB9: typed mutable local compilation fragment

A bounded DUR-written native compiler and independently validated VM for a
pure scalar entry function. This extends the CIB5 source subset but uses a
distinct canonical CIB9/CIA9 wire and leaves CIB1–8 unchanged.
Example:

    pure int main(int a, int b, bool choose) {
        mut int x = a;
        x = x / b;
        x = x + 1;
        if (choose) { return x; } else { return x % 3; }
    }

The existing DUR ASCII scanner is reused. The DUR-written parser compiles
explicit mut int/mut bool declarations and root name = expression;
assignments. Parameters and immutable declarations cannot be assigned;
shadowing, self/forward initializer use, and implicit conversions are
rejected. All locals are initialized, at most eight slots including at most
four typed parameters. Source 512 bytes, 96 scanner tokens, 64 expression
tokens, operator stack depth 12, 80 instruction cap. Terminal conditional
arms contain only one return expression, no branch-local mutation, loops,
calls or reference ABI. The RHS runs before the store; first checked trap
terminates execution before subsequent statements. Only selected return
arm executes.

CIB9 wire retains CIB5 opcode encodings and adds:
- 23/24: mutable I64/Bool binding, one-byte consecutive slot.
- 25: store, one-byte existing writable slot, exact scalar type required.
- 26/27: signed I64 divide/remainder, no operands in wire, same precedence
  as multiply and left associative. Division truncates toward zero;
  remainder is x - trunc(x/y)*y. Zero divisor traps division_by_zero;
  MIN / -1 and MIN % -1 both trap overflow. No host arithmetic is executed
  before these guards.

The independent wire decoder validates every opcode, slot mutability, stack
and type, including unselected branch code, before invocation.
CIA9 uses the CIB5 typed argument layout with distinct magic (full signed
i64 available through invocation). The read-only scoped adapters require
source.dur or program.cib9 + args.cia9 in the granted storage root; emitted wire
is a hex report, not an unrequested write. No full bootstrap or compiler
self-hosting is claimed. Independent Python Pratt parser and bigint oracle
checks exact bytes, all boundary results, selected return traps, malformed
wire/arguments and refusal paths. Previous CIB5 exact supported bytes are
compared with only the distinct magic changed.
