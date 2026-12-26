# CIB12 (CIBC/CIAC): checked mutable conditional join

A separate native DUR-written compiler and independently validated VM
extends CIBB with one nonterminal if/else assignment join, either at
the entry function root or inside its one root while loop.

    pure int main(int n) {
        mut int i=0;
        mut int x=0;
        while(i<n) {
            if(i%2==0){x=x+1;}else{x=x+2;}
            i=i+1;
        }
        return x;
    }

Conditions are checked scalar Bool expressions. Each join arm contains
1..4 assignments to previously initialized mutable scalar slots.
Source cannot declare new slots, escape references, return, break,
continue, nest another join or start another loop inside an arm.
Existing loop control sites may precede/follow the join. The
existing bound of eight loop stores counts both source arms, as
well as other loop-body assignments. One join in the whole source,
one bounded root while (if used) and prior terminal if/else remain
distinct; terminal return-only if is recognized without new markers.
Read-only adapters and original CIB1–11 code remain unchanged.

CIBC/CIAC use four-byte distinct magic (hex C=12); preserve previous
op encodings and append no-immediate opcodes:
- 33 JOIN_IF: pop Bool; true continues, false jumps after JOIN_ELSE.
- 34 JOIN_ELSE: true-arm completion jumps after JOIN_END.
- 35 JOIN_END: false-arm completion advances.

Decoder validates all code, including both arms, before execution.
The original slot types/mutability remain consistent across the join,
every arm exit has an empty stack, each arm has 1..4 stores. Markers
must be sequential and cannot straddle a loop boundary or terminal
branch. Checked arithmetic in the selected arm updates same slots
and preserves first trap; unselected code is never executed.
All dispatched opcodes count against fixed 512 fuel, including markers;
the exact next unexecuted PC is reported on exhaustion.

Native adapters read source.dur, program.cibc and args.ciac only under
explicit storage root. No full bootstrap or arbitrary native IR8 loop
claim. Independent Python parser/checked bigint VM compares exact
canonical code, traps and fuel PCs, old CIBB code bodies and rejection
paths. Ordinary DUR native score(10)=15 is a single direct independent
reference, not proof of general equivalence.
