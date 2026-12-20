# ADR 0178: bounded incremental edits for the local DUR language server

The server advertises incremental LSP document synchronization with UTF-16
positions. It applies at most 32 changes in each strictly newer version, in
the order sent, using each intermediate snapshot for the next range.
Whole-buffer replacements remain accepted. Changes use half-open ranges,
require positions between Unicode scalars, and count CRLF, CR and LF as line
breaks. If supplied, the legacy range length must agree in UTF-16 units.

Each intermediate document must fit the existing 65,536-byte UTF-8 limit. An
invalid or oversized update does not partially commit: that newer version
invalidates the buffer. A later whole-buffer replacement or reopening the
document recovers it. Old versions are ignored and cannot overwrite a newer
buffer. Buffer synchronization and formatting do not change saved files or
alter the saved-project diagnostic and semantic-checking model.
