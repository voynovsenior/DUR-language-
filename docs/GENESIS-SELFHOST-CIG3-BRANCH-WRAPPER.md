# CIB19 (CIG3): conditional tail-forward wrapper

A pure helper may choose between two direct scalar leaf calls using an
immutable Bool parameter. Both arms return exactly one direct call
forwarding existing parameters; both are checked before execution.
The new CIW2 payload permits distinct target helpers, argument maps
and arities. Only the selected leaf is invoked.

    pure int inc(int a){return a+1;}
    pure int dec(int a){return a-1;}
    pure int pick(bool b,int a){
        if(b){return inc(a);}else{return dec(a);}
    }
    pure int main(bool b,int a){return pick(b,a);}

CIW2 uses a count, argument kinds, return kind, selector slot, followed
by two target/arity/slot-map records. Wire validation verifies the Bool
selector, both target CIB5 leaf decoders, both outgoing type signatures
and the incoming main signature before runtime. One conditional wrapper
may exist, with no CIW1 wrappers in the same graph. Existing CIW1 graphs
allowing up to two tail-forward wrappers remain supported unchanged.
The source selector is a Bool parameter only (not general expressions).
Recursion, arbitrary branch statements, multiple conditional wrappers
and mixed wrapper nesting remain unsupported.

The selected branch dispatch consumes exactly one fuel unit; exhaustion
before dispatch reports the main stage and `FUEL branch wrapper`.
The chosen leaf receives a fresh logical argument frame and reports
its exact instruction PC on overflow or fuel exhaustion. Unselected
leaf code has no execution or fuel cost. The CIG3/CJA3/CJF3 magics retain
CIG2 body bytes on prior accepted programs including CIW1. The source
and resource limits remain 96 tokens, 1–3 helpers, four main stages,
320 fuel units. Read-only adapters use source.dur, program.cig3,
args.cja3, fuel.cjf3. Ordinary native pick(false,20) returns 19.
These bounded comparisons are not a formal proof or full bootstrap.
