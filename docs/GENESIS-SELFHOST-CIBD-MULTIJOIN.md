# CIB13 (CIBD/CIAD): sequential checked mutable conditional joins

The DUR-written compiler and independently validated VM now accept up to
two nonterminal conditional assignment joins, without nesting. Both may
occur at the root, both inside the existing bounded root while, or one
at each level. Conditions may read the scalar slots updated by earlier
joins. Arm grammar and limits remain unchanged: 1–4 mutable scalar
assignments per arm, at most eight stores across the loop body.
There is no general nested control flow, call ABI, recursion, or full
bootstrap claim. The previous native adapters and old wire formats are
unchanged.

    pure int main(int n) {
        mut int x=0;
        mut int i=0;
        while(i<n){
            if(i%2==0){x=x+1;}else{x=x+2;}
            if(i%3==0){x=x+4;}else{x=x+1;}
            i=i+1;
        }
        return x;
    }

The distinct four-byte wire magic CIBD/CIAD preserves old opcode bodies
for accepted programs, extends the join count to two, and validates all
arms before execution. The VM's selected join skips to its own next
JOIN_ELSE or JOIN_END marker, not to the markers of another join.
The validated grammar forbids nested joins; the internal search is
bounded by the validated instruction count (at most 80). Dispatch still
costs one of the fixed 512 fuel units per instruction, with skipped
instructions costing no units and exact next-unexecuted PC on exhaustion.

Read-only adapters accept source.dur, program.cibd and args.ciad under
the established explicit storage root. The independent Python oracle
compares canonical bytes and checked results, including trap/fuel PCs,
and checks prior CIBC bodies for single/no-join programs. The ordinary
DUR reference score(10)=37 is compiled independently. These are bounded
tests, not a proof of all programs.
