# JavaScript project Morph (Node ESM)

Export a pinned, checked DURPROJECT2/3 to editable flat Node ES modules:

    dur-genesis typed project convert DIR --to javascript --lock-sha256 HEX --into NEW_DIR
    dur-genesis typed project verify-morph DIR --to javascript --lock-sha256 HEX --target-dir NEW_DIR

Run the exported standalone entry with node dur_entry.mjs. No package
installation, transpiler, external dependencies or network access are required.
Each declaration unit has its original provenance in morph.json; generated
IR helpers remain in separate units. The shared runtime uses BigInt for exact
signed i64 and Bool values, checked arithmetic, explicit shift limits, and
strict argument types. Unit files export functions and directly import the
other units' exports. Cyclic module relationships are permitted when the
checked DUR call graph is non-recursive: no unit executes user code at module
initialization time. The link file dur_project_link.mjs re-exports these
functions, so callers may use either the link file or a concrete unit.

The original locked IR, manifest and lock are retained as exact sidecars.
Verification regenerates the target and checks membership and bytes without
running Node, and conversion performs no target execution. Selected native
Node differential tests compare VM values and exact arithmetic trap categories;
they do not prove general equivalence and do not support arbitrary JavaScript,
DOM, asynchronous JS or JS dependency conversion.
