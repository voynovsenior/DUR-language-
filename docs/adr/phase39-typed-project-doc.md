# Typed DPM: reproducible function reference

`dur-genesis typed project doc DIR` writes Markdown to stdout on success, never into DIR.
The same command is available through `dur typed project doc DIR`.
It re-admits the source from a DURPROJECT 2 or 3 manifest and requires the exact matching
dur.lock. A built artifact is neither used nor required. Listed sources follow manifest order;
function signatures use the validated IR order and scalar IR types. These are concrete lowered
functions, including generated helpers when present, not source-level API declarations or
original source comments. Documentation is not an execution, external authentication or proof.
The output does not depend on clock, host, or absolute paths. On failure it emits no document.
