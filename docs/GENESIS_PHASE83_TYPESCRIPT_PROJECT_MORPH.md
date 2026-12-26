# TypeScript project Morph (Node ESM)

Export a pinned checked DURPROJECT2/3 to editable flat TypeScript ES modules.

    dur-genesis typed project convert DIR --to typescript --lock-sha256 HEX --into NEW_DIR
    dur-genesis typed project verify-morph DIR --to typescript --lock-sha256 HEX --target-dir NEW_DIR

Compile all .mts files with strict TypeScript into a separate directory, then run Node:

    tsc --strict --noEmitOnError --target ES2022 --module NodeNext --outDir ../dur-js-build *.mts
    node ../dur-js-build/dur_entry.mjs

The shared TypeScript runtime checks exact bigint i64 and boolean argument
types, checked arithmetic and exact arithmetic trap categories. Nodes are
flat declaration units with explicit .mjs ESM import specifiers that resolve
to .mts source during NodeNext compilation. Each unit exports typed functions;
the link module re-exports all concrete functions, including generated helpers.
No unit executes user code during module initialization. The standalone
entry prints the checked result; import a unit or link module for library use.

Original declaration provenance, generated-helper mappings and exact source
IR, lock and manifest are in the canonical output. No package dependencies,
arbitrary TypeScript import, browser, async/await or external code execution
is included. Verification regenerates membership and bytes without TypeScript
or Node execution. The separate compile/run tests are finite observations,
not proof of equivalence or general TypeScript coverage.
