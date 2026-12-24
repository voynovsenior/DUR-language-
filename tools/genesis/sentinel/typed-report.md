# Unified typed Sentinel report (dur3-sentinel-typed-report-v1)

This report driver combines existing checks without promoting their scopes to a general verification result. It requires an explicitly caller-trusted compiler and exact lowercase SHA-256 pin. A content pin identifies bytes, not trustworthiness: do not provide a digest of a binary you do not trust. It snapshots the bounded executable once, checks the pin before executing anything, runs only that snapshot with restricted environment/deadline/output bounds, and treats the machine object only as bounded data. The subprocess restrictions are not a system sandbox. No supplied native object or object-derived executable is run. Input, canonical IR, compiler, and provided object have separate recorded hashes. Source input is lowered by the trusted snapshot; both source and emitted IR must pass actual typed check with matching inventory receipt. Provided IR is used exactly as supplied.

Report scopes and statuses:

* L1 VERIFIED: trusted compiler admitted the exact input and canonical IR snapshot. This is not an independent proof of compiler or source semantics.
* Shield VERIFIED: actual typed Shield receipt agrees on function, budget, known profile/scope, empty effects/capabilities and bounded static resource values. This is a separate **static resource-envelope** result, not memory proof or OS isolation.
* L2, L3, L4 UNSUPPORTED: no lifetime/borrow proof, contract logical proof or translation proof is attempted in this driver.
* L5 VERIFIED: explicitly selected independent exact machine checker accepted the selected symbol, with input/object hashes and profile bound to the returned receipt. Assumptions of that machine checker apply. Supported selectors: x86-i64-compare (Phase40), arm64-i64-compare (Phase41), x86-bool-abi (Phase42), arm64-bool-abi (Phase44).
* FAILED: a recognized compiler rejection or a machine-profile rejection *after* selected IR was admitted to that profile. This is not necessarily a diagnosed compiler bug; exact object layout or code differing from the admitted profile is a rejection.
* UNKNOWN: missing tool, pinned-authority mismatch, timeout, malformed receipt, missing requested object, inconclusive tool behavior.
* UNSUPPORTED: checker not selected or unknown; an admitted typed program outside the chosen machine profile; unattempted proof levels.

The certified field is always false, certificate always null. This cannot generate a certificate even if L1, static Shield and L5 report VERIFIED. A successful process exit 0 means only the requested checks (L1+Shield, and L5 if requested) passed their declared narrow scopes. Exit 3 means at least one requested check FAILED; exit 2 means a requested check is UNKNOWN or UNSUPPORTED. No aggregate formal correctness status.

Example on a real fixture after Phase42 (Python standard library; import existing sibling modules):

    python3 tools/genesis/sentinel/sentinel_typed_report.py \
      tools/genesis/sentinel/fixtures/typed-cmp.durir \
      --compiler /trusted/dur-genesis --compiler-sha256 <exact-digest> \
      --function eqv --budget 10 --machine-profile x86-i64-compare \
      --object /local/pinned-or-user-supplied.o

The machine object must correspond to the same admitted IR, profile and full symbol namespace. No compiler path is auto-discovered and no profile is guessed from untrusted object metadata.

Focused tests cover all four real machine artifacts, source/IR inputs, separate budget failure and machine rejection, corrupted objects, exact pin mismatch with no execution, missing compiler/object/profile implementation, unsupported profile or admitted IR outside profile, malformed and forged receipts, invalid source, and an executable-form object that is explicitly not executed.
