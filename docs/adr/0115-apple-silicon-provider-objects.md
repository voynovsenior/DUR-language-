# ADR 0115: pinned Apple Silicon Mach-O provider objects

The checked pure scalar provider format adds target `macos-arm64` for
Apple Silicon. It is not an ELF alias. A provider for this target is a real
little-endian arm64 Mach-O relocatable object emitted for
`aarch64-apple-darwin`. The loader checks the Mach header, macOS build
platform, bounded segment/section and symbol tables, no dynamic or
thread-local sections, no unresolved symbols, and the exact strong external
instruction-section symbols (including Mach-O's leading underscore).
A Mach-O target must not accept a Linux ELF object carrying the same
interface. Linux providers continue to use their existing ELF checks.

On a Mac with native Apple Silicon Rust and Xcode command line tools, the
default target is `macos-arm64`. Build the example's `math` and `scale`
provider archives, then use `dur_provider.py link-dur-many` with their two
trusted pins as in ADR 0100. The emitted bridge is restricted to the same
pointer-free scalar C ABI. The driver requires an Apple Darwin arm64
compiler driver, checks the final Mach-O executable architecture and uses
Darwin `nm` to validate the exact retained provider export set. Linux→Mac
linking is not supported by this workflow; it needs the native Apple SDK.
A separate `macos-15` arm64 CI lane builds and directly runs this DUR
consumer. This job is not itself evidence until it passes on the target
commit. It is not a test of the user's own Mac.

The non-linking command
`dur_provider.py inspect EXPECTED NAMESPACE ARCHIVE --target TARGET
--artifact-pin PIN --compiler /path/to/dur-next` validates the exact
archive and member pins, canonical interface and declared target, with the
native compiler's bounded object/symbol validator. It does not need
rustc, Xcode, a C compiler, or system symbol tools and never links/runs the
artifact. Specifying a target for raw `verify-interface-object` also
permits format inspection from a different host, including Windows; it
does not enable linking on that host. The trust or provenance of supplied
pins is unchanged. No general foreign ABI, untrusted object loading, or
release certification is added.
