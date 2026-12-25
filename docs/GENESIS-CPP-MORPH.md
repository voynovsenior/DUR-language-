# C++17 typed Morph export (experimental)

The typed IR8 profile can now be exported to editable, standard C++17:

```sh
dur-genesis typed convert program.dur --to cpp --out program.cpp
g++ -std=c++17 -O2 program.cpp -o program
./program
```

The alias --to c++ is byte-identical. No compiler extensions, compiler
overflow builtins, or signed undefined-behavior arithmetic are used.
Checked addition, subtraction, multiplication and negation guard before
operating. Division and remainder truncate toward zero; zero divisor and
MIN / -1 and MIN % -1 are trapped. Signed shifts require 0..63; left shift
checks representability before using unsigned bit operations, arithmetic
right shift and bitwise operations use explicit unsigned bit patterns
and reconstruct signed values without implementation-defined conversions.
The target statically requires exact signed/unsigned 64-bit integer types.

The generated translation unit is also usable as an includeable module
with its standalone main disabled:

```cpp
#define DUR_GENESIS_NO_MAIN
#include "program.cpp"
#include <iostream>

int main() {
    using namespace dur_genesis;
    try {
        std::cout << dur_fn_add(I64{2}, I64{3}) << '\n';
    } catch (const DurTrap& trap) {
        std::cerr << trap.category() << '\n';
    }
}
```

Public generated functions use the same deterministic dur_fn_ identifier
encoding as other typed Morph targets. They accept only deduced exact
std::int64_t (I64 alias) and bool arguments by standard scalar value
semantics. The public overload accepts only the matching tuple of decayed
argument types; incorrect types and arity are deleted, and untyped
braced lists cannot fall through to an implicit-conversion overload.
For example, calling an i64 parameter with C++ int, bool, or a class
having an implicit conversion to i64 is rejected at compile time. Use
an explicit, checked-in-range I64 value. The detail namespace contains
internal exact implementation functions, not a public typed ABI; explicit
casts and deliberate direct access to private-convention implementation
names are outside this source-call guarantee. This is not a C ABI or FFI
security sandbox.

Arithmetic traps raise DurTrap, a std::exception with kind() enum and
category() stable text: overflow, division_by_zero, invalid_shift. The
standalone entrypoint prints the decimal DUR main result or exits 1 with
the fixed stderr message "DUR: arithmetic trap". Eager operation order,
typed Bool and lazy branches are preserved through the existing validated
typed stack instructions; no VM fuel or host resource budget is promised
by generated native code.

The exporter admits only validated typed IR8. It does not import arbitrary
C++, claim source/metadata recovery for this target, or prove machine code.
The qualification executes actual g++ C++17 under UBSan at -O0/-O2,
independent signed integer oracle and VM with arithmetic limits, trap
categories, Bool, nested selected branches and deliberate mutants. It
also verifies exact earlier IR and C/Rust/Go/Python/JavaScript outputs.
