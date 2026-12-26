# TypeScript project source import (bounded)

Import an explicitly declared project containing 1–7 independent helper
modules and one entry. No TypeScript/Node process execution, installed
package discovery or arbitrary import resolution occurs in the translator.

    dur-genesis typed project import-source DIR --from typescript --manifest-sha256 HEX --into NEW_DIR

Canonical ASCII typescript.import manifest:

    TYPESCRIPTSOURCEPROJECT 1
    name example
    version 1.0.0
    modules independent
    entry durmain.mts SHA256
    module durunitlogic.mts SHA256
    module durunitmath.mts SHA256

The helper filenames must begin with durunit followed by lowercase ASCII
letters/digits, in lexicographical file order. The entry must be durmain.mts.
All rows contain exact lowercase SHA-256; the manifest is independently pinned.
Only declared files and the manifest are accepted.

Each helper comprises explicitly exported typed scalar functions in the existing
TypeScript source subset; helpers have no imports and no main. Names are unique.
Each helper is checked in its own closed context before combined project analysis.
The entry begins with exact sorted-symbol ESM import rows, in manifest order:

    import { same, xor } from './durunitlogic.mjs';
    import { answer, pick } from './durunitmath.mjs';

Only these explicit import declarations are recognized. Entry functions must
also be exported and include main(): bigint. The translator preserves unit
boundaries and emits an editable, locked DURPROJECT3 with source/output hash
provenance and canonical manifest/lock/IR. General package imports, aliases,
classes, dynamic typing, async and arbitrary TypeScript are not supported.
Selected native TypeScript/Node tests are finite observations, not proof.
