# CIB15 (CIBF): typed terminal nested call expression

The CIBE single-source typed function compiler now supports one nested
terminal call as the sole argument of an outer direct call. It lowers
the nested call first, infers its declared scalar return kind from the
helper declaration, and forwards that result slot into the outer call
with the ordinary independent wire signature checker. No extra source
binding or name is synthesized. The two helpers may have identical
names (repeat calls), or differ in kind and arity; inner calls may take
zero to four existing slots.

    pure int inc(int a){return a+1;}
    pure int twice(int a){return a*2;}
    pure int main(int a){
        int b=inc(a);
        return inc(twice(b));
    }

The actual VM still invokes each helper in a new independent CIB5 frame.
Inner evaluation precedes outer invocation, and inner overflow or fuel
exhaustion terminates before outer invocation. The meter reports call
stage/precise helper PC and aggregate dispatched instruction fuel;
source call overhead is not counted. The four-stage bound, 1–3 helpers,
320-fuel maximum, validated scalar leaf helper semantics and 96-token
lexer cap are unchanged. Leaf helpers cannot call; recursive calls,
nested calls in bindings, deeper nesting, other outer arguments,
dynamic dispatch and arbitrary expressions remain unsupported. Existing
CIBE and all older versions are untouched.

The separate CIBF/CIAF/CIFF wire uses the same canonical layout as CIBE
with distinct magic; old accepted straight-line cases preserve body
bytes. Adapters read source.dur, program.cibf, args.ciaf and fuel.ciff
under the explicit storage root. Independent canonical-byte and checked
bigint/metred oracle compares fuel/trap-PC and ordinary same-language
native reference (19), not all possible programs or a formal proof.
