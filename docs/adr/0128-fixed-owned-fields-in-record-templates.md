# ADR 0128: partial moves of fixed owners in concrete record templates

In ordinary native DUR, a record template may declare a direct field of
the concrete type `own Bytes`. Its type parameters still range over the
scalar arguments in ADR 0047. Each specialization therefore has the same
owning field at the same named path. Every such record is affine.

A field move requires a definitely initialized path and conflicts with a
live overlapping loan. Disjoint fields remain accessible. A mutable
local may restore the exact field after evaluation of the right-hand
side. A whole transfer after a branch requires every field initialized
on every continuing edge. The existing prefix checks also apply when
the specialization is nested in another record. These are the ordinary
record rules of ADR 0092 applied after nominal materialization.

The additional template field form is exactly `own Bytes`. Wrapped
owners in template field declarations, ownership-valued type arguments
and owning generic enum payload declarations stay outside this extension.
Whole-record loans and sourced returns still require the eligible layouts
in ADRs 0112 and 0122.
