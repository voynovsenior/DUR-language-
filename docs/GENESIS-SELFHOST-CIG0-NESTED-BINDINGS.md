# CIB16 (CIG0): typed nested-call bindings

The CIBF selfhost compiler now accepts a nested call in an immutable
typed binding, as well as the terminal nested call. Unlike the terminal
case, the hidden inner result consumes a stage but must not be visible
as a named binding. The source compiler tracks a separate map from
declared identifiers to actual argument/result slots. This permits later
calls to refer to the correct outer result, including after another
ordinary call or another terminal nested call.

    pure int inc(int a){return a+1;}
    pure int twice(int a){return a*2;}
    pure int main(int a){
        int b=twice(inc(a));
        return inc(b);
    }

The inferred inner helper return kind and declared outer binding kind
are checked independently against the existing validated leaf bytecode.
The outer result's named slot is only registered after both stages.
The hidden intermediate result has no source identifier. Runtime
executes each stage in an independent metered CIB5 frame: inner trap or
fuel exhaustion prevents outer/later execution, precise helper PC and
stage retained. Up to four total calls, 1–3 scalar leaf helpers and
one level of nesting per call expression. Source identifier and same
function repeats are supported; recursion, helper-to-helper calls,
non-leaf helper bodies, arbitrary nested expressions and deep nesting
are excluded. No general compiler bootstrap claim.

Distinct four-byte CIG0/CJA0/CJF0 magics (version 16) carry the same
canonical wire layout and bounds as CIBF. Earlier versions and old
accepted program bodies are unchanged. Read-only input files are
source.dur, program.cig0, args.cja0, fuel.cjf0. Meter budget is at most
320, counts only dispatched leaf instructions. The independent Python
oracle compares canonical bodies, old CIBF bodies, result/trap/fuel
semantics and a native ordinary DUR reference result 19.
These are bounded observations, not a proof of all programs.
