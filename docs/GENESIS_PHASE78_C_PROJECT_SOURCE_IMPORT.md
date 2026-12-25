# Experimental pinned C11 library source-project import

`dur-genesis typed project import-source DIR --from c --manifest-sha256 HEX --into NEW_DIR` accepts a deliberately bounded **real C11 library source project** of 2–8 separately compilable flat declaration units and one pinned canonical header. It is not arbitrary C project migration, a C compiler, a build-system/FFI integration or binary decompilation. The importer does not run source or execute a preprocessor.

The bounded canonical ASCII `c.import` is independently pinned by SHA-256:

```text
CSOURCEPROJECT 1
name imported-c
version 0.1.0
library durproject
header durproject.h <SHA256>
entry lib.c <SHA256>
module alpha.c <SHA256>
module beta.c <SHA256>
```

All source members are explicitly listed regular files; each relative basename is lowercase alphanumeric .c, modules are sorted uniquely, and the entry is exactly lib.c. Every unit begins with the exact single local header include `#include "durproject.h"`. The header is byte-compared against prototypes independently regenerated from the fully checked definitions: exact standard bool and integer includes followed by alphabetically sorted scalar function prototypes with unnamed parameters. No extra macros, arbitrary includes, statements, conflicting/duplicate/extra prototypes or unpinned headers. Example header:

```c
#include <stdbool.h>
#include <stdint.h>
int64_t dp_bits(int64_t, int64_t);
int64_t dp_entry(void);
```

Definitions use the existing checked C11 int64_t/Bool scalar source subset, with a conservative dp_ function namespace avoiding ordinary C library symbol collisions. Cross-unit calls are admitted only to earlier checked definitions in sorted module order (native C headers permit more general calls, outside this subset). Duplicate symbols, unsupported shadowing, unchecked arithmetic/coercion, arbitrary preprocessing, FFI and recursive call patterns are refused. The sole native library entry `int64_t dp_entry(void)` is mapped to typed DUR main(); it must appear exactly once in lib.c and cannot be called or reused as a binding. Native executable main is outside this library fragment.

Successful import publishes a new editable DURPROJECT3 with one .dur file per .c unit, canonical lock and project.durir. The receipt pins the original manifest, header and every source/output SHA-256, result manifest/lock/IR hashes, exact-membership, source-only and no-execution markers. Existing output, destination within source, stale/missing/extra/symlink files and malformed or changed header/prototypes refuse without publishing under ordinary single-writer operation. The same canonical source/output parent helper as Go/Rust is used consistently for ordinary reads and publication; normal overlap and existing destinations are refused. No hostile concurrent filesystem guarantee, sandbox or mathematical proof is claimed.

Qualification separately compiles the original C11 library objects, links an actual native harness with strict C11 and UBSan at -O0/-O2, and compares finite signed-i64/Bool results with VM and native C11/Rust/Go reexports. Native malformed type/arity/header/duplicate-definition controls, actual signed integer overflow, source mutation and exact historical source/wire/export and older Go/Rust project receipt bytes are tested independently.
