# CIB20 (CIG4): mixed conditional and direct tail graphs

The CIG3 conditional CIW2 wrapper and direct CIW1 wrapper may now coexist
in the same graph. A conditional wrapper may choose a direct leaf or a
straight wrapper, and a straight wrapper may forward to a conditional
wrapper. At most two wrappers exist (at most one CIW2). Every path must
reach a CIB5 leaf in at most two wrapper hops, including both arms of
a dormant conditional wrapper.

    pure int dec(int a){return a-1;}
    pure int pass(int a){return dec(a);}
    pure int pick(bool b,int a){
        if(b){return pass(a);}else{return dec(a);}
    }
    pure int main(bool b,int a){return pick(b,a);}

The independent wire validator first checks every CIW1/CIW2 shape,
Bool selector and argument map before using any edge. A second pass
checks every direct edge's arity, scalar types and result kind, and
requires both outgoing paths of a second-level wrapper to terminate
at decoded leaves. Self-edges and cycles cannot be admitted.
Every wrapper hop costs one fuel unit and independently remaps its
logical argument frame. Only the chosen conditional branch dispatches.
Exhaustion identifies stage, wrapper kind and zero-based second-hop
index (first-hop diagnostics unchanged); leaf traps retain precise
instruction PC and aggregate fuel. Both wrapper record layouts remain
unchanged; CIG4/CJA4/CJF4 envelopes preserve CIG3 bodies for old programs.
Leaf and resource semantics remain the checked CIB5 subset, 96 source
tokens, at most three helpers/four main stages/320 fuel. No arbitrary
branch expressions, deeper graphs, recursion or full selfhosting claim.
Read-only input source.dur, program.cig4, args.cja4, fuel.cjf4.
Native ordinary reference pick(true,20)=19. Independent bounded tests
are not general formal proofs.
