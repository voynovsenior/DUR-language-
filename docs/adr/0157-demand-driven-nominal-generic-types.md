# ADR 0157 — Demand-driven bounded nominal generic instances

Status: 2.1.5 development; not a stable conformance claim.

Continue validating all generic nominal templates, even unused ones.
After linking and associated projection normalization, collect explicit
applications from signatures, ordinary types, record literals, variants,
match arms and bodies including inherited defaults. Instantiate only the
referenced valid concrete shapes. Nominal identity includes the resolved
type name and exact argument sequence. Runtime calls do not instantiate
anything. The compiler does not generate every element of the Cartesian
product of possible scalar arguments.

The reference collector covers records, enums and concrete signatures.
It is not a general higher-kinded or nested-template mechanism.
The concrete scalar arguments now include `uint64` and `char` along
with `int`, `bool` and `float64`. Retain two arguments and the stable
alias spelling of the existing nominal symbols. Preserve the previous
combined worst-case instance count of 576; enforce it before cloning
instances. Deterministic native and VM profile support remains unchanged.
