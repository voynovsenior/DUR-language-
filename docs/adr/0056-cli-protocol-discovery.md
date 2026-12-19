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

Additive entries in the 2.1.5 development suite identify protocols already
implemented:

- `scalar_interfaces`: emission and verification of checked canonical scalar
  module signatures, and source-isolated `check-with-interfaces` consumers.
- `provider_object` and `provider_consumer_set`: pinned provider-object and
  separately emitted native consumer protocols. They are **not** a host
  compatibility claim. Consult the current provider ABI and verify the host
  platform and external toolchain before using those commands.
- `dur3_source_conditions` and `dur3_source_helpers`: bounded short-circuit
  predicates and pure inline helpers at the transaction-source entry point.
  The bytecode format and VM instruction version are unchanged.

Clients may ignore unknown keys and should probe each required interface rather
than inferring it from a development version string.

`dur3_args` version 1 identifies
[`run-dur3-args-v1`](0111-dur3-readonly-argument-abi.md), which separates
readonly invocation data from the published state. It is not a promise
of confidentiality, authentication or support in legacy VM binaries.

`dur3_readonly_batch_args` version 1 identifies
[`run-dur3-batch-args-v1`](0116-dur3-batch-readonly-arguments.md).
All steps share the same readonly invocation data and publish only the
persistent prefix after the last successful step.
