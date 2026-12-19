# ADR 0052: reproducible offline workspace source bundles

`dur_workspace.py bundle DIR OUT.zip` checks the same lock as `verify`.
It copies the exact declared source and package manifest bytes and the lock
into a new ZIP using their original relative workspace layout. Configuration
is serialized in a canonical order from the verified dependency graph.
File order, regular permissions and timestamps are fixed; ZIP members use
the stored method so output is independent of the installed compression
library. An identical locked source snapshot yields the same archive bytes,
even when the checkout moves or manifest JSON is reordered.

The packer never includes the compiler, unlisted files, network packages,
links, environment variables or build outputs. It does not execute build
scripts or refresh the lock. The destination must be a new .zip file.
Publication requires same-directory hard links and fails closed if the
filesystem does not support them or the destination already exists.

For a trusted bundle, extract into an empty directory and run `verify`
there; then use `check`, `run` or `build` with a trusted compiler. The
lock verifies known input bytes, not the identity of the archive sender.
Native toolchains and previously required runtime dependencies are not
included. This is a portable input bundle, not a package registry or
reproducibility proof for native machine code.
