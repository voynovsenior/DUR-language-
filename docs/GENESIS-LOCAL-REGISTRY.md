# Experimental local content-addressed DPM registry
The registry is an existing operator-owned directory containing verified package
bytes at a fixed lowercase SHA-256 filename, not a remote service or dependency
resolver. Supply a package digest separately from a trusted source; the digest
is not an author signature. The root and final package must not be symlinks.
Publication first admits the full package and re-derives canonical source, lock
and IR, verifies fuel and optional logical live-slot caps, then publishes the
same admitted snapshot without overwriting any existing object. Verification
and execution revalidate on every read. No execution occurs while publishing.

    dur typed registry publish ./registry ./project/project.durpkg --sha256 HEX --budget 100
    dur typed registry verify ./registry --sha256 HEX --budget 100
    dur typed registry run-verified ./registry --sha256 HEX --budget 100 --slot-budget 20

Create the directory first. Duplicate publication, tampering, malformed or
untrusted pins, insufficient budget, and unsafe paths fail closed without
changing the existing entry. Direct package verification/run receipts are
preserved byte-for-byte; publication reports action registry-published.
The execution profile is pure typed IR, not host process isolation, native
code certification or remote package signing. Concurrent hostile directory
replacement is outside the same existing local DPM threat model.
