# ADR 0008: owned byte handles, checked loans, and marker trait bounds

**Status:** accepted for the DUR Next 1.4.1 development readiness slice. Extends ADRs 0005 and 0007 without asserting full ownership, traits, or stable Rust or DUR ABI.

## Narrow ownership domain

Plain `Bytes` retains its existing Copy, opaque, immutable handle semantics. `own Bytes` is a distinct, non-Copy owner of an ordinary byte handle. It is not necessarily the sole owner of the underlying storage; copies of a plain `Bytes` can exist while one or more wrappers refer to the same snapshot. No new heap reclamation, secure zeroization, primitive pointer, or FFI semantics follow from construction, transfer, replacement, or drop of a wrapper.

- `own_bytes(Bytes) -> own Bytes` constructs the wrapper.
- `move local` explicitly transfers an owned binding. The moved-from binding is not readable, borrowable, or movable in a state in which it has no value. Do not silently copy or move the owner by treating it as an ordinary `Bytes`.
- `ref local` forms a shared loan; `mut ref local` forms an exclusive loan from a mutable owner binding, declared `mut own Bytes local`. Operands are named local bindings or parameters, not projections, arbitrary expressions, or temporary values. Concurrency is not part of this design.
- `borrow_bytes(ref Bytes) -> Bytes` returns the current immutable handle, not a DUR reference. `replace_bytes(mut ref Bytes, Bytes) -> int` replaces the wrapper's handle through an exclusive loan and returns zero; it must not alter any previously returned snapshot.
- An owner can be a local value, passed as a parameter, or returned by value. Loan types are allowed in local and parameter positions only. No reference return, reference/owner fields or array elements, or substitution of a reference/owner for a generic type parameter. No general lifetime syntax, pointers, borrow of arbitrary types, or externally observable finalization protocol.

Check the distinct owned/reference types, legal operand shapes, allowed type positions, and resolved bindings in DUR. When ownership forms are present, `check` shall additionally validate the emitted safe Rust with its native borrow checker through Cargo. The host check validates moved values, overlapping incompatible loans, and escape of borrowed state; the generated Rust must preserve distinct non-Copy owner/loan semantics rather than compile every form to the Copy handle. `check` shall not execute the generated program. Missing tooling or unavailable dependencies are check failures, not permission to accept a program without the ownership check. Error categories and success/failure are meaningful; verbatim diagnostics from the host toolchain are not a stable DUR format. The slice delegates checking of representable loans and transfers; it does not attest a verified independent DUR ownership IR or borrow checker.

## Marker-only traits

Top-level `trait Visible {}` introduces a named marker in the existing flat project scope. `impl Visible for int {}` implements a declared marker for a permitted concrete generic value type; no methods or bodies beyond the empty braces are accepted. Duplicate definitions or repeated trait/type pairs must be rejected. `T: Visible` adds a single bound for the parameter `T`; each bounded variable must also satisfy the existing input-position inference rules. Concrete calls must use an allowed Copy type with the explicit marker implementation. Forwarding an abstract type to a bounded callee must preserve its obligation, not manufacture an implementation. Empty markers grant no methods, arithmetic rules, dynamic dispatch, or effects. Generic records, associated types, multi-trait constraints, blanket implementations, inheritance, specialization, visibility, and a complete coherence/orphan policy are outside this model.

## Acceptance and release boundary

Check a program that borrows an owner, replaces its handle through an exclusive loan after the shared loan is no longer live, explicitly transfers it and observes both the old immutable snapshot and the new value. Require rejection of use after move, moves along one control-flow path followed by invalid use after a join, and overlapping incompatible loans when both are live. Verify a concrete type with an explicit marker is admitted and an otherwise eligible type without it is not; test forwarding of bounded versus unbounded abstract arguments. Check that illegal reference positions and an ownership type substituted for a generic parameter fail before unchecked native execution. These are conformance cases, not a statement that every platform ran them.

The independent manifest at `docs/stability-gates.json` decides readiness for the stable 1.4.1 target. A narrow, delegated native check and markers do not discharge full ownership, trait semantics, complete specification conformance, namespace/module design, typed IR verification, ABI stability, portability, or audit requirements.
