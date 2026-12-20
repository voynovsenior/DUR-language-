# ADR 0171: structural tuple positions in ordinary generics

Ordinary generic functions infer type parameters recursively from exact
tuples as from Option and Result, and substitute the result structurally
while retaining caller-owned type variables. Repeating a parameter
requires exact type equality. Nominal record fields and enum payloads can
use tuple shapes with admitted scalar parameters. Validation checks bounds
even for unused templates. Generic arguments do not introduce affine
ownership, references, or recursively nested nominal types through tuples.
