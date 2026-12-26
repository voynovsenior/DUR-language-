# CIB18 (CIG2): bounded acyclic tail-wrapper chains

Up to two CIW1 pure tail-forward wrapper helpers may exist. A wrapper
may call a leaf or another wrapper, provided its path reaches a CIB5
leaf within at most two wrapper hops. Two independent wrappers sharing
a leaf are also admitted. Both incoming and outgoing signatures and
each parameter-slot map are checked against the declared types and arity.

    pure int sub(int a,int b){return a-b;}
    pure int flip(int a,int b){return sub(b,a);}
    pure int pass(int a,int b){return flip(a,b);}
    pure int main(int a,int b){return pass(a,b);}

The independent wire validator first checks every helper's complete
record and each map, including unused helpers. A second pass checks all
wrapper edges and requires paths to terminate in a decoded leaf.
Self-edges, two-node cycles and excessive depth are rejected. The
previous CIW1 layout is unchanged. No general unrestricted graph,
arbitrary recursion, FFI or full compiler bootstrap claim.

Every logical wrapper argument frame remaps its slots into the next
frame; one fuel unit is charged per wrapper dispatch in call order.
Exhaustion at the first wrapper preserves the CIG1 diagnostic; the
second wrapper reports wrapper 1 (zero-based hop), with stage and total
fuel. Leaf execution uses an independent CIB5 frame and reports its
precise instruction PC and total aggregate fuel on overflow/exhaustion.

The distinct CIG2/CJA2/CJF2 wire magic preserves the CIG1 body bytes on
previously accepted programs, including CIW1 records. Existing source
limits (96 tokens, 1–3 helpers, four main stages), budget max 320, explicit
read-only storage root, and the typed main nested binding semantics are
unchanged. Independent Python oracle validates exact bodies, output,
trap and fuel behavior against actual native programs. The ordinary
same-language reference for pass(4,23) returns 19. These tests are
bounded observations, not a proof of all programs.
