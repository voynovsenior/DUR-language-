# JavaScript project source import (bounded)

Import explicitly pinned flat independent JavaScript ESM helper units and
an entry using the existing JSDoc-annotated checked scalar source profile.
The translator does not execute Node, import installed packages or resolve
arbitrary dependencies.

    dur-genesis typed project import-source DIR --from javascript --manifest-sha256 HEX --into NEW_DIR

Canonical ASCII javascript.import:

    JAVASCRIPTSOURCEPROJECT 1
    name example
    version 1.0.0
    modules independent
    entry durmain.mjs SHA256
    module durunitlogic.mjs SHA256
    module durunitmath.mjs SHA256

Each helper filename begins with durunit followed by lowercase ASCII
letters/digits, sorted lexicographically. Entry must be durmain.mjs.
Declare 1–7 helpers, each separately SHA-256 pinned. Pin the manifest
independently. Only listed files and the manifest are accepted.

Each helper is a closed unit of explicitly exported JSDoc-annotated scalar
functions, e.g.:

    /** @param {bigint} a @param {bigint} b @returns {boolean} */ export function same(a,b) { return a === b; }

There are no imports or main in helper modules. The entry begins with exact
ESM import rows in manifest order and sorted symbol order, e.g.:

    import { same, xor } from './durunitlogic.mjs';
    import { answer, pick } from './durunitmath.mjs';

The entry must include an exported nullary main annotated to return bigint.
Source units are translated separately and validated against the existing
checked project frontend to produce an editable locked DURPROJECT3.
Exact input/output hashes and manifest/lock/IR pins are recorded. The original
source is not modified. No package discovery, arbitrary JavaScript, runtime
coercion or async feature is claimed. Native Node tests are selected
observations, not formal proofs.
