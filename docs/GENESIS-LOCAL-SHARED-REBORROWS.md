# Genesis explicit local shared reborrows (experimental)

Phase73 admitted direct scalar local loans after the original CFG ownership check. Phase74 extends that exact source-only profile to explicit shared reborrows:

```dur
int main() {
    mut int value = 20;
    mut ref int parent = mut ref value;
    ref int view = ref parent;
    ref int child = ref view;
    int saved = *child;    // shared chain's final use
    *parent = *parent + 2; // accepted only after final child use
    return saved + value;
}
```

A shared `ref int`/`ref bool` may explicitly borrow a previous admitted shared or exclusive local reference. Up to four reborrow edges beyond a direct root loan; existing 16 per-function and 32 per-module loan limits apply. Parent identity and exact root owner come from the already-validated original declarations, not pointer arithmetic. Multiple compatible shared descendants and ordinary parent shared reads obey the legacy ownership checker; a parent write while a descendant remains live, a conflicting owner write, or access bypassing a live exclusive ancestor is rejected by the original CFG loan verification. Existing paired source byte ranges and conflict codes are retained. The whole original program is checked before any alias removal, then scalar dereferences use the same exact owner/versioned slots as direct local loans. Inactive/dead loans are not runtime objects; no physical pointers or new ABI are introduced.

This intentionally opens a previously refused explicit shared-from-exclusive local reborrow case. The original source checker already accepted it; typed IR8 now lowers it. The prior authored negative test is changed only to an exclusive reborrow, still refused. Exclusive reborrow creation (`mut ref child=mut ref parent`), implicit reference copies, shared-to-exclusive upgrades, reference return/parameter ABI, escaping/rebound references, aggregate projections, heap/pointer semantics and nested reference scopes remain unsupported. Existing direct-loan behavior and IR8 wire unchanged.
