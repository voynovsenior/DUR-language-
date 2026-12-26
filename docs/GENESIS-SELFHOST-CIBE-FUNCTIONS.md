# CIB14 (CIBE): named single-source typed function calls

One ordinary DUR source file holds a pure scalar main and 1–3 uniquely
named pure scalar leaf helpers, in either declaration order. Main performs
1–4 direct named calls; its intermediate immutable typed bindings may
be forwarded to subsequent calls. Repeated calls to the same helper are
supported, using separate invocation values and fresh local frames.
This combines a new DUR-written function splitter and call resolver with
the existing independent CIB5 bytecode compiler, decoder and meter.

    pure int inc(int a){return a+1;}
    pure int twice(int a){return a*2;}
    pure int main(int a){
        int b=inc(a);
        int c=twice(b);
        return inc(c);
    }

The compiler resolves actual helper names, verifies duplicate declarations,
typed arguments/arity/return types, and allows references only to entry
arguments or previous call results. Leaf helpers may not call another
function; main cannot call itself. No nested calls, general call expressions,
recursion, dynamic dispatch, arbitrary loops in helpers, native FFI, or
full bootstrap claim. The original CIB1–13 formats and executors remain
unchanged. The existing lexer bounds source to 96 tokens; CIBE additionally
limits source bytes to 2048 and helper bodies to the existing CIB5 subset.

Wire: CIBE, u8 entry argument count, argument type bytes, return kind,
u8 helper count, u8 call count; each call stores helper index, result kind,
arity, and argument slot indexes; each helper is a little-endian u16
length followed by an independent CIB5 wire. Every helper is independently
decoded, even if not called, and every edge checked before execution.
CIAE invocation and CIFE little-endian u16 budget retain the old argument
and budget layouts with new magic. The user budget is at most 320.
Fuel is dispatched CIB5 instruction count only (not main call overhead);
overflow and fuel trap reports include the precise zero-based call stage,
helper PC, and total used fuel. Every helper invocation uses a fresh frame.
The adapter reads source.dur, program.cibe, args.ciae, fuel.cife under an
explicit storage root, without writing input data.

Independent Python oracle constructs canonical bytes from the same semantic
fixtures and models bounded actual native executions. Native ordinary DUR
reference inc/ twice/ inc with argument 8 also returns 19. These tests are
not general proofs.
