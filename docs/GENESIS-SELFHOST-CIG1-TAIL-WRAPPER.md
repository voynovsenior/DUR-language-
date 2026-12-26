# CIB17 (CIG1): one typed tail-forward helper

A single pure named helper may directly return one call to a scalar leaf
helper, with zero to four of its own parameters forwarded in any order
or repeated. Main may call the wrapper directly or as a previously
supported nested call/binding. The wrapper source is independently parsed
into a new CIW1 record if it is not a valid CIB5 leaf.

    pure int sub(int a,int b){return a-b;}
    pure int flip(int a,int b){return sub(b,a);}
    pure int main(int a,int b){return flip(a,b);}

The CIW1 record contains u8 argument count, argument type bytes, return
kind, target helper index, target arity and argument-slot map. Every
wrapper and every leaf is checked before execution, even when not used.
At most one wrapper may exist, its target must decode directly as a
CIB5 leaf, and signatures must match both incoming and outgoing edges.
This excludes recursive cycles and multi-hop wrappers. Leaf semantics
remain the old checked scalar subset.

The wrapper has a logical argument frame consisting of the incoming
argument slots. Its tail dispatch costs one fuel unit; it builds an
independent leaf argument frame by the checked map, then the existing
CIB5 meter executes the leaf. At an exhausted budget before the wrapper
dispatch, the report identifies the main call stage and wrapper point.
Leaf errors and fuel exhaustion retain the precise helper PC and total
used fuel; the wrapper cost is included. This is a bounded tail-forward
operation, not a general call stack or unrestricted helper composition.

Distinct CIG1/CJA1/CJF1 wire magic retains old CIG0 body layout if no
wrapper exists; CIW1 is only the new helper-kind payload. Old adapters
and wires remain unchanged. Source limits (96 tokens, 1–3 helpers,
four main stages), budget max 320, read-only explicit storage root and
prior argument-slot binding semantics remain. No general compiler
bootstrap claim. Independent native qualification is required before
publication.
