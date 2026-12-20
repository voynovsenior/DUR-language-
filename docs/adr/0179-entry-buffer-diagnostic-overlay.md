# ADR 0179: check a single unsaved entry without writing it

`dur-next check-overlay-json ENTRY.dur` accepts up to 65,536 bytes of UTF-8 on
standard input. The supplied bytes replace only the existing regular entry's
contents for a single front-end check. The compiler does not open or write the
entry contents on this path. Its path still receives the normal source
validation, and normal module scope, locked import rules, total size limits
and diagnostics apply. Dependencies are resolved from disk exactly as in
the saved project. No dependency overlays, new virtual files or implicit
network or subprocess are admitted. Offset ranges for entry errors refer to
the supplied bytes, not to the contents on disk.

The output and exit contract is the same as for `check-json`, including a
structured load error for malformed UTF-8 or excess input. The advertised
`check_overlay_json` interface is version 1. This is frontend-only checking,
not building or running the input.

## Editor integration

With an editor that offers [LSP document diagnostics](https://github.com/microsoft/language-server-protocol/blob/gh-pages/_specifications/lsp/3.17/language/pullDiagnostics.md)
and an exact compiler that advertises the overlay interface, the local bridge
returns full diagnostic reports on request. Only the configured entry can be
checked with an unsaved overlay. All pull requests, including a request for
a saved dependency, use the same current entry snapshot and its import
graph. Adding or removing an import in that snapshot therefore adds or
removes its diagnostics for both documents. Dependency text and positions
still come from disk. Diagnostics for saved dependencies are included
when the requested document is their owning file, or summarized at the
entry when an import blocks entry analysis. Closing the entry buffer
returns pulls to the saved graph. Older editors or compiler
versions retain saved-file push diagnostics.

Newer compilers can advertise a separate [project overlay interface](0220-bounded-reachable-source-overlays.md).
In that case pull diagnostics also respect unsaved buffers in reachable
dependencies; otherwise the single-entry behavior above remains in use.
