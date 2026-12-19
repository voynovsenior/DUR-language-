# ADR 0152 — Multiple native runs with a private build target

Status: 2.1.5 development; not a stable conformance claim.

`dur-next run-batch [--profile debug|speed|size] ENTRY...` checks and
builds 1–64 ordinary native programs in a single private session, retaining
at most 64 MiB of generated source. Hosted targets reuse compiled pinned
dependencies inside that session with distinct internal package names.
A failure to load, check or build any entry prevents all executions.
Programs are executed in the given order; stdout/stderr are inherited.
A runtime error stops subsequent entries. Each process has its own DUR
runtime quotas and none of the private build outputs are published.

No global build cache is added. Only the programs the caller selected
are run, without inserting new I/O configuration or command arguments.
The separate runs do not constitute an external all-or-nothing transaction:
effects of previously executed programs are not rolled back.
