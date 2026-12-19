# ADR 0038: named state parameters for DUR3 transaction source

Status: bounded compiler profile, targeting the existing DUR3 v1 ABI in
[ADR 0034](0034-dur3-transactional-slots-v1.md). This adds a source frontend,
not a new wire format, a native compiler mode, or a consensus release.

## Source and state layout

Use `dur check-transaction SOURCE` to compile and verify without creating a
file, or `dur build-transaction SOURCE OUTPUT` to write the same verified
program to a new file. Ordinary DUR0/1/2 build and verify commands do not
select the transaction compiler.

```ebnf
entry     = inttype, "main", "(", [ parameter, { ",", parameter } ], ")", block ;
parameter = [ "mut" ], inttype, identifier ;
inttype   = "int" | "int64" ;
```

A program contains only this entry. Its zero to 256 parameters are the
**entire persistent state schema**, not a separate list of transaction
arguments. Each parameter names one signed 64-bit D3S1 slot in declaration
order, even if unused. The caller must pass the exact arity. Parameter names
must be distinct non-reserved identifiers. Each parameter is readable from
entry; only an explicitly `mut` parameter may be assigned. This is a source
rule: externally supplied DUR3 bytecode has no parameter names or mutability
metadata. Renaming a parameter in place does not alter the wire; reordering
parameters changes what the same snapshot means. Migrations are not automatic.

Bodies use ADR 0030's integer expressions, assignment, blocks, `if`/optional
`else`, `while`, `break`, `continue` and value-returning `return`.
Zero is false. Both branches are checked; a function may not fall through.
No local declarations are allowed (including in nested blocks), so temporaries
cannot silently change the state layout. Expression results occupy registers;
there are no host calls, user calls, strings or collection types. The existing
portable frontend's source, token and nesting limits continue to apply.

## Example and meter

```c
int main(mut int balance, int delta) {
    balance = balance + delta;
    return balance;
}
```

Compile with `dur build-transaction contract.dur contract.durb`, then run
`dur run-dur3-v1 contract.durb before.d3s after.d3s --fuel 6`. With input
slots `[40, 2]`, this returns 42 and commits `[42, 2]`. The example emits
six instructions: load slot 0, load slot 1, add, store slot 0, load slot 0,
return. With a budget of five the staged write is discarded before return
and no output snapshot is published. With an already existing output file,
a commit cannot overwrite it. See ADR 0034 for exact input framing and error
vs. trap distinctions.

Fuel is charged for wire instructions under ADRs 0032 and 0034, not per
source statement. Nodes evaluate left-to-right and each named read emits a load;
there is no source-level optimization promise across future compiler versions.
For reproducible replay, identify the exact verified bytecode rather than just
a source filename. This compiler does not change DUR3 verification, execution,
state serialization, or rollback.
