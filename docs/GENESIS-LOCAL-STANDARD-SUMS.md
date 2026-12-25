# Genesis local Option/Result scalar profile (experimental)

The legacy DUR frontend already supports the standard types. Genesis typed IR8 adds a bounded local source-only lowering for `Option<int>`, `Option<bool>`, and all four concrete `Result<int|bool,int|bool>` shapes. Example:

```dur
int choose(bool take, int value) {
    mut Option<int> item = Option<int>::None;
    if (take) {
        item = Option<int>::Some(value+1);
    } else {
        item = Option<int>::None;
    }
    match (item) {
        Option::Some(n) => { return n; },
        Option::None => { return 0; }
    }
}
int main() { return choose(true,41); }
```

Each supported non-generic scalar-signature function has one explicit first root, from an exact standard constructor. An immutable root is followed immediately by a terminal match (known constructor). A mutable root requires exactly one selecting if, each arm one exact constructor assignment, then terminal match. At most eight such roots per module. Match coverage, tag, type, arity and binding checks use the original standard-type frontend on the unmodified AST, including dead arms; then the existing nominal scalar payload lowering independently checks shape, identity and expressions. Only one scalar return per match arm. Inactive payload storage cannot be observed; its tag selects the arm, while initializers and selected assignment arguments preserve source evaluation order and checked trap behavior. Known-constructor dead arm calls are conservatively refused before erasure by the established payload profile. Dynamic arms may invoke ordinary admitted scalar functions.

No sum-type ABI, parameters or returns of Option/Result, propagation `?`, inferred `auto` roots, nested/affine/aggregate payloads, multiple roots per function, escape/copy/move across functions, generic functions, mixed nominal declarations, arbitrary mutation, or general Rust-style Result combinators are claimed. Existing typed nominal enum profile, ordinary DUR frontend and IR8 format are not changed. Scalarized source may recover/Morph to ordinary tags, typed slots and conditions, rather than original standard-type spelling.
