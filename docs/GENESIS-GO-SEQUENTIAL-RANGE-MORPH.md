# Go sequential literal ranges and conditional writes (experimental)

The typed source-only importer now permits multiple canonical root
int64 range loops plus nonterminal scalar assignment-only conditionals
under the Phase48 Core. The induction name remains block-scoped and can
be reused by a later root loop or subsequent root declaration (subject
to ordinary lexical use checks). Reading it from outside its scope or
writing to it in the loop body is refused.

```go
package main
func main() int64 {
    var x int64=0
    for i:=int64(1);i<int64(3);i++ {x+=i}
    if true {x+=2} else {x+=2}
    for i:=int64(2);i<int64(6);i++ {x+=i}
    x*=2
    x+=4
    return x
}
```

Every loop selected iteration receives an exact signed-i64 witness;
a nonterminal join retains only witnesses identical in both branches.
Unknown or potentially wrapping arithmetic is refused. Empty/decreasing
loops undergo conservative validation, preserve no speculative facts,
and remain subject to no unsupported dead edges. The existing Go lexical
semicolon, names, exact literal, type, unused root local and no-side-effect
restrictions remain unchanged. Core limits apply to total loops, iterations,
body length, expanded joins and logical slots.

The hosted Go entrypoint differs from the int64-returning fragment entry.
The test harness calls fragment functions through a real ordinary main
and compares default-optimized and no-inline/no-optimization native Go,
DUR/IR/recovered VM and C/Rust/Go/Python native reexports. It also checks
old source/wire bytes and deliberate mutants. This is finite testing,
not a general Go semantics proof.
