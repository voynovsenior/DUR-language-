# Independent scoped Shield logical resource model (Phase47)

Independent standard-library Python parser admits bounded canonical pure typed IR8 (32 functions, eight typed parameters, 256 instructions/function, eight terminal branch levels, 16 acyclic call levels, 4096 expanded structural instructions), verifying all function inventory including unused helpers. Each operation is explicitly typed. Every root immutable local consumes one typed stack operand and introduces a sequential initialized local index; reads require an existing index. Terminal branches split into two disjoint returning subtrees inheriting the root locals, with an empty operand stack on branch entry. No malformed backedges, arbitrary jumps, call to main, cycles, unsupported instructions, wrong operands or return type are accepted. Source lowering itself is not part of proof.

The independent abstract traversal tracks:
* Frame operand stack height, initialized local count and input argument count.
* Maximum frame operand stack/local slots across selected reachable call graph.
* Live logical scalar slots: arguments + initialized locals + current operand stack; during calls, caller residual operands, locals and argument slice remain live and are added to child's maximum. The popped call arguments become child argument slots and are not double counted.
* Call depth, bounded acyclic by graph traversal and memoization.
* Conservative structural fuel: all instruction counts, plus each syntactic call's expanded count, including both branch arms (matches current trusted Shield).
* Tighter independent path fuel bound: each terminal branch adds the condition-prefix fuel plus maximum of either arm; each call adds that child's path bound. Does not attempt to establish condition feasibility, or assume successful completion of checked arithmetic. A trap can only shorten an actual completed execution; thus all return/trap paths stay under the conservative bound. In particular both arms are type checked even if one cannot be taken.

Induction over acyclic calls and terminal-tree structure establishes these upper bounds relative to admitted abstract VM semantics; no proof of implementation internals or platform allocation is asserted. Unused valid functions do not contribute to selected resource bound. Static budgets are conservative: actual execution under a smaller budget might otherwise fit, but the guarantee is refused.

The optional trusted compiler comparison snapshots exact explicitly pinned executable bytes and canonical IR; invokes only typed shield with selected function, exact fuel budget and slot budget; no user program is executed by analyzer. Returned JSON is checked for exact expected fields, no duplicates, typed bounded integers and receipt scope, equality of all independently computed Shield fields. Budget refusal is checked against the exact independently expected bound and diagnostic. VERIFIED = independent model and actual pinned static envelope agree; FAILED = independently confirmed static budget refusal; UNKNOWN = tool/pin/receipt mismatch or unavailable verification; UNSUPPORTED = malformed/outside the bounded independent parser. Not certificates, not host RAM/bytes, OS sandbox, borrow/lifetime proof, or native execution.

Example:

    python3 tools/genesis/sentinel/sentinel_typed_slots.py input.durir \
      --compiler /trusted/dur-genesis --compiler-sha256 EXACT_SHA256 \
      --function main --budget 64 --slot-budget 16

On exact Phase44 VM, six programs exercised typed locals, nested/repeated calls with residual operands, lazy branch paths, checked arithmetic failures, unused helper exclusion, and bool call arguments. Independently accepted exact budgets and rejected one-under fuel/slot budgets. A hand-derived repeated-call example is fuel 20, stack 3, local 1, depth 2, live slots 5. All 89 actual VM runs stayed within independent path-fuel and live-slot bounds; caught bad IR, type errors, uninitialized locals, malformed branch targets, changed/corrupt receipts and wrong compiler pins.
