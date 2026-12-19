# ADR 0159 — Save-only local language server diagnostics

Status: 2.1.5 development; not a stable conformance claim.

Configure an editor to launch `python3 tools/lsp/dur_lsp.py --compiler
/path/to/dur-next --entry /path/to/main.dur` over standard input/output.
Optionally set `--workspace` to an enclosing local project. No socket,
upload, external account, Cargo or Rust invocation is needed for checking.
Only opening or saving a DUR file within that workspace triggers the
same entry-point check. Unsaved editor text is not read or written.

Use the persistent local check session, publish changes to the first
diagnostic, and clear the previous diagnostic after it is resolved.
Convert structured byte ranges to LSP UTF-16 locations and send the
related borrow origin if both files can be safely read. For older
diagnostics without structured ranges, use a zero-width position at
the entry. Bound protocol message size and checker wait time. Remote
URIs, paths outside the workspace and links in reported paths are
excluded. This is not completion, go-to-definition, debugger support,
or an audited project sandbox.
