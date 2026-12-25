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

## Restoring a complete editable project

    dur typed registry restore ./registry --sha256 HEX --budget 100 --slot-budget 20 --into ./restored

The command revalidates the pinned package, materializes only its validated
portable source basenames, exact manifest, canonical lock and canonical IR to
a **new** directory. It does not execute the program. It refuses already
existing destinations, invalid bundles or budgets before creating the
directory. An ordinary write failure attempts rollback of only the entries
created by that invocation; hostile concurrent directory replacement remains
outside the threat model. This allows source inspection/editing and ordinary
locked project checks; restore is not a network package install or an
atomic multi-file filesystem transaction.

## Discovering local registry objects

    dur typed registry inventory ./registry --budget 100 --slot-budget 20

Reports up to 32 entries/4 MiB, sorted by digest, with canonical package
metadata, verified local content hashes and resource plans. Fails rather than
hiding noncanonical, tampered, oversized or non-regular entries. **Inventory is
only self-consistency**: a filename is not an independent authorization or
signature; no program executes. To use one, obtain the trusted digest
separately and call the pinned verify/run/restore commands. Inventory may
refuse during a concurrent publish (e.g. transient staged entry); retry only
against a quiescent operator-owned registry.
