# Genesis checked dynamic array lookup (experimental)

Typed IR8 previously allowed only literal direct scalar array indexing. It now also admits a bounded terminal pattern match on the existing standard checked operation `array_get`, which produces `Option<T>` in ordinary DUR:

```dur
int lookup(int index) {
    int[3] values = [10,20,42];
    match (array_get(values,index)) {
        Option::Some(value) => { return value; },
        Option::None => { return -1; }
    }
}
int main() { return lookup(2); }
```

The original frontend validates the exact array and index types, Option cases, pattern binding and both return expressions before scalar lowering. The array must be a named initialized immutable Bool/i64 array root (selected array length 1–8; existing unrelated literal arrays retain length 1–64). Both explicit `Option::Some(binding)` and `Option::None` cases are required, either order, each with a single scalar return. `Some(_)` may discard the payload. Every array initializer runs once in its written order, then the signed i64 index expression is evaluated once into an immutable slot. Equality branches select an existing scalar slot only for valid indices; negative or out-of-range values choose the explicit None arm, including i64 minimum/maximum. No dynamic pointer calculations, bounds-trap fabrication, unchecked indexing or Option ABI. Only the selected arm executes, checked traps from initializers/index/arm retain their order. Generated branch diagnostic ranges use the source array reference and normal terminal span representation, not a fabricated machine address.

Direct dynamic `a[index]` and mutable arrays remain refused in typed IR8; their original ordinary language semantics are unchanged. No general array mutation, array escape, nested `array_get`, result-valued Option binding, wildcard whole arm or branch-local scope support is claimed here. The ordinary parser and IR8 wire are unchanged; recovery produces the equivalent scalar index binding and lazy branch tree.
