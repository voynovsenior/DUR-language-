# Scoped scalar loans (experimental)
IR8 admits explicit local Bool/i64 reference loans and shared reborrows in
linear lexical blocks (depth at most four), including a final lexical block.
The original type and CFG ownership checks run before any loan erasure,
including non-lexical last use, owner access and parent/child conflicts.
The maps for each nested scope are cloned and discarded on exit; the
owner name remains unchanged, and scalar assignments use existing checked
SSA mutation. The subsequent lexical block lowering gives local scalar
values unique private names. No shadowing of active owner or loan names is
admitted in a loan-bearing function; sibling scopes may reuse names.
Existing block/statement/local and loan count caps apply.

    int main() {
        mut int x = 20;
        {
            mut ref int p = mut ref x;
            { ref int q = ref p; int old = *q; *p = old + 22; }
        }
        return x;
    }

Returns 42. A parent's write before a shared child's last read is rejected
with the original DUR-O002 diagnostic and byte ranges. A scoped reference
cannot escape; a loan cannot be rebound, copied implicitly, exclusively
reborrowed, or cross the scalar ABI. No branch-local loan, general heap,
pointer layout, RAII or native reference ABI is claimed. No new IR wire
format or runtime reference representation is introduced. Previously
rejected linear blocks containing explicit safe local loans are intentionally
admitted; existing unscoped loan fixtures retain their exact wire.
