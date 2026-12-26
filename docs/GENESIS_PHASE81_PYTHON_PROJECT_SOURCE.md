# Python project source import (bounded)

This source-only route admits a flat explicitly declared project of independent
helper modules and one entry. No Python execution, installed dependency
resolution, package discovery or arbitrary Python imports are performed by the translator.

    dur-genesis typed project import-source DIR --from python --manifest-sha256 HEX --into NEW_DIR

Write a canonical ASCII manifest python.import:

    PYTHONSOURCEPROJECT 1
    name example
    version 1.0.0
    modules independent
    entry durmain.py SHA256
    module durunitlogic.py SHA256
    module durunitmath.py SHA256

List 1–7 helper modules, in lexicographical basename order. Module names begin
with durunit followed by lower-case ASCII letters/digits. The entry must be
durmain.py. Every row has an exact lowercase 64-digit SHA-256. Pin the
manifest separately using --manifest-sha256. Only the declared source files
and manifest may exist in the source directory.

Each helper is a closed, explicitly annotated scalar function unit in the
existing supported Python source subset, with no main and no imports.
The entry begins with exactly one from durunitNAME import SYMBOL, SYMBOL
row per helper (manifest order; symbols sorted; no aliases). Function names
must be globally unique; helper exports named range are reserved. Only earlier pure calls in a unit are supported.
The entry contains def main() -> int and may call those imported functions.
Source is translated to separate editable DUR files and checked by the
existing typed project frontend before publication of a new locked DURPROJECT3.
The original source is not edited.

The receipt records exact source/output hashes and manifest/lock/IR hashes.
This narrow profile is not a general Python package migration facility,
and a successful differential test does not constitute a formal proof.

A complete independently pinned sample is shipped in
[examples/genesis/import-python-project](../examples/genesis/import-python-project/).
On a checked checkout, supply the independently obtained manifest digest and
a fresh output directory; the ordinary sample returns 42 from main. The
source directory and destination parent are resolved once and reused for
publication, with ordinary static ancestry and no-clobber checks. This is
not a guarantee against concurrent hostile filesystem changes.
