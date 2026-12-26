# CIB11 (CIBB/CIAB): metered loop control

A separate native DUR-written compiler and independently validated VM
extends the CIBA root-while grammar with structured guarded break and
continue, keeping existing CIB1–10 modules and wires unchanged.

    pure int main(int n) {
        mut int i=0;
        mut int x=0;
        while(i<n) {
            i=i+1;
            if(i%2==0){continue;}
            if(i==7){break;}
            x=x+i;
        }
        return x;
    }

Up to four control sites and eight stores within one root loop. Body
contains existing mutable scalar assignments or controls:
if (Bool expression) { break; }, if (Bool expression) { continue; },
break;, continue;. Bare controls compile as literal true and a control
opcode. Existing CIBA identifier spellings break/continue remain
interpreted as assignments when followed by equals, preserving accepted
wire bodies. No general nested if/else, labels, nested loops, declarations
in loop body, reference ABI or recursion.

Wire magic CIBB/CIAB (hex B = 11), CIBA op layouts plus:
- 31 BREAK_IF: pop Bool; true jumps after LOOP_END, false advances.
- 32 CONTINUE_IF: pop Bool; true jumps to LOOP_HEAD, false advances.

Independent decoder requires each control in exactly the validated loop
body, depth exactly one Bool, max four controls, and empty stack after
each. At least one body store or control. All code checked before
execution, even an invalid control after an unconditional break or in
a false loop. Condition evaluation, store RHS and guard arithmetic
preserve first checked trap ordering. A selected control skips the
remaining statements; the skipped statements do not execute or cost fuel.
Every dispatched instruction costs one of the fixed 512 units, including
markers and controls. Fuel trap reports next unexecuted PC.

The existing read-only scoped adapters now use source.dur, program.cibb,
args.ciab. The independent Python recursive parser and bigint oracle
checks canonical bytes, all boundary results, fuel/trap PCs, old CIBA
wire bodies and malformed controls. One ordinary native DUR fixture
sum_odd(10)=9 is compared directly, not a proof of all loops or a claim
that Genesis IR8 implements general runtime while/break/continue.
