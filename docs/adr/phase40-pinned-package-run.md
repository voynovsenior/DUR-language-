# Direct execution of pinned typed packages

`dur-genesis typed package run-verified FILE.durpkg --sha256 HEX --budget N`
(and equivalent `dur typed`) validates the entire package SHA-256 pin, framing,
source admission, canonical lock and canonical IR, plus the same static main
resource envelope used by package verify. Only then does it run main with
no arguments from the admitted in-memory module and explicit fuel budget.
This produces JSON under the separate genesis-typed-package-run-v1 profile,
including actual returned value or trap and fuel used. A trap is a reported
execution outcome, not a successful value. No files are extracted or written;
there is no second read of the executable module. The package is unsigned:
the externally supplied hash establishes only equality with those bytes,
not authorship, trust, mathematical proof, or operating-system isolation.
