# ADR 0220: bounded in-memory source overlays over the current project graph

`dur-next check-project-overlay-json ENTRY.dur` applies several unsaved
buffers to one ordinary check. They replace only matching reachable
existing sources. Paths (including the entry) are resolved the same
way as on disk and must pass the same regular-file, symlink, locked
import, scope, source-count and byte-limit checks. A buffer can add or
remove imports, but cannot create virtual sources or authorize new
module edges. Unreachable buffers are ignored; no file is opened just
to validate such a path. No source or manifest is written.

The new interface has its own version 1 advertisement:
`check_project_overlay_json`. The existing single-entry overlay is
unchanged. The input is a byte frame, not JSON:

- Start with the literal `DUR-OVERLAY-1\n`.
- Each record is `relative/path.dur<TAB>decimal-byte-length<LF>`
  followed immediately by exactly that many UTF-8 bytes.
- End at EOF. Payloads do not require a separate newline. Zero bytes
  is a valid empty overlay. Duplicate paths and malformed headers,
  frames and UTF-8 are diagnosed, including for non-reachable buffers.

Paths are slash-separated, case-sensitive relative source spellings,
at most 2,048 UTF-8 bytes. Empty and dot components, backslashes,
colons and control bytes are forbidden. Decoding caps the request at
16 paths, 65,536 bytes per buffer and 1,048,576 buffer bytes total;
ordinary project limits remain enforced for the combined graph.
Output uses the ordinary check-JSON schema and exit codes. A primary
or related range refers to the bytes from the selected snapshot of
its own file. This is a local editor check, not a build or stable
release certification.

Run `python3 tools/release/project_overlay_oracle215.py --compiler /path/to/dur-next`
to compare complete reports byte for byte with the same revisions materialized
in a separate fixture directory. It checks accepted cases, type errors and
load errors in the entry and imports, variation in frame order, and that
the saved project and unvisited path remain unchanged.
