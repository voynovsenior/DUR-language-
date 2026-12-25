# Genesis terminal scalar pattern matching (experimental)

Existing exhaustive Bool matching (`true`/`false` or one literal and final `_`) is unchanged. The typed Genesis source profile additionally accepts one root terminal signed i64 literal match per non-generic function, at most eight such matches per module and one to eight distinct literal arms followed by mandatory `_` default. Each arm contains one terminal return. Example:

```dur
int classify(int n) {
    match (n + 1) {
        -1 => { return 7; },
        0 => { return 10; },
        42 => { return 100; },
        _ => { return 0; }
    }
}
int main() { return classify(41); }
```

The parser mode is opt-in to typed IR8; the old DUR parser is unchanged. Literal patterns use the existing signed int lexer (including i64 minimum and base-prefixed integers); duplicate numeric values, including alternate spellings and `-0`, are rejected. The generated immutable temporary name is collision-checked and unavailable to source code. The scrutinee is evaluated exactly once, then source-order comparisons select exactly one lazy return arm. The ordinary deterministic type checker validates transformed source before bytecode lowering. Wrong scrutinee type, wrong return type, duplicate/non-exhaustive/default-out-of-order patterns, nested integer match, branch containing multiple statements and resource-limit violations are rejected. No guard patterns, bindings, nested matching, dynamic ranges or generic integer patterns. Existing IR8 wire, VM, Morph and native pipeline are reused; old inputs remain byte-identical. Recover emits the semantically equivalent ordinary scalar binding/if tree, not original pattern spelling.
