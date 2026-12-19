# ADR 0056: discover the CLI protocol without a toolchain

Both distributed executables accept `--protocol-json`. The command does
not load source, run build tools, access the network, or use workspace files.
On success it exits 0 and prints exactly one UTF-8 JSON object and one line
terminator; stderr is empty. The object has the following fields:

- `protocol`: always `"dur-cli"`; `schema`: the positive integer 1.
- `binary`: `"dur-next"` (native compiler) or `"dur"` (portable compiler/VM).
- `suite_version`: the value returned by the same binary's `--suite-version`.
- `tool_version`: native compiler version for `dur-next`, legacy ABI version
  for `dur`. Do not compare the two as suite versions.
- `interfaces`: map of supported protocol names to versions. Unknown names
  may be ignored. An unknown top-level schema is not compatible by default.

Version 1 of native `check_json` and `package_check_json` follows
[CHECK-JSON](../CHECK-JSON.md). The optional paired ownership ranges do not
replace the original diagnostic fields. The native `c_abi` and
`freestanding_scalar` entries identify the protocol, not the availability
of an installed backend, linker, or target on this machine. A caller still
checks the supported host/target contract before invoking a build.

Legacy binaries may reject the command; their `--version` and
`--suite-version` behavior is unchanged. No toolchain or OS support is
inferred from successful discovery. The separate runtime and portable ABI
contracts remain the references for each interface.
