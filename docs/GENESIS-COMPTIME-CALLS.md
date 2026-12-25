# Genesis compile-time checked pure calls (experimental)

Existing ordinary `const` scalar expressions remain unchanged. The typed Genesis source profile additionally accepts up to eight root declarations of the form `comptime int name = expression;` or `comptime bool name = expression;` across non-generic functions. Unlike existing parser constants, these may call ordinary functions explicitly marked `pure`:

```dur
pure int sum(int a,int b) { return a+b; }
pure bool positive(int x) { return x>0; }
int main() {
    comptime int answer = sum(20,22);
    comptime bool ready = positive(answer);
    if (ready) { return answer; } else { return 0; }
}
```

The source marker is Genesis-only; standard DUR parser syntax and existing IR8 wire are unchanged. Initializers accept explicit Bool/i64 literals, supported scalar unary/binary operators, earlier explicit `comptime` bindings in the same function and calls to ordinary non-generic source functions explicitly declared pure. No argument/local runtime inputs, forward references, inference, references, mutation, runtime I/O, host APIs, arbitrary reflection, macros or generic comptime functions. Existing typed IR8 profile limitations apply; no new arithmetic semantics.

Every initializer is represented as a temporary nullary typed function. The original source and these temporary functions are checked and lowered through the ordinary deterministic Genesis compiler before execution. The existing checked typed VM evaluates each with at most 8,192 charged instructions (at most eight such evaluations). Trapped initializers, resource exhaustion, type errors and unsupported effects reject the build, even if the corresponding runtime function is never called. Short-circuit Bool evaluation only evaluates the selected operand where supported by IR8. No runtime I/O occurs in the provisional VM. Temporary functions are discarded and successful values become literal IR8 scalar constants; final compiler checks run again on the ordinary program. No generated evaluator/helper symbol reaches final output. No user-defined native compile-time execution or external tool invocation. A pure source function remains in the module because it may also be invoked at runtime. Negative folded values use the same canonical signed literal representation as the existing parser (literal magnitude plus checked sign operation, except the direct minimum i64 literal); source recovery therefore reproduces the operation tree. No original compile-time evaluator call executes at runtime.
