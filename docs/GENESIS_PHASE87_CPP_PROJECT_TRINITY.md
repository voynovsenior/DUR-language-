# C++17 native project Trinity (bounded)

Qualify an exact generated C++17 Morph project using an explicitly chosen,
trusted native compiler on Linux x86_64/aarch64:

    dur-genesis typed project trinity DIR --to cpp --lock-sha256 HEX --target-dir EXPORTED_DIR --vectors FILE --compiler /absolute/path/to/g++ --compiler-sha256 HEX

The compiler is an independently SHA-pinned regular same-host ELF executable.
It and its host toolchain/linker dependencies are trusted, not sandboxed. The
route regenerates the canonical source project from the pinned DUR state,
checks existing export membership and bytes, and checks canonical bounded
DURVECTORS1 (at most 64 rows, 16 scalar arguments per row) with the typed VM
before invoking the compiler. Only regenerated C++ units and the checked
runtime/public wrapper header are copied to a new private scratch directory.
The generated vector driver invokes the exact public typed wrapper selected
by each validated row. Compilation and native execution use the existing
bounded process deadlines and output limits; compiler and compiled artifact
hashes are checked. The route never executes arbitrary imported C++ source.

Each vector runs in a separate process. C++ compares exact i64/Bool results
and exact overflow/division_by_zero/invalid_shift categories. This differs
from the older C/Rust/Go native route's coarse arithmetic-trap comparison.
The receipt retains the existing genesis-trinity-native-project-v1 shape and
states its C++ exact-category contract; MATCHED_TESTS=0, FAILED=1,
UNSUPPORTED=2. A successful finite test is not a formal proof. Morph
conversion/verification never starts the compiler or executes generated code;
Trinity is a separate explicit opt-in command.
