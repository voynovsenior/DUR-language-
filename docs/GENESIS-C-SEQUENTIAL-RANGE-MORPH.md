# C11 sequential literal ranges and conditional writes (experimental)

The typed source-only importer now admits multiple canonical int64_t
root loops and assignment-only scalar joins under the Phase48 Core.
Induction names retain their C block scope. The same induction name can
be reused by a later loop or a later ordinary declaration, provided
there is no root shadowing or out-of-scope use.

```c
#include <stdint.h>
#include <stdbool.h>
int64_t sample(void) {
    int64_t x=INT64_C(0);
    for(int64_t i=INT64_C(1);i<INT64_C(3);i++){x+=i;}
    if(true){x+=INT64_C(2);}else{x+=INT64_C(2);}
    for(int64_t i=INT64_C(2);i<INT64_C(6);i++){x+=i;}
    x*=INT64_C(2);
    x+=INT64_C(4);
    return x;
}
```

All prior C signed overflow, shift, division, promotion, header, binding,
effect and root mutation restrictions are maintained. Exact signed-i64
arithmetic witnesses are updated at every selected iteration; a join
retains only identical witnesses, and a dead range cannot export facts.
The canonical postincrement cannot overflow because every actual
iteration starts below its representable signed end. Unsupported
nested control, induction mutation, scope escape, dynamic bounds,
unproven signed arithmetic and C undefined behavior remain refused.
The actual typed Core enforces total range, iteration, body, join,
capture, instruction and logical-slot limits.

The differential harness compiles real conforming C11 wrapper entrypoints
at -O0/-O2 under undefined-behavior sanitizer, checks original DUR,
typed IR, recovered source and representative C/Rust/Go/Python native
reexports against independent signed integer expectations. The earlier
source/IR bytes are compared against a pinned reference. Finite tests
are not general C semantics or full compiler proofs.
