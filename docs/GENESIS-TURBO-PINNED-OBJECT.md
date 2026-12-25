# Turbo: pinned LLVM relocatable object emission

The checked IR8 compiler now has an explicit native-object command:

```
dur-genesis typed object kernel.dur --target x86_64-linux --llc /trusted/path/llc --llc-sha256 HEX --out kernel.o
```

The caller must supply a trusted LLVM executable and a separately verified exact
lowercase SHA-256. A digest identifies bytes, not trustworthiness. The command
first validates typed source or canonical .durir and emits checked LLVM IR;
then copies only the pinned bounded regular llc executable to private scratch,
executes that exact snapshot with an explicit argument vector, cleared
environment, 30-second direct-child deadline and bounded diagnostic reader, and accepts only a bounded regular
relocatable object with the requested object format/machine header. It never
runs the resulting object. A new `.o` file is created exclusively after checks;
existing files or symlinks are refused. An output write/OS I/O failure is not
proof of atomic publication. The command gives the target, exact tool/IR/object
hashes, size, `executed:false`, `certified:false`. It does not sandbox or audit
the caller-trusted tool, its descendants/process tree, shared-library dependencies or the OS. Input
source can never select a tool executable or a shell command.

Supported emitted targets: x86_64 Linux ELF64, ARM64 Linux ELF64, ARM64 macOS
Mach-O 64. Tested actual LLVM 19.1.7 on Linux host, not a fully bundled
compiler/linker or Windows COFF backend. A self-contained llc installation or
available system shared-libraries is required; executable snapshot may not work
with distributions requiring adjacent private libraries or a non-Linux host.
Object header check is only format/architecture, not Sentinel certification or
a proof of instruction semantics. For proof profiles separately run Sentinel.

The independent `tools/genesis/llvm/native_object_acceptance.py` verifies both
CLI binaries, exact source and canonical IR output, object headers and hashes,
refuses wrong/malformed pins before executing a synthetic marker tool, refuses
existing output and invalid source, and links the actual generated x86_64
object to a C11 harness. The actual calls return 42 and 7; overflow returns
status1 and preserves the output cell. ARM64 objects emitted and independently
inspected but not executed on hardware here. This is a genuine artifact build
path, not an installer or a general native executable linker.
