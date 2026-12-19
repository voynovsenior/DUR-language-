# DUR 2.1.4-dev CLI input-limit checks

After building the CLI on a native host:

    python3 tools/release/limits214.py --compiler target/release/dur-next

The suite calls the same `check-json` entry used by tools and IDEs, with Rust
and Cargo absent from the child process's search path. It checks success at the
documented limits and ordinary JSON rejection past them: 65,536 bytes/file,
1,048,576 bytes across a project, 10,000 tokens/file, 64 input files, 128 imports
per file, and 16 files down an import path even if a suffix was already loaded.
It also checks an expression below the tree-depth limit and another that exceeds
it. A timeout, process failure, malformed JSON, or rejection by an unrelated
rule fails the suite.

The development host matrix runs the suite on each platform. This is front-end
boundary evidence only: it does not measure peak resource consumption, certify
the runtime, or pass the stable release's resource-limits gate.
