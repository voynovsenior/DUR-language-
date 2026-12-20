# ADR 0201: locate syntax failures in JSON check reports

For a well-formed UTF-8 DUR source being checked, a tokenizer, parser or
module-header failure carries a byte offset as data from the code that
reports it. The project loader emits an optional `primary` range in the
existing `DUR-E-LOAD` object: the UTF-8 scalar at that offset, or a zero-width
range at end of input. An offset inside a scalar is anchored to its start;
offsets beyond end of input are anchored at end of input. This range is not
a whole token, and does not imply error recovery. Use the original
project-relative file name with slash separators, including for errors in
dependencies. Preserve the existing import context in the text, but keep the
deepest actual source location in the machine-readable field.

Saved checks, deterministic checks, package and batch checks, the check
session, metrics and entry overlays share that shape. Overlay offsets refer
to supplied bytes. I/O, invalid UTF-8, graph/link failures and other failures
without a valid source-text position do not acquire a guessed range. The
first-failed-stage and exit-code contracts, and the human-readable diagnostic,
are unchanged. LSP consumers can use the existing optional range without a
protocol bump.
