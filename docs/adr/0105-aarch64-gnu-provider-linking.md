# ADR 0105: checked AArch64 GNU provider objects and DUR consumers

Linux x86-64 and AArch64 GNU are explicit artifact targets for the same
bounded pure scalar provider ABI. The default stays the host architecture.
`build-interface-object`, `verify-interface-object`, and the provider ZIP
driver accept `--target linux-x86_64-gnu` or `--target linux-aarch64-gnu`.
For each target the producer compiles the corresponding freestanding
object, admits the exact ELF64 machine code and export inventory, and
records the selected GNU target in the immutable pinned provider receipt.
A matching interface is not permission to mix target architectures.

Cross-building an AArch64 GNU DUR consumer from Linux x86-64 requires the
AArch64 Rust `aarch64-unknown-none` and `aarch64-unknown-linux-gnu` standard
libraries, the GNU cross linker/compiler `aarch64-linux-gnu-gcc`, an AArch64
GNU sysroot, and `aarch64-linux-gnu-nm` for multi-provider linking. A native
GNU host defaults to its own `cc` and `nm`. The chosen tools are trusted;
use `--linker` or `--nm` to select an installed alternative. The driver
does not fetch dependencies or execute the linked program.

Pass `--target linux-aarch64-gnu` to both provider builds and to
`link-dur-many` (see ADR 0100). The consumer's Rust target, each object's
ELF machine, provider receipt, and executable ELF machine must agree.
The linker still verifies the exact final defined provider symbols, and
the link receipt names the GNU target and binds every provider pin and
output bytes. The separately generated scalar ABI bridge asserts the C
result layout at compile time on both little-endian architectures.

To test a cross-built result on Linux x86-64, run
`qemu-aarch64 -L /usr/aarch64-linux-gnu ./app` with the matching GNU sysroot.
The acceptance test uses that user-mode emulation to check an actual DUR
main with two separately built providers, including Boolean results and an
arithmetic trap. It also checks wrong-machine and wrong-contract rejects
without publishing a binary. This is cross toolchain and QEMU execution
evidence, not a physical AArch64 host benchmark or native-host test.
