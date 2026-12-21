# ADR 0058: transitive external-effect checking in DUR Next

The native frontend accepts `pure` before the return type of an ordinary
function. In a scoped module, the optional visibility modifier and `pure`
can appear in either order (see [ADR 0020](0020-scoped-function-modules.md));
`pure pub` and `pub pure` impose the same effect contract. This is an opt-in
contract checked even for functions not reachable from main. A caller need
not annotate every helper: the checker follows resolved calls, including
generic functions and concrete static trait methods. A declaration without
`pure` keeps its previous interface and may call host functions.

A pure call graph must not invoke console output, inspect or modify storage, use TCP, or
cross an exclusive-reference parameter boundary. The last rule deliberately
rejects even read-only use of an exclusive parameter; a shared reference
is the interface for reads. The byte-replacement intrinsic also counts as
an exclusive write. Local computation and mutation wholly inside a function
are allowed. The pass uses the type checker's call graph, including both
branches of conditionals and short-circuit operands; recursion alone is
not an effect. Each intrinsic is explicitly classified in the same table as
its signature. New intrinsic declarations require an explicit classification.

The annotation is checked on the same loaded program before native emission.
It grants no host rights. In particular it promises neither successful
termination nor absence of traps, allocation, runtime metering or the CLI's
own printing of main's result or diagnostic output from a trap. It does not change host capability issuance,
the deterministic-profile allowlist, VM consensus or the policy for hostile
native binaries. This is not a full effect-polymorphic type system, an OS
sandbox, or certification of the stable release.
